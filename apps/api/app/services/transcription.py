"""Speech-to-text behind one interface (architecture AD-5).

Every STT call goes through TranscriptionProvider — nothing outside this module
may import a vendor SDK or hit a vendor endpoint. Two candidates ship behind
settings.stt_provider: Sarvam (batch job API — their sync endpoint rejects
audio >30s) and Deepgram (/v1/listen, nova-3 code-switching). The default is
provisional pending the measured bake-off (story 2.1, architecture MEMLOG).

Failure contract (NFR-2): transient trouble (timeouts, 5xx, 429) is retried
exactly once; everything else raises immediately. The Sarvam poll deadline is
the exception — a timed-out batch job is still running (and billing) server-
side, so it raises TranscriptionTimeout without a retry rather than pay for a
duplicate job. Callers get a typed TranscriptionError/TranscriptionTimeout —
the 2.2 pipeline maps these to a failed call_ai_notes status and stops silently.

Everything here is sync and blocking (Sarvam polls with sleep), matching the
repo's sync workers (see workers/provisioning_worker.py). The 2.2 consumer must
call this from a worker thread or sync consumer — never on an event loop.
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypeVar

import httpx

from app.core.config import settings

if TYPE_CHECKING:
    from app.models.identity import Organization

log = logging.getLogger(__name__)

# Pricing constants — metering estimates only, never billing truth (rates
# verified 2026-07-07; ₹/$ is a fixed estimate, recomputed cost lives with
# invoicing). Same honesty posture as the 1.5 usage counters.
SARVAM_INR_PER_MIN = Decimal("0.50")  # ₹30/hour list price
DEEPGRAM_USD_PER_MIN = Decimal("0.0092")  # nova-3 multilingual, pay-as-you-go
USD_INR = Decimal("88.0")

_TWO_DP = Decimal("0.01")
_TRANSIENT_STATUS = {429, 500, 502, 503, 504}

_SUFFIX_BY_CONTENT_TYPE = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/flac": ".flac",
}


class TranscriptionError(Exception):
    """Transcription failed after at most one retry (2.2 records failed status)."""


class TranscriptionTimeout(TranscriptionError):
    """The provider did not answer within stt_timeout_seconds."""


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: str
    language: str  # BCP-47-ish code, or "multi" for code-switched audio
    duration_seconds: float | None
    cost_estimate_inr: Decimal | None  # 2dp INR; None when duration is unknown


class TranscriptionProvider(Protocol):
    def transcribe(self, audio: bytes, content_type: str) -> TranscriptionResult: ...


# ---------------------------------------------------------------------------
# Shared retry contract (AC-3 / NFR-2: total attempts <= 2, never a storm)
# ---------------------------------------------------------------------------


def _sarvam_status_code(exc: BaseException) -> int | None:
    """Status code when exc is a sarvamai ApiError, else None (local import — AD-5)."""
    try:
        from sarvamai.core.api_error import ApiError
    except ImportError:  # pragma: no cover — sarvamai is a runtime dep
        return None
    return exc.status_code if isinstance(exc, ApiError) else None


def _is_transient(exc: BaseException) -> bool:
    """Only failures that plausibly self-heal get the single retry.

    Auth/validation errors (non-transient 4xx) never do — retrying them
    doubles cost for nothing. The sarvamai SDK raises its own ApiError
    hierarchy (never httpx.HTTPStatusError), so it gets its own check.
    """
    if isinstance(exc, TranscriptionError):
        # Already classified where it was raised (e.g. the Sarvam poll
        # deadline, which must NOT be retried — the first job still runs).
        return False
    if isinstance(exc, TimeoutError | httpx.TimeoutException | httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _TRANSIENT_STATUS
    sarvam_status = _sarvam_status_code(exc)
    if sarvam_status is not None:
        return sarvam_status in _TRANSIENT_STATUS
    return False


def _as_transcription_error(exc: BaseException) -> TranscriptionError:
    if isinstance(exc, TranscriptionError):
        return exc
    if isinstance(exc, TimeoutError | httpx.TimeoutException):
        return TranscriptionTimeout(str(exc))
    return TranscriptionError(str(exc))


_T = TypeVar("_T")


def _run_with_one_retry(attempt: Callable[[], _T]) -> _T:
    try:
        return attempt()
    except Exception as exc:
        if not _is_transient(exc):
            raise _as_transcription_error(exc) from exc
        log.warning("transcription attempt failed (%s); retrying once", exc)
        try:
            return attempt()
        except Exception as exc2:
            raise _as_transcription_error(exc2) from exc2


# ---------------------------------------------------------------------------
# Deepgram — pre-recorded /v1/listen, sync response
# ---------------------------------------------------------------------------

_DEEPGRAM_URL = "https://api.deepgram.com/v1/listen"
# language=multi is the hi/en code-switching mode; smart_format fixes numbers,
# phone numbers, currency — all common in sales calls.
_DEEPGRAM_PARAMS = {"model": "nova-3", "language": "multi", "smart_format": "true"}


class DeepgramTranscriptionProvider:
    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def transcribe(self, audio: bytes, content_type: str) -> TranscriptionResult:
        def attempt() -> TranscriptionResult:
            response = httpx.post(
                _DEEPGRAM_URL,
                params=_DEEPGRAM_PARAMS,
                headers={
                    "Authorization": f"Token {self._api_key}",
                    "Content-Type": content_type,
                },
                content=audio,
                timeout=settings.stt_timeout_seconds,
            )
            response.raise_for_status()
            return self._parse(response.json())

        return _run_with_one_retry(attempt)

    @staticmethod
    def _parse(payload: dict) -> TranscriptionResult:
        try:
            alternative = payload["results"]["channels"][0]["alternatives"][0]
            transcript = alternative["transcript"]
        except (KeyError, IndexError, TypeError) as exc:
            raise TranscriptionError(f"unexpected Deepgram response shape: {exc!r}") from exc
        if not transcript or not transcript.strip():
            # Silent or undecodable audio must not flow into 2.2 as a blank
            # "completed" AI note — fail it so the pipeline records failed.
            raise TranscriptionError("Deepgram returned an empty transcript")
        # language=multi code-switches within one call; there is no single
        # detected language unless the response names exactly one.
        languages = alternative.get("languages") or []
        language = languages[0] if len(languages) == 1 else "multi"
        duration = payload.get("metadata", {}).get("duration")
        cost = None
        if duration is not None:
            minutes = Decimal(str(duration)) / 60
            cost = (minutes * DEEPGRAM_USD_PER_MIN * USD_INR).quantize(_TWO_DP)
        return TranscriptionResult(
            transcript=transcript,
            language=language,
            duration_seconds=float(duration) if duration is not None else None,
            cost_estimate_inr=cost,
        )


# ---------------------------------------------------------------------------
# Sarvam — batch job API (sync REST rejects audio >30s, so batch always)
# ---------------------------------------------------------------------------


class SarvamTranscriptionProvider:
    _POLL_INTERVAL_SECONDS = 2

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def _make_client(self):
        # Local import: the vendor SDK stays out of app startup and test
        # collection (same pattern as keyvault in services/twilio.py).
        from sarvamai import SarvamAI

        return SarvamAI(api_subscription_key=self._api_key)

    def transcribe(self, audio: bytes, content_type: str) -> TranscriptionResult:
        return _run_with_one_retry(lambda: self._attempt(audio, content_type))

    def _attempt(self, audio: bytes, content_type: str) -> TranscriptionResult:
        # stt_timeout_seconds bounds the whole attempt: create/upload/start
        # spend from the same budget the poll gets (their own SDK timeouts
        # still apply underneath).
        deadline = time.monotonic() + settings.stt_timeout_seconds
        client = self._make_client()
        suffix = _SUFFIX_BY_CONTENT_TYPE.get(content_type, ".mp3")
        job = client.speech_to_text_job.create_job(
            model="saaras:v3",  # saarika:v2.5 is deprecated
            mode="transcribe",
            language_code="unknown",  # auto-detect: calls are hi/Hinglish/en
            with_timestamps=True,  # duration is derived from the last chunk
        )
        with tempfile.NamedTemporaryFile(suffix=suffix) as audio_file:
            audio_file.write(audio)
            audio_file.flush()
            job.upload_files(file_paths=[audio_file.name])
        job.start()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TranscriptionTimeout("Sarvam attempt budget spent before polling began")
        try:
            status = job.wait_until_complete(
                poll_interval=self._POLL_INTERVAL_SECONDS,
                timeout=max(1, int(remaining)),
            )
        except TimeoutError as exc:
            # Do NOT retry a poll deadline: the job is still running (and
            # billing) server-side — a retry would create a duplicate paid
            # job. TranscriptionError subclasses are never transient.
            raise TranscriptionTimeout(str(exc)) from exc
        if str(status.job_state).lower() != "completed":
            # A failed job is deterministic (bad audio, rejected input) — not
            # transient, so this surfaces without a retry.
            raise TranscriptionError(f"Sarvam batch job ended in state {status.job_state!r}")
        with tempfile.TemporaryDirectory() as output_dir:
            job.download_outputs(output_dir=output_dir)
            return self._parse_output_dir(Path(output_dir))

    @staticmethod
    def _parse_output_dir(output_dir: Path) -> TranscriptionResult:
        outputs = sorted(output_dir.glob("*.json"))
        if len(outputs) != 1:
            # We upload exactly one file; anything else means we'd silently
            # parse the wrong result.
            raise TranscriptionError(f"expected exactly 1 Sarvam output JSON, got {len(outputs)}")
        payload = json.loads(outputs[0].read_text())
        transcript = payload.get("transcript")
        if not transcript or not transcript.strip():
            raise TranscriptionError("Sarvam output has no usable transcript")
        end_times = (payload.get("timestamps") or {}).get("end_time_seconds") or []
        duration = float(end_times[-1]) if end_times else None
        cost = None
        if duration is not None:
            minutes = Decimal(str(duration)) / 60
            cost = (minutes * SARVAM_INR_PER_MIN).quantize(_TWO_DP)
        return TranscriptionResult(
            transcript=transcript,
            language=payload.get("language_code") or "unknown",
            duration_seconds=duration,
            cost_estimate_inr=cost,
        )


# ---------------------------------------------------------------------------
# Selection + the recording-URL adapter (AC-1 entry point; 2.2's caller)
# ---------------------------------------------------------------------------


def get_transcription_provider() -> TranscriptionProvider:
    """Build the provider selected by settings.stt_provider.

    Misconfiguration raises loudly (RuntimeError) at construction — a config
    error is an ops problem to surface, not a policy answer (mirrors
    master_client in services/twilio.py).
    """
    provider = settings.stt_provider
    if provider == "sarvam":
        if not settings.sarvam_api_key:
            raise RuntimeError("stt_provider=sarvam but no Sarvam API key is configured.")
        return SarvamTranscriptionProvider(settings.sarvam_api_key)
    if provider == "deepgram":
        if not settings.deepgram_api_key:
            raise RuntimeError("stt_provider=deepgram but no Deepgram API key is configured.")
        return DeepgramTranscriptionProvider(settings.deepgram_api_key)
    raise RuntimeError(f"unknown stt_provider: {provider!r}")


def _recording_auth(recording_url_path: str, org: Organization) -> tuple[str, str]:
    """Basic-auth pair for the account that OWNS the recording.

    Softphone calls run on the master account (TwiML app + master voice token),
    dialler calls on the org subaccount — the RecordingUrl's /Accounts/{sid}/
    segment says which. Fetching with the wrong account's creds is a Twilio 401
    (found live: Customer Zero's first recorded call failed exactly here).
    Any other account is refused outright — never fetch media across tenants.
    """
    match = re.search(r"/Accounts/(AC[0-9a-fA-F]{32})/", recording_url_path)
    if not match:
        raise TranscriptionError("recording URL carries no owning account SID")
    owner_sid = match.group(1)

    if settings.twilio_account_sid and owner_sid == settings.twilio_account_sid:
        if not settings.twilio_auth_token:
            raise TranscriptionError("master Twilio auth token is not configured")
        return owner_sid, settings.twilio_auth_token

    if owner_sid != org.twilio_subaccount_sid:
        raise TranscriptionError(
            f"recording belongs to unexpected Twilio account {owner_sid}; refusing to fetch"
        )

    from app.core import keyvault
    from app.services.twilio_provisioning import subaccount_secret_name

    try:
        token = keyvault.get_secret(subaccount_secret_name(owner_sid))
    except Exception as exc:  # Azure SDK errors must not escape the typed contract
        raise TranscriptionError(
            f"Key Vault lookup failed for subaccount {owner_sid}: {exc}"
        ) from exc
    if not token:
        raise TranscriptionError(f"no auth token in Key Vault for Twilio subaccount {owner_sid}")
    return owner_sid, token


def transcribe_recording(recording_url: str, org: Organization) -> TranscriptionResult:
    """Download a Twilio recording with the owning account's creds and transcribe it.

    Twilio media URLs need HTTP basic auth (owning account SID + its token);
    an extensionless RecordingUrl gets `.mp3` appended (~8x smaller than the
    default WAV for the upload to STT).
    """
    try:
        parsed = httpx.URL(recording_url)
    except httpx.InvalidURL as exc:
        raise TranscriptionError(f"invalid recording URL: {exc}") from exc

    sid, token = _recording_auth(parsed.path, org)
    if not Path(parsed.path).suffix:
        # Suffix goes on the path so a query string survives intact.
        parsed = parsed.copy_with(path=f"{parsed.path}.mp3")
    url = str(parsed)

    def download() -> httpx.Response:
        response = httpx.get(url, auth=(sid, token), timeout=settings.stt_timeout_seconds)
        response.raise_for_status()
        return response

    response = _run_with_one_retry(download)
    content_type = response.headers.get("content-type", "audio/mpeg").split(";")[0].strip()
    return get_transcription_provider().transcribe(response.content, content_type)

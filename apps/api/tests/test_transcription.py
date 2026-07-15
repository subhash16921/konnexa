"""Story 2.1 — TranscriptionProvider interface, both providers, retry contract.

No live provider calls: Deepgram is mocked at the httpx seam, Sarvam at the
SDK-client seam. The attempt-count assertions are the AC-3 proof (max 1 retry).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.services import transcription
from app.services.transcription import (
    DeepgramTranscriptionProvider,
    SarvamTranscriptionProvider,
    TranscriptionError,
    TranscriptionResult,
    TranscriptionTimeout,
    get_transcription_provider,
    transcribe_recording,
)

# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def test_factory_default_is_sarvam(monkeypatch):
    # The shipped default is the provisional bake-off decision (MEMLOG AD-5)…
    assert type(settings).model_fields["stt_provider"].default == "sarvam"
    # …and the factory honors it (pinned so a developer's .env can't flake this).
    monkeypatch.setattr(settings, "stt_provider", "sarvam")
    monkeypatch.setattr(settings, "sarvam_api_key", "sk-test")
    assert isinstance(get_transcription_provider(), SarvamTranscriptionProvider)


def test_factory_selects_deepgram(monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "deepgram")
    monkeypatch.setattr(settings, "deepgram_api_key", "dg-test")
    assert isinstance(get_transcription_provider(), DeepgramTranscriptionProvider)


def test_factory_unknown_provider_raises(monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "whisper")
    with pytest.raises(RuntimeError, match="whisper"):
        get_transcription_provider()


@pytest.mark.parametrize(
    ("provider", "key_field"),
    [("sarvam", "sarvam_api_key"), ("deepgram", "deepgram_api_key")],
)
def test_factory_missing_key_raises(monkeypatch, provider, key_field):
    monkeypatch.setattr(settings, "stt_provider", provider)
    monkeypatch.setattr(settings, key_field, None)
    with pytest.raises(RuntimeError, match="API key"):
        get_transcription_provider()


# ---------------------------------------------------------------------------
# Deepgram (mocked at the httpx seam)
# ---------------------------------------------------------------------------

DG_OK = {
    "metadata": {"duration": 300.0},
    "results": {"channels": [{"alternatives": [{"transcript": "namaste, kaise hain aap"}]}]},
}


def _dg_responses(monkeypatch, outcomes):
    """Queue canned outcomes for httpx.post: int = status code, Exception = raised."""
    calls: list[dict] = []

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        outcome = outcomes[min(len(calls) - 1, len(outcomes) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        status, payload = outcome
        return httpx.Response(status, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr(transcription.httpx, "post", fake_post)
    return calls


def test_deepgram_success_parses_and_prices(monkeypatch):
    calls = _dg_responses(monkeypatch, [(200, DG_OK)])
    result = DeepgramTranscriptionProvider("dg-test").transcribe(b"audio", "audio/mpeg")

    assert result.transcript == "namaste, kaise hain aap"
    assert result.language == "multi"
    assert result.duration_seconds == 300.0
    # 5 min * $0.0092 * ₹88 = ₹4.0480 → 2dp
    assert result.cost_estimate_inr == Decimal("4.05")

    assert len(calls) == 1
    assert calls[0]["headers"]["Authorization"] == "Token dg-test"
    assert calls[0]["headers"]["Content-Type"] == "audio/mpeg"
    assert calls[0]["params"]["model"] == "nova-3"
    assert calls[0]["params"]["language"] == "multi"
    assert calls[0]["content"] == b"audio"


def test_deepgram_transient_500_retries_once_then_succeeds(monkeypatch):
    calls = _dg_responses(monkeypatch, [(500, {}), (200, DG_OK)])
    result = DeepgramTranscriptionProvider("dg-test").transcribe(b"audio", "audio/mpeg")
    assert result.transcript == "namaste, kaise hain aap"
    assert len(calls) == 2


def test_deepgram_two_500s_raise_after_exactly_two_attempts(monkeypatch):
    calls = _dg_responses(monkeypatch, [(500, {}), (500, {})])
    with pytest.raises(TranscriptionError):
        DeepgramTranscriptionProvider("dg-test").transcribe(b"audio", "audio/mpeg")
    assert len(calls) == 2  # AC-3: max 1 retry, never a storm


def test_deepgram_auth_error_is_not_retried(monkeypatch):
    calls = _dg_responses(monkeypatch, [(401, {"err": "bad key"})])
    with pytest.raises(TranscriptionError):
        DeepgramTranscriptionProvider("dg-test").transcribe(b"audio", "audio/mpeg")
    assert len(calls) == 1  # a bad key never self-heals; retrying doubles cost


def test_deepgram_timeout_raises_timeout_after_retry(monkeypatch):
    boom = httpx.ConnectTimeout("connect timed out")
    calls = _dg_responses(monkeypatch, [boom, boom])
    with pytest.raises(TranscriptionTimeout):
        DeepgramTranscriptionProvider("dg-test").transcribe(b"audio", "audio/mpeg")
    assert len(calls) == 2


def test_deepgram_malformed_response_raises(monkeypatch):
    _dg_responses(monkeypatch, [(200, {"results": {"channels": []}})])
    with pytest.raises(TranscriptionError):
        DeepgramTranscriptionProvider("dg-test").transcribe(b"audio", "audio/mpeg")


def test_deepgram_empty_transcript_raises(monkeypatch):
    empty = {"results": {"channels": [{"alternatives": [{"transcript": ""}]}]}}
    _dg_responses(monkeypatch, [(200, empty)])
    with pytest.raises(TranscriptionError, match="empty transcript"):
        DeepgramTranscriptionProvider("dg-test").transcribe(b"audio", "audio/mpeg")


# ---------------------------------------------------------------------------
# Sarvam (mocked at the SDK-client seam)
# ---------------------------------------------------------------------------

SARVAM_OK = {
    "transcript": "haan bhai, order confirm hai",
    "language_code": "hi-IN",
    "timestamps": {"end_time_seconds": [12.0, 100.5, 287.4]},
}


class FakeSarvamJob:
    def __init__(self, *, outcome: str, payload: dict | None, extra_output: bool = False):
        self.outcome = outcome
        self.payload = payload
        self.extra_output = extra_output
        self.uploaded: list[str] = []
        self.started = False

    def upload_files(self, file_paths, timeout=60.0):
        self.uploaded = list(file_paths)
        return True

    def start(self):
        if self.outcome == "api_error":
            from sarvamai.core.api_error import ApiError

            raise ApiError(status_code=self.payload["status_code"], body="boom")
        self.started = True

    def wait_until_complete(self, poll_interval=5, timeout=600):
        if self.outcome == "timeout":
            raise TimeoutError(f"Job did not complete within {timeout} seconds.")
        return SimpleNamespace(job_state="Completed" if self.outcome == "ok" else "Failed")

    def download_outputs(self, output_dir):
        Path(output_dir, "recording.json").write_text(json.dumps(self.payload))
        if self.extra_output:
            Path(output_dir, "aaa-other.json").write_text("{}")
        return True


class FakeSarvamClient:
    def __init__(self, jobs):
        self._jobs = list(jobs)
        self.create_calls: list[dict] = []
        ns = SimpleNamespace(create_job=self._create_job)
        self.speech_to_text_job = ns

    def _create_job(self, **kwargs):
        self.create_calls.append(kwargs)
        return self._jobs[min(len(self.create_calls) - 1, len(self._jobs) - 1)]


def _sarvam_provider(monkeypatch, jobs):
    client = FakeSarvamClient(jobs)
    provider = SarvamTranscriptionProvider("sk-test")
    monkeypatch.setattr(provider, "_make_client", lambda: client)
    return provider, client


def test_sarvam_success_parses_duration_from_timestamps(monkeypatch):
    provider, client = _sarvam_provider(
        monkeypatch, [FakeSarvamJob(outcome="ok", payload=SARVAM_OK)]
    )
    result = provider.transcribe(b"audio", "audio/mpeg")

    assert result.transcript == "haan bhai, order confirm hai"
    assert result.language == "hi-IN"
    assert result.duration_seconds == 287.4
    # 287.4s = 4.79 min * ₹0.50 = ₹2.395 → 2dp
    assert result.cost_estimate_inr == Decimal("2.40")

    assert len(client.create_calls) == 1
    create = client.create_calls[0]
    assert create["model"] == "saaras:v3"
    assert create["mode"] == "transcribe"
    assert create["language_code"] == "unknown"
    assert create["with_timestamps"] is True
    job = client._jobs[0]
    assert job.started and len(job.uploaded) == 1
    assert job.uploaded[0].endswith(".mp3")


def test_sarvam_missing_timestamps_means_no_duration_or_cost(monkeypatch):
    payload = {"transcript": "hello", "language_code": "en-IN"}
    provider, _ = _sarvam_provider(monkeypatch, [FakeSarvamJob(outcome="ok", payload=payload)])
    result = provider.transcribe(b"audio", "audio/wav")
    assert result.transcript == "hello"
    assert result.duration_seconds is None
    assert result.cost_estimate_inr is None


def test_sarvam_poll_deadline_is_not_retried(monkeypatch):
    provider, client = _sarvam_provider(
        monkeypatch, [FakeSarvamJob(outcome="timeout", payload=None)]
    )
    with pytest.raises(TranscriptionTimeout):
        provider.transcribe(b"audio", "audio/mpeg")
    # The first job is still running (and billing) server-side — a retry
    # would create a duplicate paid job (review finding, 2026-07-07).
    assert len(client.create_calls) == 1


def test_sarvam_transient_api_error_retries_once(monkeypatch):
    provider, client = _sarvam_provider(
        monkeypatch,
        [
            FakeSarvamJob(outcome="api_error", payload={"status_code": 503}),
            FakeSarvamJob(outcome="ok", payload=SARVAM_OK),
        ],
    )
    result = provider.transcribe(b"audio", "audio/mpeg")
    assert result.transcript == SARVAM_OK["transcript"]
    assert len(client.create_calls) == 2  # SDK ApiError 5xx counts as transient


def test_sarvam_auth_api_error_is_not_retried(monkeypatch):
    provider, client = _sarvam_provider(
        monkeypatch, [FakeSarvamJob(outcome="api_error", payload={"status_code": 403})]
    )
    with pytest.raises(TranscriptionError):
        provider.transcribe(b"audio", "audio/mpeg")
    assert len(client.create_calls) == 1


def test_sarvam_empty_transcript_raises(monkeypatch):
    payload = {"transcript": "  ", "language_code": "hi-IN"}
    provider, _ = _sarvam_provider(monkeypatch, [FakeSarvamJob(outcome="ok", payload=payload)])
    with pytest.raises(TranscriptionError, match="transcript"):
        provider.transcribe(b"audio", "audio/mpeg")


def test_sarvam_multiple_output_jsons_raise(monkeypatch):
    provider, _ = _sarvam_provider(
        monkeypatch, [FakeSarvamJob(outcome="ok", payload=SARVAM_OK, extra_output=True)]
    )
    with pytest.raises(TranscriptionError, match="exactly 1"):
        provider.transcribe(b"audio", "audio/mpeg")


def test_sarvam_m4a_content_type_maps_to_m4a_suffix(monkeypatch):
    provider, client = _sarvam_provider(
        monkeypatch, [FakeSarvamJob(outcome="ok", payload=SARVAM_OK)]
    )
    provider.transcribe(b"audio", "audio/mp4")
    assert client._jobs[0].uploaded[0].endswith(".m4a")


def test_sarvam_failed_job_is_not_retried(monkeypatch):
    provider, client = _sarvam_provider(
        monkeypatch, [FakeSarvamJob(outcome="failed", payload=None)]
    )
    with pytest.raises(TranscriptionError):
        provider.transcribe(b"audio", "audio/mpeg")
    assert len(client.create_calls) == 1  # a failed job is deterministic, not transient


# ---------------------------------------------------------------------------
# transcribe_recording (URL + org context adapter)
# ---------------------------------------------------------------------------


class StubProvider:
    def __init__(self):
        self.received: list[tuple[bytes, str]] = []

    def transcribe(self, audio: bytes, content_type: str) -> TranscriptionResult:
        self.received.append((audio, content_type))
        return TranscriptionResult(
            transcript="ok", language="multi", duration_seconds=1.0, cost_estimate_inr=None
        )


def _stub_download(monkeypatch, *, status=200, content=b"audio-bytes"):
    calls: list[dict] = []

    def fake_get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return httpx.Response(
            status,
            content=content,
            headers={"Content-Type": "audio/mpeg"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(transcription.httpx, "get", fake_get)
    return calls


@pytest.fixture()
def recording_env(monkeypatch):
    from app.core import keyvault

    monkeypatch.setattr(keyvault, "get_secret", lambda name: "subaccount-token")
    stub = StubProvider()
    monkeypatch.setattr(transcription, "get_transcription_provider", lambda: stub)
    return stub


ORG_SID = "AC" + "1" * 32
MASTER_SID = "AC" + "a" * 32
ORG = SimpleNamespace(twilio_subaccount_sid=ORG_SID)
SUB_REC = f"https://api.twilio.com/2010-04-01/Accounts/{ORG_SID}/Recordings"
MASTER_REC = f"https://api.twilio.com/2010-04-01/Accounts/{MASTER_SID}/Recordings"


def test_transcribe_recording_downloads_with_subaccount_auth(monkeypatch, recording_env):
    calls = _stub_download(monkeypatch)
    result = transcribe_recording(f"{SUB_REC}/RE123", ORG)

    assert result.transcript == "ok"
    assert recording_env.received == [(b"audio-bytes", "audio/mpeg")]
    assert len(calls) == 1
    assert calls[0]["url"] == f"{SUB_REC}/RE123.mp3"  # extensionless → .mp3
    assert calls[0]["auth"] == (ORG_SID, "subaccount-token")


def test_transcribe_recording_master_owned_uses_master_auth(monkeypatch, recording_env):
    # Softphone calls run on the MASTER account (TwiML app) — fetching their
    # recordings with subaccount creds is a Twilio 401 (Customer Zero's first
    # recorded call failed exactly here).
    from app.core.config import settings

    monkeypatch.setattr(settings, "twilio_account_sid", MASTER_SID)
    monkeypatch.setattr(settings, "twilio_auth_token", "master-token")
    calls = _stub_download(monkeypatch)

    transcribe_recording(f"{MASTER_REC}/RE123", ORG)
    assert calls[0]["auth"] == (MASTER_SID, "master-token")


def test_transcribe_recording_refuses_foreign_account(monkeypatch, recording_env):
    # Tenant isolation: never fetch media owned by an account that is neither
    # the platform master nor this org's subaccount.
    foreign = f"https://api.twilio.com/2010-04-01/Accounts/AC{'f' * 32}/Recordings/RE123"
    with pytest.raises(TranscriptionError, match="unexpected Twilio account"):
        transcribe_recording(foreign, ORG)


def test_transcribe_recording_requires_owner_sid_in_url(recording_env):
    with pytest.raises(TranscriptionError, match="no owning account"):
        transcribe_recording("https://api.twilio.com/rec/RE123", ORG)


def test_transcribe_recording_keeps_existing_extension(monkeypatch, recording_env):
    calls = _stub_download(monkeypatch)
    transcribe_recording(f"{SUB_REC}/RE123.wav", ORG)
    assert calls[0]["url"] == f"{SUB_REC}/RE123.wav"


def test_transcribe_recording_suffixes_path_not_query(monkeypatch, recording_env):
    calls = _stub_download(monkeypatch)
    transcribe_recording(f"{SUB_REC}/RE123?RequestedChannels=2", ORG)
    assert calls[0]["url"] == f"{SUB_REC}/RE123.mp3?RequestedChannels=2"


def test_transcribe_recording_keyvault_error_is_typed(monkeypatch, recording_env):
    from app.core import keyvault

    def boom(name):
        raise ValueError("azure exploded")

    monkeypatch.setattr(keyvault, "get_secret", boom)
    with pytest.raises(TranscriptionError, match="Key Vault"):
        transcribe_recording(f"{SUB_REC}/RE123", ORG)


def test_transcribe_recording_download_404_raises(monkeypatch, recording_env):
    calls = _stub_download(monkeypatch, status=404)
    with pytest.raises(TranscriptionError):
        transcribe_recording(f"{SUB_REC}/RE404", ORG)
    assert len(calls) == 1  # 4xx is not transient


def test_transcribe_recording_requires_provisioned_org(recording_env):
    # URL owned by some subaccount, org row not provisioned → refuse.
    unprovisioned = SimpleNamespace(twilio_subaccount_sid=None)
    with pytest.raises(TranscriptionError, match="unexpected Twilio account"):
        transcribe_recording(f"{SUB_REC}/RE123", unprovisioned)

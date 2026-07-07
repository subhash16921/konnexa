"""AI call-notes pipeline (architecture AD-4 / AD-5 / AD-6).

Consumes `ai_call_notes` messages (Azure Functions handle_workflow; dev
fallback BackgroundTask) and writes exactly two things: one `call_ai_notes`
row and one `ai_usage` row per run. It NEVER creates Tasks, sets dispositions,
or mutates Calls — the ACW confirm action is the sole writer of those (AD-4).
Every failure degrades to a failed-status row; nothing surfaces into any call
flow (NFR-2).

LLM: official Anthropic SDK, model from settings (default claude-haiku-4-5 —
the PRD-approved cost envelope), stable cache-marked system prefix, structured
output. Prompt assembly takes exactly (transcript, org disposition codes) and
nothing else (AD-6 tenant isolation).

Sync/blocking by design, like the 2.1 transcription layer beneath it — runs in
the Functions worker or a BackgroundTask threadpool, never on an event loop.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.redis import get_redis
from app.db.session import SessionLocal, reset_rls_org_id, set_rls_org_id
from app.models.ai import AIUsage, CallAINote
from app.models.calls import Call
from app.models.dialler import DispositionCode
from app.models.identity import Organization
from app.services import transcription
from app.services.entitlements import SERVICE_AI_ASSIST, check_entitlement
from app.services.transcription import USD_INR

log = logging.getLogger(__name__)

_TWO_DP = Decimal("0.01")
# claude-haiku-4-5 list pricing (verified 2026-07-07) — metering estimate only.
HAIKU_USD_PER_MTOK_INPUT = Decimal("1.00")
HAIKU_USD_PER_MTOK_OUTPUT = Decimal("5.00")

_MAX_TOKENS = 1024

# Stable prefix, cache-marked per AD-5. Honest note: Haiku 4.5's minimum
# cacheable prefix is 4096 tokens, so the marker silently no-ops at this size —
# it is contract compliance that engages for free if the prompt ever grows.
SYSTEM_PROMPT = (
    "You are the after-call assistant for a sales team's calling platform. "
    "You receive one call transcript (Hindi, Hinglish, or English) and the list "
    "of wrap-up disposition codes the team uses.\n"
    "Produce:\n"
    "1. summary — at most 4 short lines, in English, no preamble, covering what "
    "the call was about, what was agreed or objected to, and any commitment made.\n"
    "2. suggested_disposition — exactly one code copied verbatim from the provided "
    "list that best matches the outcome, or null if none fits. Never invent a code.\n"
    "3. task_draft — a draft follow-up task only if the call clearly calls for one "
    "(a promised callback, a document to send, a demo to book), else null. The "
    "title is imperative and specific; due_hint is a plain-language time hint "
    "like 'tomorrow' or 'next week' when the call names one, else null.\n"
    "Ground everything in the transcript. Do not infer facts that were not said."
)

AI_NOTES_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "suggested_disposition": {"type": ["string", "null"]},
        "task_draft": {
            "type": ["object", "null"],
            "properties": {
                "title": {"type": "string"},
                "description": {"type": ["string", "null"]},
                "due_hint": {"type": ["string", "null"]},
            },
            "required": ["title", "description", "due_hint"],
            "additionalProperties": False,
        },
    },
    "required": ["summary", "suggested_disposition", "task_draft"],
    "additionalProperties": False,
}


class AINotesError(Exception):
    """A pipeline stage failed — the run ends as a failed call_ai_notes row."""


def _build_prompt(transcript: str, disposition_codes: list[str]) -> str:
    """Prompt assembly per AD-6: exactly these two inputs, no other data access.

    The org-varying codes live in the user turn so the system prefix stays
    org-independent (cache-friendly).
    """
    codes = "\n".join(f"- {code}" for code in disposition_codes) or "- (none defined)"
    return f"Disposition codes:\n{codes}\n\nTranscript:\n{transcript}"


def _make_client():
    # Lazy import + construction: a missing key must never break app startup,
    # and the SDK's default max_retries=2 exceeds our max-1-retry posture.
    import anthropic

    if not settings.anthropic_api_key:
        raise AINotesError("ANTHROPIC_API_KEY is not configured")
    return anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=1)


def _generate_notes(transcript: str, disposition_codes: list[str]) -> tuple[dict, int, int]:
    """One structured-output LLM call. Returns (parsed, input_tokens, output_tokens)."""
    client = _make_client()
    response = client.messages.create(
        model=settings.ai_notes_model,
        max_tokens=_MAX_TOKENS,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": _build_prompt(transcript, disposition_codes)}],
        output_config={"format": {"type": "json_schema", "schema": AI_NOTES_SCHEMA}},
    )
    usage = response.usage
    if response.stop_reason != "end_turn":
        raise AINotesError(f"LLM stopped with {response.stop_reason!r}")
    parsed = json.loads(response.content[0].text)
    return parsed, usage.input_tokens, usage.output_tokens


def _llm_cost_inr(input_tokens: int, output_tokens: int) -> Decimal:
    usd = (
        Decimal(input_tokens) / 1_000_000 * HAIKU_USD_PER_MTOK_INPUT
        + Decimal(output_tokens) / 1_000_000 * HAIKU_USD_PER_MTOK_OUTPUT
    )
    return usd * USD_INR


def _maybe_fire_spend_alert(db, org_uuid: uuid.UUID) -> None:
    """Staff alert when MTD estimated AI spend crosses the threshold (FR-8).

    Fires once per org per calendar month (Redis SET NX). Best-effort
    everywhere: alerting must never affect the pipeline outcome (NFR-2).
    The epic's "daily rollup" is lazy/on-demand, so the spend-write — the only
    moment spend increases — is the reliable hook.
    """
    from datetime import UTC, datetime

    if settings.ai_spend_alert_inr <= 0:
        return  # explicit off switch — 0 must disable, not alert-on-everything

    now = datetime.now(UTC)
    mtd_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    mtd = db.execute(
        select(func.coalesce(func.sum(AIUsage.cost_estimate), 0)).where(
            AIUsage.organization_id == org_uuid, AIUsage.created_at >= mtd_start
        )
    ).scalar_one()
    if Decimal(mtd) < settings.ai_spend_alert_inr:
        return

    # NX = atomic once-per-month claim; TTL comfortably outlives the month.
    flag = f"ai-spend-alert:{org_uuid}:{now.strftime('%Y-%m')}"
    try:
        claimed = get_redis().set(flag, "1", nx=True, ex=45 * 86400)
    except Exception:  # noqa: BLE001 — a missed alert is tolerable; a broken pipeline is not
        log.warning("ai_notes: spend-alert flag unavailable for org %s", org_uuid)
        return
    if not claimed:
        return

    mtd_str = f"{Decimal(mtd).quantize(_TWO_DP)}"
    # Stable message — the App Insights alert rule keys on it (deploy-time config).
    log.warning(
        "konnexa.ai.spend_alert org=%s mtd_inr=%s threshold=%s",
        org_uuid,
        mtd_str,
        settings.ai_spend_alert_inr,
    )
    org = db.get(Organization, org_uuid)
    from app.services import email

    email.send_ai_spend_alert(
        org_name=org.name if org else str(org_uuid),
        org_id=str(org_uuid),
        mtd_inr=mtd_str,
        threshold_inr=settings.ai_spend_alert_inr,
    )


def run_ai_notes_pipeline(call_id: str, org_id: str, triggered_at: float | None = None) -> None:
    """Recording → transcript → notes. Writes call_ai_notes + ai_usage, nothing else.

    triggered_at (unix time, set by the recording webhook) makes latency_ms an
    honest callback-receipt → row-completed measurement; absent it falls back
    to pipeline-start → completed.
    """
    started = time.time() if triggered_at is None else triggered_at
    call_uuid = uuid.UUID(call_id)
    org_uuid = uuid.UUID(org_id)

    rls_token = set_rls_org_id(org_id)
    try:
        with SessionLocal() as db:
            # Toggle-off between enqueue and consume must not produce notes.
            if not check_entitlement(db, org_uuid, SERVICE_AI_ASSIST):
                log.info("ai_notes: org %s not entitled at worker entry — skipping", org_id)
                return
            if db.get(CallAINote, call_uuid) is not None:
                log.info("ai_notes: call %s already processed — skipping (idempotent)", call_id)
                return
            call = db.get(Call, call_uuid)
            org = db.get(Organization, org_uuid)
            if call is None or org is None or not call.recording_url:
                log.warning("ai_notes: call %s not processable (missing call/org/url)", call_id)
                return

            note = CallAINote(call_id=call_uuid, organization_id=org_uuid, status="pending")
            db.add(note)
            try:
                db.commit()
            except IntegrityError:
                # Lost a check-then-insert race with a concurrent run (webhook
                # replay / Service Bus redelivery) — the winner owns this call.
                db.rollback()
                log.info("ai_notes: call %s already being processed — skipping", call_id)
                return

            stt_seconds: Decimal | None = None
            stt_cost: Decimal | None = None
            input_tokens = 0
            output_tokens = 0
            try:
                result = transcription.transcribe_recording(call.recording_url, org)
                if result.duration_seconds is not None:
                    stt_seconds = Decimal(str(result.duration_seconds)).quantize(_TWO_DP)
                stt_cost = result.cost_estimate_inr

                codes = list(
                    db.scalars(
                        select(DispositionCode.code).where(
                            DispositionCode.organization_id == org_uuid
                        )
                    )
                )
                parsed, input_tokens, output_tokens = _generate_notes(result.transcript, codes)

                summary = (parsed.get("summary") or "").strip()
                if not summary:
                    # A blank note rendered as success is worse than no note —
                    # same rule as 2.1's empty-transcript rejection.
                    raise AINotesError("LLM returned an empty summary")
                suggested = parsed.get("suggested_disposition")
                note.summary = summary
                # Schema constrains shape, not membership — never store a
                # hallucinated code (AC-2).
                note.suggested_disposition = suggested if suggested in codes else None
                note.task_draft = parsed.get("task_draft")
                note.language = result.language
                # max(0, …): triggered_at is set on the webhook host; clock skew
                # must not persist negative latency.
                note.latency_ms = max(0, int((time.time() - started) * 1000))
                note.status = "completed"
            except Exception:
                # NFR-2: fail silent — a failed row, a log line, nothing else.
                log.exception("ai_notes: pipeline failed for call %s", call_id)
                # A DB-stage failure poisons the transaction; roll back so the
                # failed-status + usage writes below can still commit.
                db.rollback()
                note = db.merge(note)
                note.status = "failed"
                note.summary = None
                note.suggested_disposition = None
                note.task_draft = None
            finally:
                # AD-6: one ai_usage row per run — failed runs still spent money.
                had_spend = stt_cost is not None or input_tokens or output_tokens
                cost = Decimal("0")
                if stt_cost is not None:
                    cost += stt_cost
                if input_tokens or output_tokens:
                    cost += _llm_cost_inr(input_tokens, output_tokens)
                try:
                    db.add(
                        AIUsage(
                            organization_id=org_uuid,
                            call_id=call_uuid,
                            stt_seconds=stt_seconds,
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            # had_spend, not truthiness: Decimal("0") is falsy,
                            # and a true zero-cost run is not an unknown cost.
                            cost_estimate=cost.quantize(_TWO_DP) if had_spend else None,
                        )
                    )
                    db.commit()
                except Exception:
                    # Last resort (DB down): nothing to persist to — log and
                    # stay silent rather than crash the consumer (NFR-2).
                    log.exception("ai_notes: could not persist usage/status for call %s", call_id)
                    db.rollback()
                else:
                    try:
                        _maybe_fire_spend_alert(db, org_uuid)
                    except Exception:  # noqa: BLE001 — alerting never affects the pipeline
                        log.exception("ai_notes: spend-alert check failed for org %s", org_id)
    finally:
        reset_rls_org_id(rls_token)

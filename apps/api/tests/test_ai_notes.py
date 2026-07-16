"""Story 2.2 — recording webhook trigger, AI notes pipeline, GET endpoint.

No live Anthropic/STT calls: transcription is mocked at the module seam and
the LLM at the client seam (realistic response shapes — the 2.1 review lesson).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import fakeredis
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.ai import AIUsage, CallAINote
from app.models.calls import Call
from app.models.crm import Task
from app.models.dialler import DispositionCode
from app.models.identity import Organization
from app.models.ops import WebhookEvent
from app.services import ai_notes
from app.services.transcription import TranscriptionError, TranscriptionResult
from tests.conftest import TEST_ORG_ID

CONF_SID = "CF" + "1" * 32
CALL_SID = "CA" + "2" * 32
REC_SID = "RE" + "3" * 32


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def webhook_redis(monkeypatch):
    """FakeRedis for the webhook module (autouse fixture only covers entitlements)."""
    from app.api.routes import webhooks as webhooks_module

    r = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(webhooks_module, "get_redis", lambda: r)
    return r


@pytest.fixture()
def owner_headers(db, org):
    """Bearer token for an org owner — call-data endpoints are role-scoped now
    and no longer accept header-only auth."""
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    user = User(
        email=f"owner-{uuid.uuid4().hex[:6]}@{org.slug}.example",
        full_name="Owner",
        password_hash=hash_password("x" * 10),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role="owner"))
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role="owner")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def recorded_call(db, org):
    call = Call(
        organization_id=org.id,
        direction="outbound",
        call_type="pstn",
        status="completed",
        twilio_call_sid=CALL_SID,
        conference_sid=CONF_SID,
        duration_seconds=300,
        started_at=datetime.now(UTC),
    )
    db.add(call)
    db.commit()
    return call


@pytest.fixture()
def pipeline_recorder(monkeypatch):
    """Capture pipeline invocations from the webhook's BackgroundTask path."""
    calls: list[tuple] = []
    monkeypatch.setattr(ai_notes, "run_ai_notes_pipeline", lambda *a: calls.append(a))
    return calls


def _post_recording(client, **overrides):
    form = {
        "RecordingSid": REC_SID,
        "RecordingStatus": "completed",
        "RecordingUrl": "https://api.twilio.com/rec/" + REC_SID,
        "ConferenceSid": CONF_SID,
    }
    form.update(overrides)
    return client.post("/v1/webhooks/twilio/recording-status", data=form)


STT_OK = TranscriptionResult(
    transcript="haan, demo agle hafte fix karte hain",
    language="hi-IN",
    duration_seconds=300.0,
    cost_estimate_inr=Decimal("2.50"),
)

LLM_JSON = {
    "summary": "Prospect agreed to a product demo next week.",
    "suggested_disposition": "callback_requested",
    "task_draft": {"title": "Book demo call", "description": None, "due_hint": "next week"},
}


def _fake_llm_client(payload=LLM_JSON, stop_reason="end_turn", in_tok=1200, out_tok=300):
    response = SimpleNamespace(
        stop_reason=stop_reason,
        content=[SimpleNamespace(text=json.dumps(payload))],
        usage=SimpleNamespace(input_tokens=in_tok, output_tokens=out_tok),
    )
    requests: list[dict] = []

    def create(**kwargs):
        requests.append(kwargs)
        return response

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    client._requests = requests
    return client


@pytest.fixture()
def llm(monkeypatch):
    client = _fake_llm_client()
    monkeypatch.setattr(ai_notes, "_make_client", lambda: client)
    return client


@pytest.fixture()
def stt_ok(monkeypatch):
    calls: list[tuple] = []

    def fake(url, org):
        calls.append((url, org))
        return STT_OK

    monkeypatch.setattr(ai_notes.transcription, "transcribe_recording", fake)
    return calls


@pytest.fixture()
def disposition_codes(db, org):
    for code in ("callback_requested", "not_interested"):
        db.add(DispositionCode(organization_id=org.id, code=code, label=code))
    db.commit()


# ---------------------------------------------------------------------------
# Recording webhook
# ---------------------------------------------------------------------------


def test_recording_webhook_stores_fields_and_triggers_pipeline(
    client, db, recorded_call, webhook_redis, pipeline_recorder
):
    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))

    response = _post_recording(client)
    assert response.status_code == 204

    db.expire_all()
    call = db.get(Call, recorded_call.id)
    assert call.recording_sid == REC_SID
    assert call.recording_url.endswith(REC_SID)

    stored = db.scalars(
        select(WebhookEvent).where(WebhookEvent.provider_event_id == f"{REC_SID}-completed")
    ).all()
    assert len(stored) == 1 and stored[0].event_type == "voice.recording"

    # Entitled org (fixture grants ai_assist) → BackgroundTask fired post-response.
    assert len(pipeline_recorder) == 1
    assert pipeline_recorder[0][0] == str(recorded_call.id)
    assert pipeline_recorder[0][1] == str(TEST_ORG_ID)


def test_recording_webhook_not_entitled_enqueues_nothing(
    client, db, webhook_redis, pipeline_recorder
):
    bare_org = Organization(id=uuid.uuid4(), name="Bare", slug=f"bare-{uuid.uuid4().hex[:6]}")
    db.add(bare_org)
    db.flush()
    call = Call(
        organization_id=bare_org.id,
        direction="outbound",
        call_type="pstn",
        status="completed",
        twilio_call_sid="CA" + "9" * 32,
        conference_sid="CF" + "9" * 32,
    )
    db.add(call)
    db.commit()
    webhook_redis.set(f"dialler:conf-org:CF{'9' * 32}", str(bare_org.id))

    response = _post_recording(client, ConferenceSid="CF" + "9" * 32)
    assert response.status_code == 204

    db.expire_all()
    assert db.get(Call, call.id).recording_sid == REC_SID  # fields still land
    assert pipeline_recorder == []  # AC-1 / 2.4: no ai_assist → nothing enqueued


def test_recording_webhook_unresolvable_org_stores_raw_and_returns_204(
    client, db, webhook_redis, pipeline_recorder
):
    response = _post_recording(client, ConferenceSid="CF" + "0" * 32)
    assert response.status_code == 204
    stored = db.scalars(
        select(WebhookEvent).where(WebhookEvent.provider_event_id == f"{REC_SID}-completed")
    ).all()
    assert len(stored) == 1 and stored[0].organization_id is None
    assert pipeline_recorder == []


def test_recording_webhook_ignores_non_completed_status(
    client, db, recorded_call, webhook_redis, pipeline_recorder
):
    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))
    response = _post_recording(client, RecordingStatus="in-progress")
    assert response.status_code == 204
    db.expire_all()
    assert db.get(Call, recorded_call.id).recording_sid is None
    assert pipeline_recorder == []


def test_recording_webhook_replay_does_not_reenqueue(
    client, db, recorded_call, webhook_redis, pipeline_recorder
):
    """A Twilio retry of the same callback must not trigger a second paid run."""
    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))
    assert _post_recording(client).status_code == 204
    assert _post_recording(client).status_code == 204  # replay

    stored = db.scalars(
        select(WebhookEvent).where(WebhookEvent.provider_event_id == f"{REC_SID}-completed")
    ).all()
    assert len(stored) == 1
    assert len(pipeline_recorder) == 1  # exactly one trigger despite the replay


def test_recording_webhook_rejects_invalid_signature(
    client, db, recorded_call, webhook_redis, pipeline_recorder, monkeypatch
):
    from app.api.routes import webhooks as webhooks_module

    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))
    monkeypatch.setattr(webhooks_module, "_validate_signature", lambda request, form: False)

    response = _post_recording(client)
    assert response.status_code == 403
    db.expire_all()
    assert db.get(Call, recorded_call.id).recording_sid is None
    assert pipeline_recorder == []


def test_recording_webhook_rejects_non_twilio_url(
    client, db, recorded_call, webhook_redis, pipeline_recorder
):
    """The pipeline fetches this URL with subaccount creds — never store foreign hosts."""
    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))
    response = _post_recording(client, RecordingUrl="https://evil.example/steal-creds")
    assert response.status_code == 204
    db.expire_all()
    assert db.get(Call, recorded_call.id).recording_url is None
    assert pipeline_recorder == []


def test_recording_webhook_empty_url_does_not_enqueue(
    client, db, recorded_call, webhook_redis, pipeline_recorder
):
    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))
    response = _post_recording(client, RecordingUrl="")
    assert response.status_code == 204
    db.expire_all()
    assert db.get(Call, recorded_call.id).recording_url is None
    assert pipeline_recorder == []


def test_recording_webhook_service_bus_branch(
    client, db, recorded_call, webhook_redis, pipeline_recorder, monkeypatch
):
    from app.api.routes import webhooks as webhooks_module

    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))
    monkeypatch.setattr(settings, "azure_service_bus_namespace", "sb.example.net")
    enqueued: list[dict] = []
    monkeypatch.setattr(webhooks_module, "enqueue_workflow", enqueued.append)

    assert _post_recording(client).status_code == 204
    assert pipeline_recorder == []  # BackgroundTask path not used
    assert len(enqueued) == 1
    payload = enqueued[0]
    assert payload["type"] == "ai_call_notes"
    assert payload["call_id"] == str(recorded_call.id)
    assert payload["org_id"] == str(TEST_ORG_ID)
    assert isinstance(payload["triggered_at"], float)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def _run(call, org_id=TEST_ORG_ID):
    ai_notes.run_ai_notes_pipeline(str(call.id), str(org_id))


@pytest.fixture()
def url_on_call(db, recorded_call):
    recorded_call.recording_url = f"https://api.twilio.com/rec/{REC_SID}"
    db.commit()
    return recorded_call


def test_pipeline_success_writes_note_and_usage(
    db, org, url_on_call, stt_ok, llm, disposition_codes
):
    _run(url_on_call)

    note = db.get(CallAINote, url_on_call.id)
    assert note.status == "completed"
    assert note.summary == LLM_JSON["summary"]
    assert note.suggested_disposition == "callback_requested"
    assert note.task_draft["title"] == "Book demo call"
    assert note.language == "hi-IN"
    assert note.latency_ms is not None and note.latency_ms >= 0

    usage = db.scalars(select(AIUsage).where(AIUsage.call_id == url_on_call.id)).one()
    assert usage.stt_seconds == Decimal("300.00")
    assert usage.input_tokens == 1200 and usage.output_tokens == 300
    # ₹2.50 STT + (1200/1M*$1 + 300/1M*$5) * ₹88 = 2.50 + 0.2376 → 2.74
    assert usage.cost_estimate == Decimal("2.74")

    # AD-6: prompt got exactly transcript + codes; system prefix cache-marked.
    request = llm._requests[0]
    assert request["model"] == settings.ai_notes_model
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert STT_OK.transcript in request["messages"][0]["content"]
    assert "callback_requested" in request["messages"][0]["content"]


def test_pipeline_is_idempotent_on_replay(db, org, url_on_call, stt_ok, llm, disposition_codes):
    _run(url_on_call)
    _run(url_on_call)  # Service Bus redelivery / Twilio webhook retry
    assert len(stt_ok) == 1  # transcription ran exactly once
    assert len(db.scalars(select(AIUsage).where(AIUsage.call_id == url_on_call.id)).all()) == 1


def test_pipeline_empty_summary_fails_the_run(db, org, url_on_call, stt_ok, monkeypatch):
    """A blank note rendered as success is worse than no note (2.1 rule)."""
    client = _fake_llm_client(payload={**LLM_JSON, "summary": "   "})
    monkeypatch.setattr(ai_notes, "_make_client", lambda: client)
    _run(url_on_call)
    note = db.get(CallAINote, url_on_call.id)
    assert note.status == "failed"
    assert note.summary is None
    # Tokens were still spent on the failed run — usage records them.
    usage = db.scalars(select(AIUsage).where(AIUsage.call_id == url_on_call.id)).one()
    assert usage.input_tokens == 1200


def test_pipeline_nulls_hallucinated_disposition(
    db, org, url_on_call, stt_ok, monkeypatch, disposition_codes
):
    client = _fake_llm_client(payload={**LLM_JSON, "suggested_disposition": "made_up_code"})
    monkeypatch.setattr(ai_notes, "_make_client", lambda: client)
    _run(url_on_call)
    note = db.get(CallAINote, url_on_call.id)
    assert note.status == "completed"
    assert note.suggested_disposition is None


def test_pipeline_stt_failure_is_silent_and_writes_nothing_else(
    db, org, url_on_call, llm, monkeypatch
):
    def boom(url, org):
        raise TranscriptionError("provider unavailable")

    monkeypatch.setattr(ai_notes.transcription, "transcribe_recording", boom)
    tasks_before = len(db.scalars(select(Task)).all())

    _run(url_on_call)

    note = db.get(CallAINote, url_on_call.id)
    assert note.status == "failed"
    assert note.summary is None and note.task_draft is None
    usage = db.scalars(select(AIUsage).where(AIUsage.call_id == url_on_call.id)).one()
    assert usage.input_tokens == 0 and usage.cost_estimate is None
    # AD-4: the worker wrote nothing else.
    assert len(db.scalars(select(Task)).all()) == tasks_before
    db.expire_all()
    assert db.get(Call, url_on_call.id).status == "completed"  # Call untouched


def test_pipeline_llm_failure_still_records_stt_spend(db, org, url_on_call, stt_ok, monkeypatch):
    def no_client():
        raise ai_notes.AINotesError("ANTHROPIC_API_KEY is not configured")

    monkeypatch.setattr(ai_notes, "_make_client", no_client)
    _run(url_on_call)

    note = db.get(CallAINote, url_on_call.id)
    assert note.status == "failed"
    usage = db.scalars(select(AIUsage).where(AIUsage.call_id == url_on_call.id)).one()
    assert usage.stt_seconds == Decimal("300.00")
    assert usage.cost_estimate == Decimal("2.50")  # STT spend isn't refunded (AC-3)


def test_pipeline_skips_when_entitlement_revoked(db, url_on_call, stt_ok, llm, monkeypatch):
    from app.models.entitlements import OrgEntitlement

    for row in db.scalars(select(OrgEntitlement).where(OrgEntitlement.service == "ai_assist")):
        row.granted = False
    db.commit()

    _run(url_on_call)
    assert db.get(CallAINote, url_on_call.id) is None
    assert stt_ok == []


# ---------------------------------------------------------------------------
# GET /v1/calls/{id}/ai-notes
# ---------------------------------------------------------------------------


def test_get_ai_notes_returns_note(client, db, org, recorded_call, owner_headers):
    db.add(
        CallAINote(
            call_id=recorded_call.id,
            organization_id=org.id,
            status="completed",
            summary="Done deal.",
            suggested_disposition="callback_requested",
            task_draft={"title": "Send quote", "description": None, "due_hint": None},
            language="hi-IN",
            latency_ms=8000,
        )
    )
    db.commit()

    response = client.get(f"/v1/calls/{recorded_call.id}/ai-notes", headers=owner_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["summary"] == "Done deal."
    assert body["task_draft"]["title"] == "Send quote"
    assert body["latency_ms"] == 8000


def test_get_ai_notes_404_when_absent(client, recorded_call, owner_headers):
    response = client.get(f"/v1/calls/{recorded_call.id}/ai-notes", headers=owner_headers)
    assert response.status_code == 404


def test_get_ai_notes_404_cross_org(client, db, org, recorded_call, owner_headers):
    other = Organization(id=uuid.uuid4(), name="Other", slug=f"other-{uuid.uuid4().hex[:6]}")
    db.add(other)
    db.flush()
    db.add(CallAINote(call_id=recorded_call.id, organization_id=other.id, status="completed"))
    db.commit()

    response = client.get(f"/v1/calls/{recorded_call.id}/ai-notes", headers=owner_headers)
    assert response.status_code == 404  # note belongs to another org


def test_get_ai_notes_requires_auth(client, recorded_call):
    response = client.get(f"/v1/calls/{recorded_call.id}/ai-notes")
    assert response.status_code in (401, 422)


# ---------------------------------------------------------------------------
# Story 2.4 — spend alert + toggle-off
# ---------------------------------------------------------------------------


@pytest.fixture()
def ai_redis(monkeypatch):
    """FakeRedis for the ai_notes module (spend-alert NX flag)."""
    r = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(ai_notes, "get_redis", lambda: r)
    return r


@pytest.fixture()
def alert_email(monkeypatch):
    from app.services import email

    calls: list[dict] = []
    monkeypatch.setattr(email, "send_ai_spend_alert", lambda **kw: calls.append(kw))
    return calls


def _second_recorded_call(db, org):
    call = Call(
        organization_id=org.id,
        direction="outbound",
        call_type="pstn",
        status="completed",
        twilio_call_sid="CA" + uuid.uuid4().hex,
        recording_url="https://api.twilio.com/rec/RE-second",
    )
    db.add(call)
    db.commit()
    return call


def _seed_mtd_spend(db, org, total="2100.00"):
    from decimal import Decimal as D

    call = _second_recorded_call(db, org)
    db.add(
        AIUsage(
            organization_id=org.id,
            call_id=call.id,
            stt_seconds=D("600.00"),
            input_tokens=100,
            output_tokens=10,
            cost_estimate=D(total),
        )
    )
    db.commit()


def test_spend_alert_fires_once_per_month(
    db, org, url_on_call, stt_ok, llm, disposition_codes, ai_redis, alert_email, caplog
):
    import logging as _logging

    _seed_mtd_spend(db, org)  # already over ₹2,000 this month

    with caplog.at_level(_logging.WARNING, logger="app.services.ai_notes"):
        _run(url_on_call)
        # A second pipeline run the same month must not re-alert (NX flag).
        second = _second_recorded_call(db, org)
        _run(second)

    assert len(alert_email) == 1
    assert alert_email[0]["org_id"] == str(org.id)
    assert float(alert_email[0]["mtd_inr"]) >= 2000
    warnings = [r for r in caplog.records if "konnexa.ai.spend_alert" in r.getMessage()]
    assert len(warnings) == 1  # the App Insights hook fires exactly once too


def test_spend_alert_not_fired_below_threshold(
    db, org, url_on_call, stt_ok, llm, disposition_codes, ai_redis, alert_email
):
    _run(url_on_call)  # one call's spend (~₹2.74) — nowhere near the threshold
    assert alert_email == []


def test_spend_alert_redis_down_never_breaks_pipeline(
    db, org, url_on_call, stt_ok, llm, disposition_codes, alert_email, monkeypatch
):
    def boom():
        raise ConnectionError("redis down")

    monkeypatch.setattr(ai_notes, "get_redis", boom)
    _seed_mtd_spend(db, org)

    _run(url_on_call)  # must not raise

    note = db.get(CallAINote, url_on_call.id)
    assert note.status == "completed"
    assert alert_email == []  # alert skipped, not crashed


def test_recording_webhook_toggle_off_stops_pipeline(
    client, db, org, recorded_call, webhook_redis, pipeline_recorder
):
    """AC-3: staff disables ai_assist → the next completed call enqueues nothing.
    Revokes exactly like the platform PATCH does (write + cache invalidation)."""
    from app.services.entitlements import (
        check_entitlement,
        invalidate_entitlements,
        set_entitlements,
    )

    webhook_redis.set(f"dialler:conf-org:{CONF_SID}", str(TEST_ORG_ID))

    # Prime the entitlement cache first — the test must prove the PATCH-style
    # invalidation defeats the 300s cached grant, not merely a cold cache.
    assert check_entitlement(db, org.id, "ai_assist") is True

    set_entitlements(db, org.id, {"ai_assist": False})
    db.commit()
    invalidate_entitlements(org.id)

    response = _post_recording(client)
    assert response.status_code == 204
    db.expire_all()
    assert db.get(Call, recorded_call.id).recording_sid == REC_SID  # recording still lands
    assert pipeline_recorder == []  # but the pipeline is off


def test_send_ai_spend_alert_escapes_and_targets_staff(monkeypatch):
    from app.services import email as email_module

    sent: list[dict] = []
    monkeypatch.setattr(email_module, "_send", lambda **kw: sent.append(kw))

    email_module.send_ai_spend_alert(
        org_name='<a href="https://evil.example">Click</a>\r\nBcc: x',
        org_id="11111111-1111-1111-1111-111111111111",
        mtd_inr="2100.00",
        threshold_inr=2000,
    )

    assert len(sent) == 1
    assert sent[0]["to"] == settings.approval_notification_email
    assert "\n" not in sent[0]["subject"] and "\r" not in sent[0]["subject"]
    assert '<a href="https://evil.example">' not in sent[0]["html"]  # escaped
    assert "&lt;a href=" in sent[0]["html"]
    assert "/orgs/11111111-1111-1111-1111-111111111111" in sent[0]["html"]


def test_spend_alert_threshold_zero_disables(
    db, org, url_on_call, stt_ok, llm, disposition_codes, ai_redis, alert_email, monkeypatch
):
    monkeypatch.setattr(settings, "ai_spend_alert_inr", 0)
    _seed_mtd_spend(db, org)
    _run(url_on_call)
    assert alert_email == []  # 0 = off switch, not alert-on-everything


def test_recording_webhook_direct_dial_resolves_org_from_query_param(
    client, db, recorded_call, webhook_redis, pipeline_recorder
):
    # Softphone <Dial> recordings have no conference/dialler Redis mapping —
    # the org rides the callback URL (signature-covered). Without this
    # resolution path the recording is stored raw and silently dropped.
    response = client.post(
        f"/v1/webhooks/twilio/recording-status?org_id={TEST_ORG_ID}",
        data={
            "RecordingSid": REC_SID,
            "RecordingStatus": "completed",
            "RecordingUrl": "https://api.twilio.com/rec/" + REC_SID,
            "CallSid": CALL_SID,
        },
    )
    assert response.status_code == 204

    db.expire_all()
    call = db.get(Call, recorded_call.id)
    assert call.recording_sid == REC_SID
    assert len(pipeline_recorder) == 1
    assert pipeline_recorder[0][0] == str(recorded_call.id)


def test_recording_webhook_garbage_org_param_is_ignored(
    client, db, recorded_call, webhook_redis, pipeline_recorder
):
    response = client.post(
        "/v1/webhooks/twilio/recording-status?org_id=not-a-uuid",
        data={
            "RecordingSid": REC_SID,
            "RecordingStatus": "completed",
            "RecordingUrl": "https://api.twilio.com/rec/" + REC_SID,
            "CallSid": CALL_SID,
        },
    )
    assert response.status_code == 204
    assert pipeline_recorder == []


# ---------------------------------------------------------------------------
# GET /v1/calls/{id}/recording (authenticated audio passthrough)
# ---------------------------------------------------------------------------

MASTER_SID = "AC" + "b" * 32


def _seed_recording_url(db, org, call, *, owner_sid: str):
    org.twilio_subaccount_sid = "AC" + "1" * 32
    call.recording_url = (
        f"https://api.twilio.com/2010-04-01/Accounts/{owner_sid}/Recordings/{REC_SID}"
    )
    db.commit()


def _stub_audio(monkeypatch, content=b"0123456789", status=200):
    """Replace the module-level httpx.get the range server uses; capture auth."""
    import httpx as _httpx

    from app.api.routes import calls as calls_routes

    calls_routes._AUDIO_CACHE.clear()
    seen: dict = {}

    def fake_get(url, auth=None, timeout=None):
        seen["url"], seen["auth"] = str(url), auth
        seen["fetches"] = seen.get("fetches", 0) + 1
        return _httpx.Response(status, content=content, headers={"Content-Type": "audio/mpeg"})

    monkeypatch.setattr(calls_routes.httpx, "get", fake_get)
    return seen


def _master_creds(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "twilio_account_sid", MASTER_SID)
    monkeypatch.setattr(settings, "twilio_auth_token", "master-token")


def test_stream_recording_serves_full_body_with_master_auth(
    client, db, org, recorded_call, monkeypatch, owner_headers
):
    # Softphone recordings live on the MASTER account; the endpoint must pick
    # the owning account's creds from the URL (same rule as the AI pipeline).
    _master_creds(monkeypatch)
    _seed_recording_url(db, org, recorded_call, owner_sid=MASTER_SID)
    seen = _stub_audio(monkeypatch)

    response = client.get(f"/v1/calls/{recorded_call.id}/recording", headers=owner_headers)
    assert response.status_code == 200
    assert response.content == b"0123456789"
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-length"] == "10"
    assert seen["auth"] == (MASTER_SID, "master-token")
    assert seen["url"].endswith(f"{REC_SID}.mp3")  # extensionless → .mp3


def test_stream_recording_range_semantics(
    client, db, org, recorded_call, monkeypatch, owner_headers
):
    # The seek bar only works when ranges are honoured EXACTLY (RFC 7233):
    # bounded, open-ended, and suffix ranges → 206; unsatisfiable → 416.
    _master_creds(monkeypatch)
    _seed_recording_url(db, org, recorded_call, owner_sid=MASTER_SID)
    seen = _stub_audio(monkeypatch)
    url = f"/v1/calls/{recorded_call.id}/recording"

    r = client.get(url, headers={**owner_headers, "Range": "bytes=2-5"})
    assert (r.status_code, r.content) == (206, b"2345")
    assert r.headers["content-range"] == "bytes 2-5/10"

    r = client.get(url, headers={**owner_headers, "Range": "bytes=7-"})
    assert (r.status_code, r.content) == (206, b"789")
    assert r.headers["content-range"] == "bytes 7-9/10"

    r = client.get(url, headers={**owner_headers, "Range": "bytes=-3"})
    assert (r.status_code, r.content) == (206, b"789")
    assert r.headers["content-range"] == "bytes 7-9/10"

    # End clamped to the file size.
    r = client.get(url, headers={**owner_headers, "Range": "bytes=8-999"})
    assert (r.status_code, r.content) == (206, b"89")

    # Start beyond EOF / garbage → 416 with the total advertised.
    r = client.get(url, headers={**owner_headers, "Range": "bytes=99-"})
    assert r.status_code == 416
    assert r.headers["content-range"] == "bytes */10"
    r = client.get(url, headers={**owner_headers, "Range": "bytes=zz-5"})
    assert r.status_code == 416

    # One upstream fetch served every request above (scrub-session cache).
    assert seen["fetches"] == 1


def test_stream_recording_404_when_no_recording(client, db, org, recorded_call, owner_headers):
    recorded_call.recording_url = None
    db.commit()
    response = client.get(f"/v1/calls/{recorded_call.id}/recording", headers=owner_headers)
    assert response.status_code == 404


def test_stream_recording_refuses_foreign_account_url(
    client, db, org, recorded_call, monkeypatch, owner_headers
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "twilio_account_sid", MASTER_SID)
    monkeypatch.setattr(settings, "twilio_auth_token", "master-token")
    _seed_recording_url(db, org, recorded_call, owner_sid="AC" + "f" * 32)

    response = client.get(f"/v1/calls/{recorded_call.id}/recording", headers=owner_headers)
    assert response.status_code == 502


def test_calls_list_carries_ai_summary(client, db, org, recorded_call):
    # The summary rides the row — hiding it behind the Recording expander
    # buried the most useful column (found live). The call log is role-scoped
    # now, so authenticate as an owner (header-only auth no longer suffices).
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    owner = User(
        email=f"owner-sum@{org.slug}.example",
        full_name="Owner",
        password_hash=hash_password("x" * 10),
    )
    db.add(owner)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=owner.id, role="owner"))
    db.add(
        CallAINote(
            call_id=recorded_call.id,
            organization_id=org.id,
            status="completed",
            summary="Prospect asked for a callback after breakfast.",
        )
    )
    db.commit()
    token = create_access_token(user_id=str(owner.id), org_id=str(org.id), role="owner")

    rows = client.get("/v1/calls", headers={"Authorization": f"Bearer {token}"}).json()
    row = next(r for r in rows if r["id"] == str(recorded_call.id))
    assert row["ai_summary"] == "Prospect asked for a callback after breakfast."

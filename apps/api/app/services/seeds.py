"""Seed content for new sales-team orgs (Story 5.2, FR-15).

Called from BOTH org-creation paths (self-serve register, platform console)
after the org row is flushed. Idempotent per category: a category is seeded
only when the org has none of that content yet, so re-provisioning never
duplicates and orgs that already customised are never touched. Existing orgs
are not retroactively seeded — there is no backfill.

Everything created here is an org-owned editable copy, not a shared record.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.crm import Tag
from app.models.dialler import DispositionCode
from app.models.templates import Template

log = logging.getLogger(__name__)

# (kind/channel, name, body) — the sales pack: intro, follow-up,
# site-visit/demo confirmation, re-engagement, per channel.
# Inbox quick replies (kind="canned") — the composer's template picker offers
# these on every channel; sales teams expect a starter set on day one.
_CANNED_PACK: list[tuple[str, str]] = [
    ("Quick reply — greeting", "Hi {{name}}! Thanks for reaching out — how can I help you today?"),
    (
        "Quick reply — will call back",
        "Hi {{name}}, got your message — I'll call you back shortly. "
        "Is there a time that works best?",
    ),
    (
        "Quick reply — thanks & close",
        "Thank you {{name}}! Feel free to message us here anytime — happy to help.",
    ),
]

_TEMPLATE_PACK: list[tuple[str, str, str]] = [
    (
        "whatsapp",
        "Intro — new lead",
        "Hi {{name}}, this is {{agent_name}} from {{company}}. Thanks for your "
        "interest — when is a good time for a quick call to understand what "
        "you're looking for?",
    ),
    (
        "whatsapp",
        "Follow-up — after call",
        "Hi {{name}}, great speaking with you today! As discussed, here are the "
        "details: {{details}}. Reply here anytime if you have questions.",
    ),
    (
        "whatsapp",
        "Visit/demo confirmation",
        "Hi {{name}}, confirming your {{visit_type}} on {{date}} at {{time}}. "
        "Address/link: {{location}}. Reply YES to confirm or suggest another slot.",
    ),
    (
        "whatsapp",
        "Re-engagement",
        "Hi {{name}}, it's been a while since we spoke about {{topic}}. We've "
        "helped several teams like yours since — worth a fresh look? Happy to "
        "share what's new.",
    ),
    (
        "sms",
        "Intro — new lead (SMS)",
        "Hi {{name}}, {{agent_name}} from {{company}} here. Thanks for your "
        "enquiry — may I call you to discuss? Reply with a good time.",
    ),
    (
        "sms",
        "Follow-up — after call (SMS)",
        "Hi {{name}}, thanks for your time today. Details as discussed: "
        "{{details}}. Questions? Just reply to this message.",
    ),
    (
        "sms",
        "Visit/demo confirmation (SMS)",
        "Hi {{name}}, confirming your {{visit_type}} on {{date}} at {{time}}. "
        "Reply YES to confirm.",
    ),
    (
        "sms",
        "Re-engagement (SMS)",
        "Hi {{name}}, following up on your earlier interest in {{topic}}. "
        "Shall we reconnect this week?",
    ),
]

# (code, label, triggers_dnc, retry_after_min, max_retries, sort_order)
_DISPOSITION_PACK: list[tuple[str, str, bool, int | None, int, int]] = [
    ("interested", "Interested", False, None, 0, 1),
    ("callback", "Callback requested", False, 60, 3, 2),
    ("not_interested", "Not interested", False, None, 0, 3),
    ("wrong_number", "Wrong number", False, None, 0, 4),
    # triggers_dnc=True: submitting this disposition adds the phone to the
    # org's DNC list via the existing dialler flow (FR-15 requirement).
    ("dnc", "Do not contact", True, None, 0, 5),
]

# (name, color)
_TAG_PACK: list[tuple[str, str]] = [
    ("Hot lead", "rose"),
    ("Follow up", "amber"),
    ("Customer", "emerald"),
]


def seed_org_defaults(db: Session, org_id: uuid.UUID) -> dict[str, int]:
    """Seed templates, disposition codes, and tags for a freshly created org.

    Flushes but does not commit — the caller's transaction owns the commit,
    so seeding can never leave a half-created org behind.
    """
    from app.db.session import set_org_context

    # templates/disposition_codes/tags carry FORCE RLS; both creation paths
    # (register, platform console) run without a tenant GUC, so the inserts
    # would be rejected in production without this transaction-local context.
    # (The test schema has no policies — do not remove this on green tests.)
    set_org_context(db, org_id)

    created = {"templates": 0, "disposition_codes": 0, "tags": 0}

    if db.scalar(select(Template.id).where(Template.organization_id == org_id)) is None:
        for channel, name, body in _TEMPLATE_PACK:
            db.add(
                Template(
                    organization_id=org_id,
                    name=name,
                    kind=channel,
                    channel_type=channel,
                    language="en",
                    body=body,
                    variables={},
                    status="draft",
                )
            )
            created["templates"] += 1
        for name, body in _CANNED_PACK:
            db.add(
                Template(
                    organization_id=org_id,
                    name=name,
                    kind="canned",
                    channel_type="whatsapp",
                    language="en",
                    body=body,
                    variables={},
                    status="approved",
                )
            )
            created["templates"] += 1

    if db.scalar(select(DispositionCode.id).where(DispositionCode.organization_id == org_id)) is (
        None
    ):
        for (
            code,
            label,
            triggers_dnc,
            retry_after_min,
            max_retries,
            sort_order,
        ) in _DISPOSITION_PACK:
            db.add(
                DispositionCode(
                    organization_id=org_id,
                    code=code,
                    label=label,
                    is_default=(code == "interested"),
                    triggers_dnc=triggers_dnc,
                    retry_after_min=retry_after_min,
                    max_retries=max_retries,
                    sort_order=sort_order,
                )
            )
            created["disposition_codes"] += 1

    existing_tags = set(db.scalars(select(Tag.name).where(Tag.organization_id == org_id)).all())
    for name, color in _TAG_PACK:
        if name not in existing_tags:
            db.add(Tag(organization_id=org_id, name=name, color=color))
            created["tags"] += 1

    db.flush()
    log.info("konnexa.seeds.applied org=%s %s", org_id, created)
    return created

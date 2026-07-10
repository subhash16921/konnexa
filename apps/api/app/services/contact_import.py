"""
Contact import pipeline.

Architecture:
  Source (CSV, HubSpot, Salesforce, …)
    → FieldResolver.resolve(raw_row) → ContactImportRow
    → ImportPipeline.run(rows)       → ImportResult

Adding a new source = implement FieldResolver, nothing else changes.

Two entry points share this pipeline:
  - campaign upload (dialler): campaign_id set — rows need a diallable voice
    number and imported contacts become campaign recipients
  - contacts import: campaign_id None — phone OR whatsapp is enough, no
    recipients are created

Re-importing a phone/WhatsApp number that already exists MERGES into the
existing contact instead of discarding the row: unknown-column metadata keys
overwrite same-named keys, blank name/source fields are filled, and
lifecycle/consent are never touched on existing contacts.
"""

from __future__ import annotations

import csv
import io
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import phonenumbers
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.crm import Contact, ContactChannel
from app.models.dialler import DNCEntry
from app.models.templates import CampaignRecipient

# ── Normalised intermediate row ───────────────────────────────────────────────


@dataclass
class ContactImportRow:
    phone: str | None = None  # raw phone string before normalisation
    whatsapp: str | None = None  # raw WhatsApp number before normalisation
    name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    notes: str | None = None
    timezone: str | None = None
    lifecycle_stage: str | None = None
    consent_status: str | None = None
    source: str | None = None
    row_index: int | None = None  # 1-based CSV line (incl. header) for error messages
    extra: dict[str, Any] = field(default_factory=dict)  # unknown columns → metadata


# ── FieldResolver protocol — implement this for each source ───────────────────


class FieldResolver(Protocol):
    """Maps a raw dict row to a ContactImportRow.

    Implement this for each import source:
      - AliasFieldResolver  (CSV with alias matching, used in Sprint 3)
      - HubSpotFieldResolver (future)
      - SalesforceFieldResolver (future)
    """

    def resolve(self, raw: dict[str, Any]) -> ContactImportRow | None:
        """Return None to skip the row entirely."""
        ...


# ── CSV alias resolver ────────────────────────────────────────────────────────

_PHONE_ALIASES = {
    "phone",
    "mobile",
    "cell",
    "telephone",
    "phone_number",
    "phonenumber",
    "contact_number",
    "contactnumber",
    "number",
    "mob",
    "tel",
}
_WHATSAPP_ALIASES = {
    "whatsapp",
    "wa",
    "whatsapp_number",
    "whatsappnumber",
    "wa_number",
}
_NAME_ALIASES = {
    "name",
    "full_name",
    "fullname",
    "contact_name",
    "contactname",
    "customer_name",
}
_FIRST_NAME_ALIASES = {"first_name", "firstname", "fname", "given_name"}
_LAST_NAME_ALIASES = {"last_name", "lastname", "lname", "surname", "family_name"}
_EMAIL_ALIASES = {"email", "email_address", "emailaddress", "e-mail", "e_mail"}
_NOTES_ALIASES = {"notes", "note", "comments", "comment", "remarks", "description"}
_TIMEZONE_ALIASES = {"timezone", "time_zone", "tz"}
_LIFECYCLE_ALIASES = {"lifecycle_stage", "lifecycle", "stage"}
_CONSENT_ALIASES = {"consent_status", "consent"}
_SOURCE_ALIASES = {"source", "lead_source"}

_KNOWN_ALIASES = (
    _PHONE_ALIASES
    | _WHATSAPP_ALIASES
    | _NAME_ALIASES
    | _FIRST_NAME_ALIASES
    | _LAST_NAME_ALIASES
    | _EMAIL_ALIASES
    | _NOTES_ALIASES
    | _TIMEZONE_ALIASES
    | _LIFECYCLE_ALIASES
    | _CONSENT_ALIASES
    | _SOURCE_ALIASES
)


def _key(col: str) -> str:
    return col.strip().lower().replace(" ", "_").replace("-", "_")


def _first_nonempty(mapped: dict[str, str], aliases: set[str]) -> str | None:
    """First alias column with an actual value — an empty `phone` cell must not
    shadow a populated `mobile` cell."""
    return next((mapped[k] for k in mapped if k in aliases and mapped[k]), None)


class AliasFieldResolver:
    """Alias-based matching + unknown columns → extra dict (→ contact metadata)."""

    def resolve(self, raw: dict[str, Any]) -> ContactImportRow | None:
        # DictReader puts overflow cells of ragged rows under key None (as a
        # list) — skip anything that isn't a plain str→str pair. setdefault:
        # when two headers normalise to the same key, the first column wins
        # (the client puts explicitly-mapped columns first).
        mapped: dict[str, str] = {}
        for k, v in raw.items():
            if not isinstance(k, str) or not (v is None or isinstance(v, str)):
                continue
            mapped.setdefault(_key(k), (v or "").strip())

        phone_raw = _first_nonempty(mapped, _PHONE_ALIASES)
        whatsapp_raw = _first_nonempty(mapped, _WHATSAPP_ALIASES)
        if not phone_raw and not whatsapp_raw:
            return None  # at least one reachable number is required

        extra = {k: v for k, v in mapped.items() if k and k not in _KNOWN_ALIASES and v}

        return ContactImportRow(
            phone=phone_raw,
            whatsapp=whatsapp_raw,
            name=_first_nonempty(mapped, _NAME_ALIASES),
            first_name=_first_nonempty(mapped, _FIRST_NAME_ALIASES),
            last_name=_first_nonempty(mapped, _LAST_NAME_ALIASES),
            email=_first_nonempty(mapped, _EMAIL_ALIASES),
            notes=_first_nonempty(mapped, _NOTES_ALIASES),
            timezone=_first_nonempty(mapped, _TIMEZONE_ALIASES),
            lifecycle_stage=_first_nonempty(mapped, _LIFECYCLE_ALIASES),
            consent_status=_first_nonempty(mapped, _CONSENT_ALIASES),
            source=_first_nonempty(mapped, _SOURCE_ALIASES),
            extra=extra,
        )


# ── Phone normalisation ───────────────────────────────────────────────────────


def normalise_phone(raw: str, default_region: str = "IN") -> str | None:
    """Return E.164 string or None if unparseable."""
    raw = raw.strip()
    if not raw:
        return None
    try:
        parsed = phonenumbers.parse(raw, default_region)
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        pass
    return None


# ── Import result ─────────────────────────────────────────────────────────────

_MAX_ERRORS = 200


@dataclass
class ImportResult:
    total_rows: int = 0
    imported: int = 0
    updated: int = 0
    unchanged: int = 0  # matched an existing contact, nothing new to merge
    skipped_invalid_phone: int = 0
    skipped_dnc: int = 0
    skipped_duplicate: int = 0
    errors: list[str] = field(default_factory=list)

    def add_error(self, msg: str) -> None:
        if len(self.errors) < _MAX_ERRORS:
            self.errors.append(msg)
        elif len(self.errors) == _MAX_ERRORS:
            self.errors.append("… further issues truncated")


# ── Row helpers ───────────────────────────────────────────────────────────────

_ALLOWED_LIFECYCLE = {"lead", "customer", "inactive"}
_ALLOWED_CONSENT = {"unknown", "opted_in", "opted_out"}
# Platform-written metadata keys a CSV column must never clobber.
_RESERVED_METADATA_KEYS = {"ctwa"}


def _norm_choice(raw: str) -> str:
    return raw.strip().lower().replace(" ", "_").replace("-", "_")


def _clip(value: str | None, limit: int) -> str | None:
    return value[:limit] if value else value


def _rowref(row: ContactImportRow) -> str:
    return f"Row {row.row_index}: " if row.row_index else ""


def _row_metadata(row: ContactImportRow) -> dict[str, Any]:
    """Everything without a platform column lands in contact metadata."""
    metadata: dict[str, Any] = {
        k: v for k, v in row.extra.items() if k not in _RESERVED_METADATA_KEYS
    }
    if row.email:
        metadata["email"] = row.email
    if row.timezone:
        metadata["timezone"] = row.timezone
    if row.notes:
        metadata["notes"] = row.notes
    return metadata


# ── Import pipeline ───────────────────────────────────────────────────────────


class ImportPipeline:
    """
    Source-agnostic pipeline: takes resolved rows, runs DNC check,
    upserts contacts + contact_channels, creates campaign_recipients
    when bound to a campaign.

    Same pipeline used by CSV upload today and CRM sync tomorrow.
    """

    def __init__(
        self,
        db: Session,
        organization_id: uuid.UUID,
        campaign_id: uuid.UUID | None = None,
    ):
        self.db = db
        self.org_id = organization_id
        self.campaign_id = campaign_id
        self._dnc_set: set[str] | None = None

    def _load_dnc(self) -> set[str]:
        if self._dnc_set is None:
            rows = self.db.scalars(
                select(DNCEntry.phone).where(DNCEntry.organization_id == self.org_id)
            ).all()
            self._dnc_set = set(rows)
        return self._dnc_set

    def run(self, rows: list[ContactImportRow]) -> ImportResult:
        result = ImportResult(total_rows=len(rows))
        dnc = self._load_dnc()

        # Track numbers seen in this upload to avoid importing duplicates in same batch
        seen_in_batch: set[str] = set()

        for row in rows:
            e164 = normalise_phone(row.phone) if row.phone else None
            wa164 = normalise_phone(row.whatsapp) if row.whatsapp else None

            if self.campaign_id is not None:
                # Campaign recipients must be diallable: a voice number is required.
                if not e164:
                    result.skipped_invalid_phone += 1
                    result.add_error(f"{_rowref(row)}Invalid phone: {row.phone!r}")
                    continue
            elif not e164 and not wa164:
                result.skipped_invalid_phone += 1
                result.add_error(
                    f"{_rowref(row)}No valid phone or WhatsApp number: "
                    f"{(row.phone or row.whatsapp)!r}"
                )
                continue

            if (e164 and e164 in dnc) or (wa164 and wa164 in dnc):
                result.skipped_dnc += 1
                result.add_error(f"{_rowref(row)}Number is on the DNC list")
                continue

            row_keys = {k for k in (e164, wa164) if k}
            # Only skip when the row brings no number we haven't seen yet.
            if row_keys <= seen_in_batch:
                result.skipped_duplicate += 1
                result.add_error(f"{_rowref(row)}Duplicate of an earlier row")
                continue
            seen_in_batch |= row_keys

            contact, created, changed = self._upsert_contact(row, e164, wa164, result)
            if contact is None:
                # Number is held by an archived (soft-deleted) contact.
                result.skipped_duplicate += 1
                continue
            if self.campaign_id is not None and e164:
                self._upsert_campaign_recipient(contact.id, e164)

            if created:
                result.imported += 1
            elif changed:
                result.updated += 1
            else:
                result.unchanged += 1

        try:
            self.db.commit()
        except IntegrityError:
            # Check-then-insert raced a concurrent import/create; the whole
            # batch rolled back — better a clear retry message than a 500.
            self.db.rollback()
            result.imported = result.updated = result.unchanged = 0
            result.errors.append(
                "Import conflicted with a concurrent change — no rows were saved. Please retry."
            )
        return result

    def _find_existing(self, e164: str | None, wa164: str | None) -> ContactChannel | None:
        """Match against live contacts only; a voice match wins deterministically
        when phone and whatsapp point at different contacts."""
        conds = []
        if e164:
            conds.append(
                and_(
                    ContactChannel.channel_type == "voice",
                    ContactChannel.channel_value == e164,
                )
            )
        if wa164:
            conds.append(
                and_(
                    ContactChannel.channel_type == "whatsapp",
                    ContactChannel.channel_value == wa164,
                )
            )
        matches = self.db.scalars(
            select(ContactChannel)
            .join(Contact, ContactChannel.contact_id == Contact.id)
            .where(
                ContactChannel.organization_id == self.org_id,
                Contact.deleted_at.is_(None),
                or_(*conds),
            )
        ).all()
        if not matches:
            return None
        return min(matches, key=lambda ch: 0 if ch.channel_type == "voice" else 1)

    def _channel_taken(self, channel_type: str, value: str | None) -> bool:
        if not value:
            return False
        return (
            self.db.scalars(
                select(ContactChannel).where(
                    ContactChannel.organization_id == self.org_id,
                    ContactChannel.channel_type == channel_type,
                    ContactChannel.channel_value == value,
                )
            ).first()
            is not None
        )

    def _upsert_contact(
        self,
        row: ContactImportRow,
        e164: str | None,
        wa164: str | None,
        result: ImportResult,
    ) -> tuple[Contact | None, bool, bool]:
        """Create the contact, or merge the row into an existing one.

        Returns (contact, created, changed). contact is None when the number
        is locked by an archived contact's channel row (uq spans the org, so
        re-inserting would violate uq_contact_channel).
        """
        existing_channel = self._find_existing(e164, wa164)
        if existing_channel:
            contact = self.db.get(Contact, existing_channel.contact_id)
            changed = self._merge_into_existing(contact, row, e164, wa164)
            return contact, False, changed

        if (e164 and self._channel_taken("voice", e164)) or (
            wa164 and self._channel_taken("whatsapp", wa164)
        ):
            result.add_error(f"{_rowref(row)}Number belongs to an archived contact")
            return None, False, False

        # Build display name
        display_name = (
            row.name or " ".join(filter(None, [row.first_name, row.last_name])) or e164 or wa164
        )

        lifecycle = _norm_choice(row.lifecycle_stage) if row.lifecycle_stage else None
        if lifecycle is not None and lifecycle not in _ALLOWED_LIFECYCLE:
            result.add_error(
                f"{_rowref(row)}Unknown lifecycle stage {row.lifecycle_stage!r}"
                " — defaulted to 'lead'"
            )
        consent = _norm_choice(row.consent_status) if row.consent_status else None
        if consent is not None and consent not in _ALLOWED_CONSENT:
            result.add_error(
                f"{_rowref(row)}Unknown consent status {row.consent_status!r}"
                " — defaulted to 'unknown'"
            )

        contact = Contact(
            organization_id=self.org_id,
            display_name=_clip(display_name, 180),
            given_name=_clip(row.first_name, 100),
            family_name=_clip(row.last_name, 100),
            lifecycle_stage=lifecycle if lifecycle in _ALLOWED_LIFECYCLE else "lead",
            consent_status=consent if consent in _ALLOWED_CONSENT else "unknown",
            source=_clip(row.source, 80),
            metadata_=_row_metadata(row),
        )
        self.db.add(contact)
        self.db.flush()  # get contact.id

        if e164:
            self.db.add(
                ContactChannel(
                    organization_id=self.org_id,
                    contact_id=contact.id,
                    channel_type="voice",
                    channel_value=e164,
                    is_primary=True,
                )
            )
        if wa164:
            self.db.add(
                ContactChannel(
                    organization_id=self.org_id,
                    contact_id=contact.id,
                    channel_type="whatsapp",
                    channel_value=wa164,
                    is_primary=not e164,
                )
            )
        return contact, True, True

    def _merge_into_existing(
        self, contact: Contact, row: ContactImportRow, e164: str | None, wa164: str | None
    ) -> bool:
        """Merge semantics: metadata keys overwrite, blank fields fill,
        lifecycle/consent are never changed on an existing contact.
        Returns True when anything actually changed."""
        changed = False

        new_metadata = _row_metadata(row)
        if new_metadata:
            merged = {**(contact.metadata_ or {}), **new_metadata}
            if merged != (contact.metadata_ or {}):
                # Reassign wholesale: in-place mutation of a JSONB dict is
                # invisible to SQLAlchemy change tracking.
                contact.metadata_ = merged
                changed = True

        if row.first_name and not contact.given_name:
            contact.given_name = _clip(row.first_name, 100)
            changed = True
        if row.last_name and not contact.family_name:
            contact.family_name = _clip(row.last_name, 100)
            changed = True
        if row.source and not contact.source:
            contact.source = _clip(row.source, 80)
            changed = True

        row_name = row.name or " ".join(filter(None, [row.first_name, row.last_name]))
        if row_name and contact.display_name in {e164, wa164}:
            # Upgrade a bare-number placeholder name to the real one.
            contact.display_name = _clip(row_name, 180)
            changed = True

        changed |= self._ensure_channel(contact, "voice", e164)
        changed |= self._ensure_channel(contact, "whatsapp", wa164)
        return changed

    def _ensure_channel(self, contact: Contact, channel_type: str, value: str | None) -> bool:
        if not value:
            return False
        # Org-wide check: the value may already belong to this contact or,
        # rarely, to another one (uq_contact_channel spans the org).
        if self._channel_taken(channel_type, value):
            return False
        self.db.add(
            ContactChannel(
                organization_id=self.org_id,
                contact_id=contact.id,
                channel_type=channel_type,
                channel_value=value,
                is_primary=False,
            )
        )
        return True

    def _upsert_campaign_recipient(self, contact_id: uuid.UUID, e164: str) -> None:
        existing = self.db.scalars(
            select(CampaignRecipient).where(
                CampaignRecipient.campaign_id == self.campaign_id,
                CampaignRecipient.contact_id == contact_id,
            )
        ).first()
        if existing:
            return

        recipient = CampaignRecipient(
            organization_id=self.org_id,
            campaign_id=self.campaign_id,
            contact_id=contact_id,
            status="pending",
        )
        self.db.add(recipient)


# ── CSV → rows helper ─────────────────────────────────────────────────────────


def parse_csv(content: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Parse CSV bytes → list of raw dicts.
    Returns (rows, errors). errors is non-empty if the file is malformed.
    """
    try:
        text = content.decode("utf-8-sig")  # handle BOM from Excel exports
    except UnicodeDecodeError:
        try:
            text = content.decode("latin-1")
        except Exception:
            return [], ["Could not decode file — please save as UTF-8 CSV"]

    reader = csv.DictReader(io.StringIO(text))
    try:
        rows = list(reader)
    except csv.Error as e:
        return [], [f"CSV parse error: {e}"]

    if not rows:
        return [], ["File is empty or has no data rows"]

    return rows, []

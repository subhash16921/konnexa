"""
Contact import pipeline.

Architecture:
  Source (CSV, HubSpot, Salesforce, …)
    → FieldResolver.resolve(raw_row) → ContactImportRow
    → ImportPipeline.run(rows)       → ImportResult

Adding a new source = implement FieldResolver, nothing else changes.
"""
from __future__ import annotations

import csv
import io
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import phonenumbers
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.crm import Contact, ContactChannel
from app.models.dialler import DNCEntry
from app.models.templates import Campaign, CampaignRecipient


# ── Normalised intermediate row ───────────────────────────────────────────────

@dataclass
class ContactImportRow:
    phone: str                          # raw phone string before normalisation
    name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    notes: str | None = None
    timezone: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)   # unknown columns → metadata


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
    "phone", "mobile", "cell", "telephone",
    "phone_number", "phonenumber", "contact_number",
    "contactnumber", "number", "mob", "tel",
}
_NAME_ALIASES = {
    "name", "full_name", "fullname",
    "contact_name", "contactname", "customer_name",
}
_FIRST_NAME_ALIASES = {"first_name", "firstname", "fname", "given_name"}
_LAST_NAME_ALIASES  = {"last_name", "lastname", "lname", "surname", "family_name"}
_EMAIL_ALIASES      = {"email", "email_address", "emailaddress", "e-mail", "e_mail"}
_NOTES_ALIASES      = {"notes", "note", "comments", "comment", "remarks", "description"}
_TIMEZONE_ALIASES   = {"timezone", "time_zone", "tz"}

_KNOWN_ALIASES = (
    _PHONE_ALIASES | _NAME_ALIASES | _FIRST_NAME_ALIASES |
    _LAST_NAME_ALIASES | _EMAIL_ALIASES | _NOTES_ALIASES | _TIMEZONE_ALIASES
)


def _key(col: str) -> str:
    return col.strip().lower().replace(" ", "_").replace("-", "_")


class AliasFieldResolver:
    """Sprint 3 resolver: alias-based matching + unknown columns → extra dict."""

    def resolve(self, raw: dict[str, Any]) -> ContactImportRow | None:
        mapped: dict[str, str] = {_key(k): (v or "").strip() for k, v in raw.items()}

        phone_raw = next((mapped[k] for k in mapped if k in _PHONE_ALIASES), None)
        if not phone_raw:
            return None  # phone is the only required field

        name = next((mapped[k] for k in mapped if k in _NAME_ALIASES), None)
        first_name = next((mapped[k] for k in mapped if k in _FIRST_NAME_ALIASES), None)
        last_name  = next((mapped[k] for k in mapped if k in _LAST_NAME_ALIASES), None)
        email      = next((mapped[k] for k in mapped if k in _EMAIL_ALIASES), None)
        notes      = next((mapped[k] for k in mapped if k in _NOTES_ALIASES), None)
        timezone   = next((mapped[k] for k in mapped if k in _TIMEZONE_ALIASES), None)

        extra = {k: v for k, v in mapped.items() if k not in _KNOWN_ALIASES and v}

        return ContactImportRow(
            phone=phone_raw,
            name=name or None,
            first_name=first_name or None,
            last_name=last_name or None,
            email=email or None,
            notes=notes or None,
            timezone=timezone or None,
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

@dataclass
class ImportResult:
    total_rows: int = 0
    imported: int = 0
    skipped_invalid_phone: int = 0
    skipped_dnc: int = 0
    skipped_duplicate: int = 0
    errors: list[str] = field(default_factory=list)


# ── Import pipeline ───────────────────────────────────────────────────────────

class ImportPipeline:
    """
    Source-agnostic pipeline: takes resolved rows, runs DNC check,
    upserts contacts + contact_channels, creates campaign_recipients.

    Same pipeline used by CSV upload today and CRM sync tomorrow.
    """

    def __init__(self, db: Session, organization_id: uuid.UUID, campaign_id: uuid.UUID):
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

        # Track phones seen in this upload to avoid importing duplicates in same batch
        seen_in_batch: set[str] = set()

        for row in rows:
            e164 = normalise_phone(row.phone)
            if not e164:
                result.skipped_invalid_phone += 1
                result.errors.append(f"Invalid phone: {row.phone!r}")
                continue

            if e164 in dnc:
                result.skipped_dnc += 1
                continue

            if e164 in seen_in_batch:
                result.skipped_duplicate += 1
                continue
            seen_in_batch.add(e164)

            contact = self._upsert_contact(row, e164)
            self._upsert_campaign_recipient(contact.id, e164)
            result.imported += 1

        self.db.commit()
        return result

    def _upsert_contact(self, row: ContactImportRow, e164: str) -> Contact:
        # Check for existing contact with this phone in the org
        existing_channel = self.db.scalars(
            select(ContactChannel).where(
                ContactChannel.organization_id == self.org_id,
                ContactChannel.channel_type == "voice",
                ContactChannel.channel_value == e164,
            )
        ).first()

        if existing_channel:
            return self.db.get(Contact, existing_channel.contact_id)

        # Build display name
        display_name = (
            row.name
            or " ".join(filter(None, [row.first_name, row.last_name]))
            or e164
        )

        metadata: dict = {}
        if row.extra:
            metadata.update(row.extra)
        if row.notes:
            metadata["notes"] = row.notes

        contact = Contact(
            organization_id=self.org_id,
            display_name=display_name,
            given_name=row.first_name,
            family_name=row.last_name,
            metadata_=metadata,
        )
        self.db.add(contact)
        self.db.flush()  # get contact.id

        channel = ContactChannel(
            organization_id=self.org_id,
            contact_id=contact.id,
            channel_type="voice",
            channel_value=e164,
            is_primary=True,
        )
        self.db.add(channel)
        return contact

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

from __future__ import annotations

import uuid

from pydantic import AliasChoices, BaseModel, Field

from app.schemas.common import Timestamped
from app.schemas.tags import TagRead


class ContactChannelRead(Timestamped):
    channel_type: str
    channel_value: str
    provider_identity: str | None = None
    is_primary: bool


class ContactCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=180)
    given_name: str | None = Field(default=None, max_length=100)
    family_name: str | None = Field(default=None, max_length=100)
    lifecycle_stage: str = "lead"
    source: str | None = Field(default=None, max_length=80)
    consent_status: str = "unknown"
    phone_number: str | None = Field(default=None, max_length=40)
    whatsapp_number: str | None = Field(default=None, max_length=40)
    # Admin-defined custom field values (validated against CustomFieldDef).
    custom_fields: dict | None = None


class ContactUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=180)
    given_name: str | None = Field(default=None, max_length=100)
    family_name: str | None = Field(default=None, max_length=100)
    lifecycle_stage: str | None = None
    source: str | None = Field(default=None, max_length=80)
    consent_status: str | None = None
    custom_fields: dict | None = None


class ContactChannelCreate(BaseModel):
    channel_type: str = Field(pattern="^(voice|sms|whatsapp)$")
    channel_value: str = Field(min_length=1, max_length=180)
    is_primary: bool = False


class ContactChannelUpdate(BaseModel):
    channel_value: str | None = Field(default=None, min_length=1, max_length=180)
    is_primary: bool | None = None


class ContactRead(Timestamped):
    organization_id: uuid.UUID
    display_name: str
    given_name: str | None = None
    family_name: str | None = None
    lifecycle_stage: str
    source: str | None = None
    consent_status: str
    # ORM attr is metadata_ (SQLAlchemy reserves .metadata); JSON key stays
    # "metadata". AliasChoices matters: the contacts list cache stores dumped
    # dicts keyed "metadata" and re-validates them on cache hits — a single
    # ORM-side alias would silently blank the field on every cached response.
    metadata: dict = Field(
        default_factory=dict,
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )
    channels: list[ContactChannelRead] = Field(default_factory=list)
    tags: list[TagRead] = Field(default_factory=list)

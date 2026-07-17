"""Validation + coercion for admin-defined contact custom fields.

Values live in Contact.metadata keyed by the field's `key`; these helpers
validate an incoming values dict against the org's field definitions and
coerce each value to a canonical form (or raise a clear error).
"""

from __future__ import annotations

import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.crm import CustomFieldDef

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")


class CustomFieldError(ValueError):
    """A custom-field value failed validation — surfaced as a 422."""


def normalise_key(raw: str) -> str:
    return raw.strip().lower().replace(" ", "_").replace("-", "_")[:60]


def load_defs(db: Session, organization_id) -> list[CustomFieldDef]:
    return list(
        db.scalars(
            select(CustomFieldDef)
            .where(CustomFieldDef.organization_id == organization_id)
            .order_by(CustomFieldDef.sort_order, CustomFieldDef.label)
        )
    )


def _coerce(defn: CustomFieldDef, value):
    if value is None or value == "":
        return None
    t = defn.field_type
    if t == "text" or t == "select":
        v = str(value)
        if t == "select" and defn.options and v not in defn.options:
            raise CustomFieldError(f"{defn.label}: '{v}' is not an allowed option")
        return v
    if t == "number":
        try:
            f = float(value)
            return int(f) if f.is_integer() else f
        except (TypeError, ValueError) as exc:
            raise CustomFieldError(f"{defn.label}: must be a number") from exc
    if t == "boolean":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"true", "1", "yes"}
    if t == "date":
        try:
            date.fromisoformat(str(value)[:10])
            return str(value)[:10]
        except ValueError as exc:
            raise CustomFieldError(f"{defn.label}: must be a date (YYYY-MM-DD)") from exc
    return str(value)


def validate_values(db: Session, organization_id, incoming: dict | None) -> dict:
    """Validate + coerce the custom-field portion of a contact's metadata
    against the org's defs. Only keys matching a defined field are governed;
    unknown keys pass through untouched (freeform metadata still allowed)."""
    defs = {d.key: d for d in load_defs(db, organization_id)}
    if not defs:
        return dict(incoming or {})
    out = dict(incoming or {})
    for key, defn in defs.items():
        if key in out:
            coerced = _coerce(defn, out[key])
            if coerced is None:
                out.pop(key, None)
                if defn.required:
                    raise CustomFieldError(f"{defn.label} is required")
            else:
                out[key] = coerced
        elif defn.required:
            raise CustomFieldError(f"{defn.label} is required")
    return out

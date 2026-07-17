"""Public-API key generation, hashing, and scope checks.

Key format: ``kxk_<prefix>_<secret>``. Only a SHA-256 hash of the whole key
is stored; the raw value is shown once at creation. The prefix is the
non-secret identifier used in the UI and to narrow lookups.
"""

from __future__ import annotations

import hashlib
import secrets

# The scopes a key can be granted, and what each guards.
SCOPES: dict[str, str] = {
    "contacts:read": "Read contacts",
    "contacts:write": "Create and update contacts",
    "calls:read": "Read call history",
    "conversations:read": "Read conversations and messages",
    "messages:write": "Send outbound messages",
}

_KEY_BYTES = 24  # 192-bit secret


def generate_key() -> tuple[str, str, str]:
    """Return (raw_key, prefix, key_hash). Only prefix + hash are persisted."""
    prefix = secrets.token_hex(4)  # 8 hex chars — non-secret identifier
    secret = secrets.token_urlsafe(_KEY_BYTES)
    raw = f"kxk_{prefix}_{secret}"
    return raw, prefix, hash_key(raw)


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def parse_scopes(scopes: str) -> set[str]:
    return {s for s in scopes.split() if s}


def validate_scopes(requested: list[str]) -> list[str]:
    """Keep only recognised scopes, de-duplicated and ordered."""
    valid = [s for s in dict.fromkeys(requested) if s in SCOPES]
    return valid

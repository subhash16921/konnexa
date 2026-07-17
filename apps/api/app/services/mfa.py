"""TOTP multi-factor auth (RFC 6238) — enrolment, verification, backup codes.

TOTP secrets are base32 seeds stored on the user row; backup codes are stored
only as bcrypt hashes (single-use recovery, shown once at enable time). All
verification lives here so the routes stay thin and the crypto is tested in
one place.
"""

from __future__ import annotations

import secrets

import pyotp

from app.core.security import hash_password, verify_password

_ISSUER = "Konnexa"
_BACKUP_CODE_COUNT = 10
# Accept the adjacent 30s windows (valid_window=1) to tolerate clock skew
# between the server and the authenticator app.
_VALID_WINDOW = 1


def new_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, account_email: str) -> str:
    """otpauth:// URI the authenticator app scans as a QR code."""
    return pyotp.TOTP(secret).provisioning_uri(name=account_email, issuer_name=_ISSUER)


def verify_totp(secret: str, code: str) -> bool:
    if not secret or not code:
        return False
    return pyotp.TOTP(secret).verify(code.strip().replace(" ", ""), valid_window=_VALID_WINDOW)


def generate_backup_codes() -> tuple[list[str], list[str]]:
    """Return (plaintext_codes, hashes). Plaintext is shown once and discarded;
    only the hashes are persisted."""
    codes = [f"{secrets.randbelow(10**8):08d}" for _ in range(_BACKUP_CODE_COUNT)]
    return codes, [hash_password(c) for c in codes]


def consume_backup_code(code: str, hashes: list[str] | None) -> list[str] | None:
    """If `code` matches an unused backup-code hash, return the remaining hashes
    (that code removed — single use). Returns None on no match."""
    if not code or not hashes:
        return None
    normalized = code.strip().replace(" ", "").replace("-", "")
    for i, h in enumerate(hashes):
        if verify_password(normalized, h):
            return hashes[:i] + hashes[i + 1 :]
    return None

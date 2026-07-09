"""Password strength validation.

NIST 800-63B-aligned: enforce a length floor and reject known-weak passwords
(a curated common/breached-password denylist) rather than composition rules
(forced upper/lower/symbol), which modern guidance discourages. Shared by every
password-setting schema so the policy can't drift between register / invite /
reset flows.
"""

from __future__ import annotations

MIN_PASSWORD_LENGTH = 8

# Curated top common/breached passwords (and obvious variants). Case-insensitive
# exact match — the aim is to block the passwords attackers try first, not to
# grade entropy. Kept deliberately small and high-signal.
_COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "passw0rd",
        "12345678",
        "123456789",
        "1234567890",
        "qwerty",
        "qwerty123",
        "qwertyuiop",
        "111111",
        "123123",
        "abc123",
        "iloveyou",
        "admin",
        "admin123",
        "letmein",
        "welcome",
        "welcome1",
        "monkey",
        "dragon",
        "sunshine",
        "princess",
        "football",
        "baseball",
        "trustno1",
        "changeme",
        "secret",
        "konnexa",
        "konnexa123",
    }
)


def validate_password_strength(password: str) -> str:
    """Return the password if acceptable; raise ValueError with a user-facing
    message otherwise. Suitable as a Pydantic field validator."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if password.lower() in _COMMON_PASSWORDS:
        raise ValueError("Password is too common — choose something less guessable.")
    if len(set(password)) < 4:
        raise ValueError("Password is too repetitive — choose something less guessable.")
    return password

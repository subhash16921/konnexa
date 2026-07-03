from __future__ import annotations

from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings

_PLATFORM_TOKEN_TYPE = "platform"
_PLATFORM_TOKEN_TTL_HOURS = 4


def hash_password(plain: str, rounds: int = 10) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds)).decode()


def hash_platform_password(plain: str) -> str:
    """Higher bcrypt cost (12 rounds) for platform staff passwords."""
    return hash_password(plain, rounds=12)


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def create_access_token(user_id: str, org_id: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "org_id": org_id,
        "role": role,
        "token_type": "customer",
        "exp": datetime.now(UTC) + timedelta(hours=settings.jwt_expiry_hours),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])


def create_platform_token(user_id: str, role: str, email: str) -> str:
    """Issue a typed JWT for platform staff. Rejected by all customer-facing route deps."""
    payload = {
        "sub": user_id,
        "role": role,
        "email": email,
        "token_type": _PLATFORM_TOKEN_TYPE,
        "exp": datetime.now(UTC) + timedelta(hours=_PLATFORM_TOKEN_TTL_HOURS),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_platform_token(token: str) -> dict:
    """Decode and validate a platform token. Raises jwt.PyJWTError on any failure."""
    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    if payload.get("token_type") != _PLATFORM_TOKEN_TYPE:
        raise jwt.InvalidTokenError("Not a platform token")
    return payload

"""Password strength policy (ID-30 hardening) — shared across all set-password flows."""

from __future__ import annotations

import pytest

from app.core.passwords import validate_password_strength


@pytest.mark.parametrize("pw", ["a-strong-password", "Tr0ub4dour-xyz", "corr3ct-horse-batt"])
def test_accepts_reasonable_passwords(pw):
    assert validate_password_strength(pw) == pw


@pytest.mark.parametrize("pw", ["short1", "1234567"])
def test_rejects_too_short(pw):
    with pytest.raises(ValueError, match="at least"):
        validate_password_strength(pw)


@pytest.mark.parametrize("pw", ["password", "Password123", "qwerty123", "konnexa123", "welcome1"])
def test_rejects_common_passwords(pw):
    with pytest.raises(ValueError, match="too common"):
        validate_password_strength(pw)


@pytest.mark.parametrize("pw", ["aaaaaaaa", "ababababab", "11111111"])
def test_rejects_low_variety(pw):
    with pytest.raises(ValueError, match="repetitive|too common"):
        validate_password_strength(pw)


def test_register_rejects_weak_password(client):
    r = client.post(
        "/v1/auth/register",
        json={
            "org_name": "Weak Co",
            "org_slug": "weak-co",
            "full_name": "Weak Owner",
            "email": "weak@example.com",
            "password": "password123",
        },
    )
    assert r.status_code == 422
    assert "too common" in r.json()["detail"].lower()

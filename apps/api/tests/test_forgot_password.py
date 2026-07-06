"""Forgot-password flow — reuses password_tokens + /auth/set-password."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models.identity import PasswordToken

REGISTER = {
    "org_name": "Reset Clinic",
    "org_slug": "reset-clinic",
    "full_name": "Resetter",
    "email": "resetter@example.com",
    "password": "original-password-1",
}


def _register(client) -> None:
    r = client.post("/v1/auth/register", json=REGISTER)
    assert r.status_code == 201, r.text


def test_unknown_email_same_response_no_token(client, org, db):
    r = client.post("/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert r.status_code == 200
    assert "If the account exists" in r.json()["detail"]
    assert db.scalar(select(PasswordToken)) is None


def test_full_reset_flow(client, org, db):
    _register(client)
    r = client.post("/v1/auth/forgot-password", json={"email": REGISTER["email"]})
    assert r.status_code == 200

    pt = db.scalar(select(PasswordToken))
    assert pt is not None
    assert pt.purpose == "password_reset"
    expires = pt.expires_at if pt.expires_at.tzinfo else pt.expires_at.replace(tzinfo=UTC)
    assert expires < datetime.now(UTC) + timedelta(hours=2)  # short-lived, not 72h

    # The raw token isn't stored, so exercise the flow by issuing a second
    # request and capturing the email send (background task) via monkeypatching
    # is heavier than needed — instead verify the token works end-to-end by
    # reconstructing what set-password needs: swap in a known hash.
    from app.core.security import generate_url_token

    raw, token_hash = generate_url_token()
    pt.token_hash = token_hash
    db.commit()

    details = client.get(f"/v1/auth/set-password?token={raw}")
    assert details.status_code == 200
    assert details.json()["email"] == REGISTER["email"]

    r = client.post("/v1/auth/set-password", json={"token": raw, "password": "new-password-2"})
    assert r.status_code == 200
    assert r.json()["access_token"]

    # old password dead, new one works
    old = client.post(
        "/v1/auth/login", json={"email": REGISTER["email"], "password": REGISTER["password"]}
    )
    assert old.status_code == 401
    new = client.post(
        "/v1/auth/login", json={"email": REGISTER["email"], "password": "new-password-2"}
    )
    assert new.status_code == 200


def test_second_request_rotates_token(client, org, db):
    _register(client)
    client.post("/v1/auth/forgot-password", json={"email": REGISTER["email"]})
    first = db.scalar(select(PasswordToken))
    first_hash = first.token_hash

    client.post("/v1/auth/forgot-password", json={"email": REGISTER["email"]})
    db.expire_all()
    tokens = db.scalars(select(PasswordToken)).all()
    assert len(tokens) == 1  # old unused token deleted
    assert tokens[0].token_hash != first_hash

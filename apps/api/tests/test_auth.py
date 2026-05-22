from __future__ import annotations

REGISTER_PAYLOAD = {
    "org_name": "Auth Clinic",
    "org_slug": "auth-clinic",
    "full_name": "Admin User",
    "email": "admin@auth-clinic.com",
    "password": "supersecret123",
}


def test_register_creates_org_and_returns_token(client):
    r = client.post("/v1/auth/register", json=REGISTER_PAYLOAD)
    assert r.status_code == 201
    data = r.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


def test_register_duplicate_email(client):
    client.post("/v1/auth/register", json=REGISTER_PAYLOAD)
    r = client.post("/v1/auth/register", json=REGISTER_PAYLOAD)
    assert r.status_code == 409


def test_register_duplicate_slug(client):
    client.post("/v1/auth/register", json=REGISTER_PAYLOAD)
    other = {**REGISTER_PAYLOAD, "email": "other@auth-clinic.com"}
    r = client.post("/v1/auth/register", json=other)
    assert r.status_code == 409


def test_login_returns_token(client):
    client.post("/v1/auth/register", json=REGISTER_PAYLOAD)
    r = client.post(
        "/v1/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": REGISTER_PAYLOAD["password"]},
    )
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_login_wrong_password(client):
    client.post("/v1/auth/register", json=REGISTER_PAYLOAD)
    r = client.post(
        "/v1/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": "wrongpassword"},
    )
    assert r.status_code == 401


def test_login_unknown_email(client):
    r = client.post(
        "/v1/auth/login",
        json={"email": "nobody@nowhere.com", "password": "whatever"},
    )
    assert r.status_code == 401


def test_me_returns_user(client):
    reg = client.post("/v1/auth/register", json=REGISTER_PAYLOAD).json()
    token = reg["access_token"]
    r = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    data = r.json()
    assert data["email"] == REGISTER_PAYLOAD["email"]
    assert data["role"] == "admin"


def test_me_rejects_bad_token(client):
    r = client.get("/v1/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401


def test_contacts_accessible_via_jwt(client):
    """JWT token from login gives access to /v1/contacts without X-Organization-Id."""
    reg = client.post("/v1/auth/register", json=REGISTER_PAYLOAD).json()
    token = reg["access_token"]
    r = client.get("/v1/contacts", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json() == []

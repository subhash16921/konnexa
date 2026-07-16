def test_lifecycle_stages_roundtrip(client, org_admin_headers=None):
    # Custom pipeline vocabulary: PATCH normalises (lowercase slugs, dedupe)
    # and /me returns it for the UI's stage pickers.
    import uuid as _uuid

    reg = client.post(
        "/v1/auth/register",
        json={
            "org_name": "Stages Org",
            "org_slug": f"stages-{_uuid.uuid4().hex[:8]}",
            "full_name": "Owner",
            "email": f"stages-{_uuid.uuid4().hex[:8]}@example.com",
            "password": "stages-pass-12",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    r = client.patch(
        "/v1/organizations/me",
        json={"lifecycle_stages": ["New Lead", "Qualified ", "new lead", "Won"]},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["lifecycle_stages"] == ["new_lead", "qualified", "won"]

    me = client.get("/v1/organizations/me", headers=headers).json()
    assert me["lifecycle_stages"] == ["new_lead", "qualified", "won"]

from __future__ import annotations

import uuid

from .conftest import ORG_HEADERS

STARTS_AT = "2026-06-10T11:00:00+05:30"
ENDS_AT = "2026-06-10T11:30:00+05:30"


def _make_contact(client):
    return client.post(
        "/v1/contacts", json={"display_name": "Priya Shah"}, headers=ORG_HEADERS
    ).json()


def _appt_payload(contact_id: str) -> dict:
    return {
        "contact_id": contact_id,
        "appointment_type": "consultation",
        "starts_at": STARTS_AT,
        "ends_at": ENDS_AT,
        "provider_name": "Dr. Rao",
        "location": "Konnexa Dental Clinic",
    }


def test_list_appointments_empty(client):
    r = client.get("/v1/appointments", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_appointment(client):
    contact = _make_contact(client)
    r = client.post("/v1/appointments", json=_appt_payload(contact["id"]), headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["contact_id"] == contact["id"]
    assert data["appointment_type"] == "consultation"
    assert data["status"] == "scheduled"
    assert data["provider_name"] == "Dr. Rao"


def test_get_appointment_by_id(client):
    contact = _make_contact(client)
    appt = client.post(
        "/v1/appointments", json=_appt_payload(contact["id"]), headers=ORG_HEADERS
    ).json()
    r = client.get(f"/v1/appointments/{appt['id']}", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json()["id"] == appt["id"]


def test_get_appointment_not_found(client):
    r = client.get(f"/v1/appointments/{uuid.uuid4()}", headers=ORG_HEADERS)
    assert r.status_code == 404


def test_update_appointment_status(client):
    contact = _make_contact(client)
    appt = client.post(
        "/v1/appointments", json=_appt_payload(contact["id"]), headers=ORG_HEADERS
    ).json()
    r = client.patch(
        f"/v1/appointments/{appt['id']}/status",
        json={"status": "confirmed"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "confirmed"


def test_appointment_status_no_show(client):
    contact = _make_contact(client)
    appt = client.post(
        "/v1/appointments", json=_appt_payload(contact["id"]), headers=ORG_HEADERS
    ).json()
    r = client.patch(
        f"/v1/appointments/{appt['id']}/status",
        json={"status": "no_show"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "no_show"


def test_update_appointment_status_not_found(client):
    r = client.patch(
        f"/v1/appointments/{uuid.uuid4()}/status",
        json={"status": "confirmed"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 404


def test_list_appointments_ordered_by_start(client):
    contact = _make_contact(client)
    client.post(
        "/v1/appointments",
        json={**_appt_payload(contact["id"]), "starts_at": "2026-07-01T09:00:00+05:30"},
        headers=ORG_HEADERS,
    )
    client.post(
        "/v1/appointments",
        json={**_appt_payload(contact["id"]), "starts_at": "2026-06-01T09:00:00+05:30"},
        headers=ORG_HEADERS,
    )
    r = client.get("/v1/appointments", headers=ORG_HEADERS)
    starts = [a["starts_at"] for a in r.json()]
    assert starts == sorted(starts)

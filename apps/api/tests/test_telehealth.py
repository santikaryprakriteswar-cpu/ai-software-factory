def _setup(client):
    prov = client.post(
        "/telehealth/providers", json={"name": "Dr. Rivera", "specialty": "Cardiology"}
    )
    pat = client.post(
        "/telehealth/patients", json={"name": "Test Patient", "date_of_birth": "1980-05-01"}
    )
    return prov.json()["id"], pat.json()["id"]


def _book(client, prov, pat, start, end):
    return client.post(
        "/telehealth/appointments",
        json={"provider_id": prov, "patient_id": pat, "start_time": start, "end_time": end},
    )


def test_book_appointment(client):
    prov, pat = _setup(client)
    r = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert r.status_code == 201
    assert r.json()["status"] == "scheduled"


def test_overlapping_appointment_rejected(client):
    prov, pat = _setup(client)
    _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    r = _book(client, prov, pat, "2027-01-10T09:15:00", "2027-01-10T09:45:00")
    assert r.status_code == 409


def test_end_before_start_rejected(client):
    prov, pat = _setup(client)
    r = _book(client, prov, pat, "2027-01-10T10:00:00", "2027-01-10T09:00:00")
    assert r.status_code == 422


def test_unknown_provider_404(client):
    _, pat = _setup(client)
    r = _book(client, 999, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert r.status_code == 404


def test_cancelled_slot_can_be_rebooked(client):
    prov, pat = _setup(client)
    first = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00").json()
    client.post(f"/telehealth/appointments/{first['id']}/cancel")
    r = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert r.status_code == 201

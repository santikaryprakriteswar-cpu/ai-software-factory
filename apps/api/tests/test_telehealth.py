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


# ASF-2: back-to-back virtual visits. Touching intervals (end == next start) are not overlaps.


def test_visit_starting_when_previous_ends_is_booked(client):
    """AC-1: A visit starting exactly when the provider's previous visit ends is booked (201)."""
    prov, pat = _setup(client)
    v1 = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert v1.status_code == 201
    r = _book(client, prov, pat, "2027-01-10T09:30:00", "2027-01-10T10:00:00")
    assert r.status_code == 201
    appts = client.get("/telehealth/appointments", params={"provider_id": prov}).json()
    assert any(
        a["id"] == r.json()["id"]
        and a["start_time"].startswith("2027-01-10T09:30:00")
        and a["end_time"].startswith("2027-01-10T10:00:00")
        for a in appts
    )


def test_visit_ending_when_next_starts_is_booked(client):
    """AC-2: A visit ending exactly when the provider's next visit starts is booked (201)."""
    prov, pat = _setup(client)
    v1 = _book(client, prov, pat, "2027-01-10T09:30:00", "2027-01-10T10:00:00")
    assert v1.status_code == 201
    r = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert r.status_code == 201
    appts = client.get("/telehealth/appointments", params={"provider_id": prov}).json()
    assert any(
        a["id"] == r.json()["id"]
        and a["start_time"].startswith("2027-01-10T09:00:00")
        and a["end_time"].startswith("2027-01-10T09:30:00")
        for a in appts
    )


def test_overlapping_bookings_rejected_with_409(client):
    """AC-3: Bookings overlapping an existing visit by any amount are rejected with 409."""
    prov, pat = _setup(client)
    v1 = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00").json()
    overlaps = [
        ("2027-01-10T09:15:00", "2027-01-10T09:45:00"),  # partial overlap at end
        ("2027-01-10T08:45:00", "2027-01-10T09:15:00"),  # partial overlap at start
        ("2027-01-10T08:30:00", "2027-01-10T09:45:00"),  # contains V1
    ]
    for start, end in overlaps:
        r = _book(client, prov, pat, start, end)
        assert r.status_code == 409, (start, end)
        assert r.json()["detail"] == f"provider already booked (appointment {v1['id']})"
    appts = client.get("/telehealth/appointments", params={"provider_id": prov}).json()
    assert len(appts) == 1


def test_cancelled_visit_does_not_block_booking(client):
    """AC-4: A cancelled visit never blocks a new booking for the same slot (201)."""
    prov, pat = _setup(client)
    v1 = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00").json()
    cancelled = client.post(f"/telehealth/appointments/{v1['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    r = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert r.status_code == 201
    assert r.json()["status"] == "scheduled"


def test_back_to_back_bookings_both_accepted(client):
    """AC-5: Visit A 09:00-09:30 then visit B 09:30-10:00 for one provider both return 201;
    the ASF-2 defect response 'provider already booked (appointment 1)' is not returned."""
    prov, pat = _setup(client)
    a = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    b = _book(client, prov, pat, "2027-01-10T09:30:00", "2027-01-10T10:00:00")
    assert a.status_code == 201
    assert b.status_code == 201
    assert "provider already booked" not in b.text


def test_visit_ending_at_existing_start_is_booked(client):
    """AC-6: A visit ending exactly at the start of an existing visit is booked (201)."""
    prov, pat = _setup(client)
    v1 = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert v1.status_code == 201
    r = _book(client, prov, pat, "2027-01-10T08:30:00", "2027-01-10T09:00:00")
    assert r.status_code == 201
    appts = client.get("/telehealth/appointments", params={"provider_id": prov}).json()
    assert any(
        a["id"] == r.json()["id"]
        and a["start_time"].startswith("2027-01-10T08:30:00")
        and a["end_time"].startswith("2027-01-10T09:00:00")
        for a in appts
    )


def test_other_provider_not_blocked(client):
    """AC-7: Another provider's visit does not block a booking for a different provider (201)."""
    prov_p, pat = _setup(client)
    prov_q = client.post(
        "/telehealth/providers", json={"name": "Dr. Chen", "specialty": "Dermatology"}
    ).json()["id"]
    v1 = _book(client, prov_p, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert v1.status_code == 201
    r = _book(client, prov_q, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00")
    assert r.status_code == 201
    assert r.json()["provider_id"] == prov_q


def test_rejected_overlap_leaves_existing_visit_unchanged(client):
    """AC-8: After a 409 for an overlapping booking, visit V1 keeps its times and status,
    and the provider's appointment count is unchanged."""
    prov, pat = _setup(client)
    v1 = _book(client, prov, pat, "2027-01-10T09:00:00", "2027-01-10T09:30:00").json()
    before = client.get("/telehealth/appointments", params={"provider_id": prov}).json()
    r = _book(client, prov, pat, "2027-01-10T09:15:00", "2027-01-10T09:45:00")
    assert r.status_code == 409
    after = client.get("/telehealth/appointments", params={"provider_id": prov}).json()
    assert len(after) == len(before) == 1
    assert after == before
    assert after[0]["id"] == v1["id"]
    assert after[0]["start_time"] == v1["start_time"]
    assert after[0]["end_time"] == v1["end_time"]
    assert after[0]["status"] == "scheduled"

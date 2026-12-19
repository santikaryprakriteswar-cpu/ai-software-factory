TRIAL = {
    "code": "ONC-101",
    "title": "Phase II oncology study",
    "min_age": 18,
    "max_age": 65,
    "target_enrollment": 2,
}


def test_create_and_list_trial(client):
    assert client.post("/trials", json=TRIAL).status_code == 201
    assert [t["code"] for t in client.get("/trials").json()] == ["ONC-101"]


def test_duplicate_code_conflict(client):
    client.post("/trials", json=TRIAL)
    assert client.post("/trials", json=TRIAL).status_code == 409


def test_enroll_and_progress(client):
    tid = client.post("/trials", json=TRIAL).json()["id"]
    r = client.post(
        f"/trials/{tid}/enroll",
        json={"subject_code": "S-001", "date_of_birth": "1990-03-01", "enrolled_on": "2027-01-15"},
    )
    assert r.status_code == 201
    p = client.get(f"/trials/{tid}/progress").json()
    assert p == {"trial_id": tid, "enrolled": 1, "target": 2, "percent": 50.0}


def test_too_young_rejected(client):
    tid = client.post("/trials", json=TRIAL).json()["id"]
    r = client.post(
        f"/trials/{tid}/enroll",
        json={"subject_code": "S-002", "date_of_birth": "2015-01-01", "enrolled_on": "2027-01-15"},
    )
    assert r.status_code == 422


def test_enrollment_cap(client):
    tid = client.post("/trials", json=TRIAL).json()["id"]
    for i in range(2):
        client.post(
            f"/trials/{tid}/enroll",
            json={
                "subject_code": f"S-{i}",
                "date_of_birth": "1990-03-01",
                "enrolled_on": "2027-01-15",
            },
        )
    r = client.post(
        f"/trials/{tid}/enroll",
        json={"subject_code": "S-9", "date_of_birth": "1990-03-01", "enrolled_on": "2027-01-15"},
    )
    assert r.status_code == 409

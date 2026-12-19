def test_adult_treatment_accepts_adult(client):
    r = client.post(
        "/telehealth/eligibility",
        json={"condition": "weight", "date_of_birth": "1990-03-01", "on": "2027-01-15"},
    )
    assert r.json()["eligible"] is True


def test_adult_treatment_rejects_child(client):
    r = client.post(
        "/telehealth/eligibility",
        json={"condition": "weight", "date_of_birth": "2015-01-01", "on": "2027-01-15"},
    )
    body = r.json()
    assert body["eligible"] is False
    assert "below the minimum 18" in body["reason"]


def test_open_treatment_has_no_age_floor(client):
    r = client.post(
        "/telehealth/eligibility",
        json={"condition": "uri", "date_of_birth": "2018-05-05", "on": "2027-01-15"},
    )
    assert r.json()["eligible"] is True

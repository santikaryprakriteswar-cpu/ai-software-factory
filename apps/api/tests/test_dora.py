from datetime import UTC, datetime, timedelta

from app.ops import dora as D


def test_tiers():
    assert D._tier_upper(5, D.LEAD_TIME_TIERS) == "elite"
    assert D._tier_upper(48, D.LEAD_TIME_TIERS) == "high"
    assert D._tier_lower(10, D.DEPLOY_FREQ_TIERS) == "elite"
    assert D._tier_lower(0.5, D.DEPLOY_FREQ_TIERS) == "medium"
    assert D._cfr_tier(0.5) == "low"


def test_record_deploy_incident_and_dora(client):
    now = datetime.now(UTC).replace(tzinfo=None)
    dep = client.post(
        "/ops/deployments",
        json={
            "version": "1.0.0",
            "first_commit_at": (now - timedelta(hours=6)).isoformat(),
            "deployed_at": now.isoformat(),
        },
    ).json()["id"]
    client.post("/ops/deployments", json={"version": "1.0.1", "deployed_at": now.isoformat()})
    inc = client.post("/ops/incidents", json={"title": "500s", "deployment_id": dep}).json()["id"]
    assert client.post(f"/ops/incidents/{inc}/resolve").status_code == 200

    d = client.get("/ops/dora", params={"days": 7}).json()
    assert d["deployments"] == 2
    assert d["change_fail_rate"] == 0.5
    assert d["lead_time_hours"] == 6.0
    assert d["tiers"]["lead_time"] == "elite"
    assert d["overall_tier"] == "low"  # weakest link: 50% change fail rate

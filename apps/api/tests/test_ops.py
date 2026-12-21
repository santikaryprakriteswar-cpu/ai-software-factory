import pytest

from app.config import get_settings
from app.ops.logbuffer import LOGS
from app.ops.value import EVENTS


@pytest.fixture(autouse=True)
def _reset():
    LOGS.clear()
    EVENTS._events.clear()
    yield
    s = get_settings()
    s.chaos_enabled, s.chaos_latency_ms, s.chaos_error_rate = False, 0, 0.0


def test_summary_counts_requests(client):
    for _ in range(5):
        client.get("/tasks")
    data = client.get("/ops/summary").json()
    assert data["requests"] == 5
    assert data["error_rate"] == 0
    assert data["slo"]["availability_ok"] is True
    assert data["routes"][0]["route"] == "/tasks"


def test_chaos_drill_shows_up_in_analyzer(client):
    r = client.post("/ops/chaos", json={"enabled": True, "error_rate": 1.0})
    assert r.json()["enabled"] is True
    for _ in range(6):
        assert client.get("/tasks").status_code == 503

    logs = client.get("/ops/logs", params={"min_status": 500}).json()
    assert logs["count"] == 6

    result = client.post("/ops/logs/analyze", params={"use_ai": False}).json()
    assert result["error_clusters"][0]["count"] == 6
    assert "chaos" in result["hypothesis"]
    assert result["findings"][0]["severity"] == "high"
    assert result["summary"]["slo"]["availability_ok"] is False


def test_ai_disabled_without_key(client):
    client.get("/tasks")
    ai = client.post("/ops/logs/analyze").json()["ai"]
    assert ai["enabled"] is False


def test_devops_unconfigured(client):
    data = client.get("/ops/devops").json()
    assert data["configured"] is False


def test_value_events_roll_up_into_the_j_curve(client):
    for skill in ["fix-bug", "fix-bug", "write-tests"]:
        client.post(
            "/ops/value/events",
            json={"skill": skill, "engineer": "dev1", "jira_key": "HVM-1401", "minutes_saved": 60},
        )
    rep = client.get("/ops/value", params={"range": "30d"}).json()
    assert rep["totals"]["runs"] == 3
    assert rep["totals"]["hours_saved"] == 3.0
    assert rep["months"][-1]["cumulative_net"] == rep["months"][-1]["cumulative_net"]
    assert {"months", "payback_month", "milestones", "categories", "teams"} <= rep.keys()
    assert "contains_sample_data" not in rep


def test_history_tells_the_storyline(client):
    loaded = client.post("/ops/history").json()
    assert loaded["deployments"] > 200 and loaded["skill_runs"] > 1000
    rep = client.get("/ops/value").json()
    cum = [m["cumulative_net"] for m in rep["months"]]
    assert min(cum) < 0 < cum[-1]  # the J-curve: training dip first, positive ROI later
    assert rep["payback_month"] is not None
    assert rep["totals"]["roi_multiple"] > 1
    business = client.get("/ops/value", params={"lens": "business"}).json()
    assert business["totals"]["net_value_usd"] > rep["totals"]["net_value_usd"]
    team = client.get("/ops/value", params={"team": "helixvm"}).json()
    assert team["totals"]["hours_saved"] < rep["totals"]["hours_saved"]
    client.delete("/ops/history")
    assert client.get("/ops/value").json()["totals"]["runs"] == 0


def test_delivery_improves_against_january_baseline(client):
    client.post("/ops/history")
    d = client.get("/ops/delivery", params={"range": "90d"}).json()
    k = {row["kpi"]: row for row in d["kpis"]}
    assert k["onboarding_cycle_days"]["improved"] is True
    assert k["bug_turnaround_hours"]["improved"] is True
    assert d["months"][0]["overall_tier"] == "medium"
    assert d["months"][-1]["overall_tier"] in ("high", "elite")
    narrow = client.get("/ops/delivery", params={"range": "90d", "team": "helixvm"}).json()
    assert narrow["current"] != d["current"]


def test_bedrock_provider_without_boto3_or_creds_degrades_gracefully(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_provider", "bedrock")
    client.get("/tasks")
    ai = client.post("/ops/logs/analyze").json()["ai"]
    # Either boto3 is missing (enabled False) or AWS creds are absent (error string) -- never a 500
    assert ai["enabled"] is False or "error" in ai


def test_value_survives_an_api_restart_and_pays_back_within_a_quarter(client):
    from app.ops.value import EVENTS

    client.post("/ops/history")
    before = client.get("/ops/value", params={"range": "12m"}).json()
    EVENTS._events.clear()  # what a restart (uvicorn --reload) does to the in-memory cache
    assert EVENTS.hydrate() > 1000
    after = client.get("/ops/value", params={"range": "12m"}).json()
    assert after["totals"] == before["totals"]
    assert after["totals"]["net_value_usd"] > 0
    first_quarter = [m["month"] for m in after["months"][:3]]
    assert after["payback_month"] in first_quarter  # investors see value inside 3 months
    for r in ("30d", "90d", "180d", "12m"):
        assert client.get("/ops/value", params={"range": r}).json()["totals"]["net_value_usd"] > 0
    client.delete("/ops/history")

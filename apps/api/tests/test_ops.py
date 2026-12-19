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


def test_value_report_from_events(client):
    for skill in ["fix-bug", "fix-bug", "write-tests"]:
        client.post("/ops/value/events", json={"skill": skill, "engineer": "santi"})
    rep = client.get("/ops/value", params={"hourly_rate": 100, "ai_cost_per_task": 1}).json()
    # fix-bug saves 85 min x2, write-tests saves 70 min -> 240 min = 4.0 h
    assert rep["hours_saved"] == 4.0
    assert rep["gross_value_usd"] == 400
    assert rep["ai_cost_usd"] == 3
    assert rep["net_value_usd"] == 397
    assert rep["contains_sample_data"] is False


def test_sample_value_data_is_flagged_and_clearable(client):
    client.post("/ops/value/sample", params={"engineers": 2})
    assert client.get("/ops/value").json()["contains_sample_data"] is True
    client.delete("/ops/value/sample")
    assert client.get("/ops/value").json()["tasks_completed"] == 0


def test_bedrock_provider_without_boto3_or_creds_degrades_gracefully(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_provider", "bedrock")
    client.get("/tasks")
    ai = client.post("/ops/logs/analyze").json()["ai"]
    # Either boto3 is missing (enabled False) or AWS creds are absent (error string) -- never a 500
    assert ai["enabled"] is False or "error" in ai

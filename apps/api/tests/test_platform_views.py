"""Uptime, Observability (OpenTelemetry) and AI tooling strategy."""

import httpx
import pytest

from app import telemetry
from app.insights import observe, uptime


@pytest.fixture()
def history(client):
    client.post("/ops/history")
    return client


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Probes and stack checks hit a mock transport instead of the network."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path in ("/health", "/ready", "/-/ready", "/api/health"):
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(503)

    mk = lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler))  # noqa: E731
    monkeypatch.setattr(uptime, "_client", mk)
    monkeypatch.setattr(observe, "_client", mk)


def test_uptime_per_service_against_slo(history):
    r = history.get("/uptime").json()
    assert r["slo"] == 0.999 and len(r["services"]) == 5
    for s in r["services"]:
        assert 0.99 < s["availability"] <= 1
        assert s["budget_minutes"] > 0 and s["incidents"] >= 0
    months = r["months"]

    # Storyline: availability improves and detection gets faster as observability lands.
    def avg(ms, k):
        return sum(m[k] for m in ms) / len(ms)

    # the story, quarter against quarter (single months are noisy)
    assert avg(months[-3:], "availability") > avg(months[:3], "availability")
    assert avg(months[-3:], "mttd_minutes") < avg(months[:3], "mttd_minutes")
    assert all(p["up"] for p in r["probes"]) and r["probes"][0]["status_code"] == 200
    assert r["recent"] and r["recent"][0]["service"]


def test_uptime_range_filter(history):
    a = history.get("/uptime", params={"range": "12m"}).json()
    b = history.get("/uptime", params={"range": "90d"}).json()
    assert a["availability"] != b["availability"]


def test_observability_traces_every_request(history):
    telemetry.RING.clear()
    assert history.get("/tasks").status_code == 200
    r = history.get("/observability").json()
    assert r["otel"]["enabled"] is True and r["otel"]["service_name"] == "engineeringpulse-api"
    names = {s["name"]: s for s in r["stack"]}
    assert names["Prometheus"]["up"] and names["Grafana"]["up"] and not names["Jaeger"]["up"]
    t = next(t for t in r["traces"] if t["name"] == "GET /tasks")
    assert t["kind"] == "http" and t["status"] == "ok"
    d = history.get(f"/observability/traces/{t['trace_id']}").json()
    assert d["spans"][0]["name"] == "GET /tasks" and d["spans"][0]["depth"] == 0
    assert history.get("/observability/traces/" + "0" * 32).status_code == 404
    api = r["coverage"][0]
    assert api["service"] == "engineeringpulse-api" and api["verified"] and api["score"] == 1
    assert r["mttd_now"] < r["mttd_before"]


def test_agent_steps_become_otel_spans():
    telemetry.RING.clear()
    root = telemetry.start_run_span(7, "fix-scheduling-bug", "bedrock", "claude-haiku-5-5")
    t0 = 1_800_000_000_000_000_000
    telemetry.child_span(
        root,
        "chat claude-haiku-5-5",
        t0,
        t0 + 5_000_000,
        {"gen_ai.request.model": "claude-haiku-5-5", "gen_ai.usage.input_tokens": 120},
        False,
    )
    telemetry.child_span(root, "execute_tool read_source", t0, t0 + 1_000_000, {}, True)
    telemetry.end_run_span(root, "succeeded")
    spans = {s["name"]: s for s in telemetry.RING.spans}
    run = spans["agent.run"]
    chat = spans["chat claude-haiku-5-5"]
    assert chat["trace_id"] == run["trace_id"] and chat["parent_id"] == run["span_id"]
    assert chat["attributes"]["gen_ai.usage.input_tokens"] == 120
    assert spans["execute_tool read_source"]["status"] == "error"
    tr = next(t for t in observe._traces() if t["name"] == "agent.run")
    assert tr["kind"] == "agent" and tr["llm_spans"] == 1 and tr["tool_spans"] == 1


def test_prometheus_exposes_agent_metrics(client):
    body = client.get("/metrics").text
    for name in (
        "devpulse_agent_tokens_total",
        "devpulse_agent_cost_usd_total",
        "devpulse_agent_tool_calls_total",
        "devpulse_http_requests_total",
    ):
        assert name in body


def test_ai_tooling_strategy(history):
    r = history.get("/insights/tooling").json()
    tools = {t["id"]: t for t in r["tools"]}
    assert set(tools) == {"claude-code", "bedrock", "codex", "ollama", "copilot"}
    assert tools["claude-code"]["status"] == "standard" and tools["codex"]["status"] == "pilot"
    assert tools["copilot"]["share_now"] == 0 and tools["copilot"]["share_jan"] > 0.5
    # Claude Code is priced like the Business Value screen: the two screens agree.
    v = history.get("/ops/value", params={"range": "12m"}).json()
    spend = sum(m["ai_spend"] for m in v["months"])
    assert tools["claude-code"]["cost_range"] == pytest.approx(spend, rel=0.01)
    assert tools["claude-code"]["hours_saved"] == pytest.approx(v["totals"]["hours_saved"], abs=1)
    assert r["totals"]["value_per_dollar"] > 1 and r["principles"]
    assert r["months"][-1]["total_cost"] > r["months"][0]["total_cost"]

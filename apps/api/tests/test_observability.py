from app.config import get_settings


def test_metrics_exposed(client):
    client.get("/tasks")
    body = client.get("/metrics").text
    assert "devpulse_http_requests_total" in body
    assert 'route="/tasks"' in body


def test_chaos_injects_503(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "chaos_enabled", True)
    monkeypatch.setattr(s, "chaos_error_rate", 1.0)
    assert client.get("/tasks").status_code == 503
    # health probes are never faulted, so orchestrators don't kill pods during a drill
    assert client.get("/health").status_code == 200

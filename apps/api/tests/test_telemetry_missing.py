"""The API must start even when the OpenTelemetry packages are not installed.

FastAPI itself depends on opentelemetry-api, so only imports made by app.telemetry are
blocked here, which is what a Python without the project's requirements looks like to it."""

import builtins
import importlib

import pytest
from fastapi.testclient import TestClient


def test_api_boots_without_opentelemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args: object, **kwargs: object) -> object:
        caller = args[0].get("__name__") if args and isinstance(args[0], dict) else None
        if caller == "app.telemetry" and name.split(".")[0] == "opentelemetry":
            raise ModuleNotFoundError(f"No module named '{name}'", name=name)
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    import app.telemetry as telemetry

    monkeypatch.setattr(builtins, "__import__", fake_import)
    try:
        t = importlib.reload(telemetry)
        assert t.OTEL_AVAILABLE is False
        assert t.start_run_span(1, "m", "anthropic", "haiku") is None
        t.child_span(None, "x", 0, 1, {}, False)
        t.end_run_span(None, "succeeded")
        st = t.status()
        assert st["enabled"] is False and "pip install" in st["reason"]

        from app.main import create_app

        app = create_app()
        t.instrument(app, None)
        with TestClient(app) as c:
            assert c.get("/health").status_code == 200
    finally:
        monkeypatch.setattr(builtins, "__import__", real_import)
        importlib.reload(telemetry)

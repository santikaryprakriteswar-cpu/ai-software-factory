"""OpenTelemetry tracing for the API and the agent factory.

* Every HTTP request is a server span (FastAPI instrumentation), with child spans for each
  database query (SQLAlchemy events) and each outbound HTTP call (httpx: GitHub, Ollama,
  model APIs).
* Every agent run is a trace: one root span per run, one child span per model call and per MCP
  tool call, with GenAI semantic-convention attributes (model, tokens, agent, tool).
* Spans go to an OTLP collector when OTEL_EXPORTER_OTLP_ENDPOINT is set (Jaeger, Grafana Tempo,
  Datadog, Honeycomb, ... all accept OTLP), to Azure Monitor / Application Insights when
  APPLICATIONINSIGHTS_CONNECTION_STRING is set, and always to an in-memory ring the
  Observability screen reads.

Prometheus metrics stay on /metrics (app.observability); traces and metrics share the
service name so Grafana can link them.

If the OpenTelemetry packages are not installed (for example the API was started with a
Python that is not the project's .venv), the API still starts: tracing is switched off, a
warning is logged once, and the Observability screen says why.
"""

from __future__ import annotations

import logging
import os
import threading
from collections import deque
from typing import Any

from app.config import get_settings

log = logging.getLogger("devpulse.telemetry")

try:
    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.trace import Span, Status, StatusCode

    OTEL_AVAILABLE = True
    MISSING_REASON = ""
except ImportError as _e:  # pragma: no cover - exercised by test_telemetry_missing
    OTEL_AVAILABLE = False
    MISSING_REASON = (
        f"OpenTelemetry is not installed ({_e.name}). Activate apps/api/.venv and run "
        "pip install -r requirements.txt"
    )
    SpanProcessor = object  # type: ignore[assignment,misc]
    log.warning("Tracing is off: %s", MISSING_REASON)

EXCLUDED = "metrics,health,ready,observability,ops/summary,ops/history,insights/meta"
_state: dict[str, Any] = {
    "provider": None,
    "azure": False,
    "exporter": "",
    "engine_done": False,
    "httpx_done": False,
}
_lock = threading.Lock()


class RingProcessor(SpanProcessor):
    """Keeps the most recent finished spans in memory for the in-app trace view."""

    def __init__(self, size: int = 5000) -> None:
        self.spans: deque[dict[str, Any]] = deque(maxlen=size)

    def on_end(self, span: ReadableSpan) -> None:
        ctx = span.get_span_context()
        if ctx is None or span.start_time is None or span.end_time is None:
            return
        parent = span.parent
        if parent is None and span.kind == trace.SpanKind.CLIENT:
            return  # stray outbound calls (health checks of the stack itself) are not traces
        self.spans.append(
            {
                "trace_id": format(ctx.trace_id, "032x"),
                "span_id": format(ctx.span_id, "016x"),
                "parent_id": format(parent.span_id, "016x") if parent else None,
                "name": span.name,
                "kind": span.kind.name.lower(),
                "start_ns": span.start_time,
                "end_ns": span.end_time,
                "duration_ms": round((span.end_time - span.start_time) / 1e6, 2),
                "status": span.status.status_code.name.lower(),
                "attributes": {k: v for k, v in (span.attributes or {}).items()},
            }
        )

    def clear(self) -> None:
        self.spans.clear()


RING = RingProcessor()


def provider() -> TracerProvider | None:
    if not OTEL_AVAILABLE:
        return None
    with _lock:
        if _state["provider"] is None:
            p = TracerProvider(
                resource=Resource.create(
                    {
                        "service.name": get_settings().otel_service_name,
                        "service.namespace": "cirventis",
                        "deployment.environment": os.environ.get("ENVIRONMENT", "local"),
                    }
                )
            )
            p.add_span_processor(RING)
            endpoint = get_settings().otel_exporter_otlp_endpoint.strip()
            if endpoint:
                try:
                    from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                        OTLPSpanExporter,
                    )

                    url = endpoint.rstrip("/") + "/v1/traces"
                    p.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=url)))
                    _state["exporter"] = endpoint
                except Exception as e:  # noqa: BLE001 - telemetry must never stop the API
                    log.warning("OTLP exporter not started: %s", e)
            conn = get_settings().applicationinsights_connection_string.strip()
            if conn:
                try:
                    from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter

                    exp = AzureMonitorTraceExporter(connection_string=conn)
                    p.add_span_processor(BatchSpanProcessor(exp))
                    _state["azure"] = True
                except Exception as e:  # noqa: BLE001
                    log.warning("Azure Monitor exporter not started: %s", e)
            trace.set_tracer_provider(p)
            _state["provider"] = p
        return _state["provider"]


def tracer() -> trace.Tracer | None:
    p = provider()
    return p.get_tracer("engineeringpulse") if p is not None else None


def instrument(app: Any, engine: Any = None) -> None:
    """Instrument a FastAPI app, the SQLAlchemy engine and httpx. Safe to call repeatedly."""
    if _disabled() or not OTEL_AVAILABLE:
        return
    p = provider()
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(
            app, tracer_provider=p, excluded_urls=EXCLUDED, exclude_spans=["receive", "send"]
        )
    except Exception as e:  # noqa: BLE001 - telemetry must never stop the API
        log.warning("OpenTelemetry FastAPI instrumentation skipped: %s", e)
    with _lock:
        if engine is not None and not _state["engine_done"]:
            _instrument_engine(engine)
            _state["engine_done"] = True
        if not _state["httpx_done"]:
            try:
                from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

                HTTPXClientInstrumentor().instrument(tracer_provider=p)
            except Exception as e:  # noqa: BLE001
                log.warning("OpenTelemetry httpx instrumentation skipped: %s", e)
            _state["httpx_done"] = True


def _instrument_engine(engine: Any) -> None:
    """One client span per SQL statement, child of the request that ran it. (The upstream
    SQLAlchemy instrumentation does not support SQLAlchemy 2.1 yet, so this uses its events.)"""
    from sqlalchemy import event

    def before(
        conn: Any, cursor: Any, statement: str, params: Any, context: Any, many: bool
    ) -> None:
        t = tracer()
        if t is None or not trace.get_current_span().is_recording():
            return  # only queries made inside a traced request or agent run
        op = statement.lstrip().split(" ", 1)[0].upper() if statement else "SQL"
        span = t.start_span(
            f"{op} {engine.dialect.name}",
            kind=trace.SpanKind.CLIENT,
            attributes={
                "db.system": engine.dialect.name,
                "db.operation.name": op,
                "db.statement": statement[:500],
            },
        )
        conn.info.setdefault("_otel_spans", []).append(span)

    def after(
        conn: Any, cursor: Any, statement: str, params: Any, context: Any, many: bool
    ) -> None:
        spans = conn.info.get("_otel_spans")
        if spans:
            spans.pop().end()

    def error(ctx: Any) -> None:
        spans = ctx.connection.info.get("_otel_spans") if ctx.connection is not None else None
        if spans:
            s = spans.pop()
            s.set_status(Status(StatusCode.ERROR, type(ctx.original_exception).__name__))
            s.end()

    event.listen(engine, "before_cursor_execute", before)
    event.listen(engine, "after_cursor_execute", after)
    event.listen(engine, "handle_error", error)


def _disabled() -> bool:
    return get_settings().otel_sdk_disabled or os.environ.get("OTEL_SDK_DISABLED", "") == "true"


def status() -> dict[str, Any]:
    return {
        "enabled": OTEL_AVAILABLE and not _disabled(),
        "installed": OTEL_AVAILABLE,
        "reason": MISSING_REASON or None,
        "service_name": get_settings().otel_service_name,
        "exporter": _state["exporter"] or None,
        "azure_monitor": _state["azure"],
        "buffered_spans": len(RING.spans),
    }


# ------------------------------------------------------------------ agent runs


def start_run_span(run_id: int, mission: str, provider_id: str, model_plan: str) -> Span | None:
    t = tracer()
    if t is None:
        return None
    return t.start_span(
        "agent.run",
        attributes={
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.system": provider_id,
            "engineeringpulse.run_id": run_id,
            "engineeringpulse.mission": mission,
            "engineeringpulse.model_plan": model_plan,
        },
    )


def child_span(
    root: Span | None, name: str, start_ns: int, end_ns: int, attrs: dict[str, Any], error: bool
) -> None:
    """A finished child span with explicit times (agent steps are recorded after they end)."""
    t = tracer()
    if root is None or t is None:
        return
    ctx = trace.set_span_in_context(root)
    s = t.start_span(
        name,
        context=ctx,
        start_time=start_ns,
        attributes={k: v for k, v in attrs.items() if v not in (None, "")},
    )
    if error:
        s.set_status(Status(StatusCode.ERROR))
    s.end(end_time=end_ns)


def end_run_span(root: Span | None, status_: str) -> None:
    if root is None:
        return
    root.set_attribute("engineeringpulse.status", status_)
    if status_ != "succeeded":
        root.set_status(Status(StatusCode.ERROR, status_))
    root.end()

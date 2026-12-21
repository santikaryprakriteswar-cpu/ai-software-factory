"""SRE instrumentation: Prometheus RED metrics + controlled fault injection for incident drills.

Fault injection is OFF unless CHAOS_ENABLED=true. Never enable it in production.
"""

import asyncio
import random

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.config import get_settings

REQUESTS = Counter("devpulse_http_requests_total", "HTTP requests", ["method", "route", "status"])
LATENCY = Histogram(
    "devpulse_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
# Agent factory: model tokens, cost and MCP tool calls (Grafana "AI agents" dashboard).
AGENT_TOKENS = Counter(
    "devpulse_agent_tokens_total", "Model tokens used by agents", ["provider", "model", "direction"]
)
AGENT_COST = Counter("devpulse_agent_cost_usd_total", "Model cost in USD", ["provider", "model"])
AGENT_TOOL_CALLS = Counter(
    "devpulse_agent_tool_calls_total", "MCP tool calls by agents", ["agent", "tool", "status"]
)
AGENT_RUNS = Counter("devpulse_agent_runs_total", "Finished agent runs", ["status"])


def route_template(request: Request) -> str:
    """Use the route pattern (e.g. /tasks/{task_id}) so label cardinality stays bounded."""
    route = request.scope.get("route")
    if route is not None:
        return getattr(route, "path", "unmatched")
    # Not routed (404, or short-circuited by fault injection): use the first path segment only.
    first = request.url.path.strip("/").split("/")[0]
    return f"/{first}" if first else "/"


async def maybe_inject_fault(request: Request) -> Response | None:
    s = get_settings()
    if not s.chaos_enabled or request.url.path.startswith(
        ("/health", "/ready", "/metrics", "/ops/")
    ):
        return None
    if s.chaos_latency_ms > 0:
        await asyncio.sleep(s.chaos_latency_ms / 1000)
    if s.chaos_error_rate > 0 and random.random() < s.chaos_error_rate:
        return JSONResponse({"detail": "injected fault (chaos drill)"}, status_code=503)
    return None


def metrics_response() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

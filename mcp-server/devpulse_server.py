"""DevPulse MCP server: gives Claude Code first-class tools over live engineering data.

Registered in .mcp.json as "devpulse". Requires the API running (make api or make up).
Tools are thin wrappers over the DevPulse REST API so the same data backs the UI and Claude.

Try in Claude Code:  "Use devpulse to check service health and analyze the last 15 min of logs"
"""

import os
from typing import Any

import httpx
try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer
except ImportError:  # SDK 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]

API = os.environ.get("DEVPULSE_API", "http://127.0.0.1:8000")
mcp = MCPServer("devpulse")


def _get(path: str, **params: Any) -> Any:
    r = httpx.get(f"{API}{path}", params={k: v for k, v in params.items() if v is not None},
                  timeout=30)
    r.raise_for_status()
    return r.json()


def _post(path: str, json: dict | None = None, **params: Any) -> Any:
    r = httpx.post(f"{API}{path}", json=json,
                   params={k: v for k, v in params.items() if v is not None}, timeout=90)
    r.raise_for_status()
    return r.json()


@mcp.tool()
def service_health(window_seconds: int = 300) -> dict:
    """Live SLO status: availability vs 99.5% target, p50/p95 latency, error budget burn rate,
    per-route breakdown and whether a chaos drill is active."""
    return _get("/ops/summary", window_s=window_seconds)


@mcp.tool()
def search_logs(
    window_seconds: int = 900,
    level: str | None = None,
    route: str | None = None,
    min_status: int | None = None,
    query: str | None = None,
    limit: int = 100,
) -> dict:
    """Search structured request logs. level: info|warn|error. query matches route, request id,
    error detail. Use min_status=500 to see server errors."""
    return _get("/ops/logs", window_s=window_seconds, level=level, route=route,
                min_status=min_status, q=query, limit=limit)


@mcp.tool()
def analyze_logs(window_seconds: int = 900) -> dict:
    """Deterministic log analysis: error clusters, slow routes, 4xx anomalies and a root-cause
    hypothesis. (Claude does the narrative itself, so the server-side AI summary is skipped.)"""
    return _post("/ops/logs/analyze", window_s=window_seconds, use_ai=False)


@mcp.tool()
def dora_metrics(days: int = 30) -> dict:
    """DORA five keys over the last N days with 2024 Elite/High/Medium/Low tier per metric."""
    return _get("/ops/dora", days=days)


@mcp.tool()
def business_outcomes(days: int = 90, engineers: int = 8, hourly_rate: float = 110) -> dict:
    """Before-vs-after-AI KPIs: onboarding time, feature lead time, bug turnaround, throughput,
    cost per delivered item, plus DORA tiers for each period."""
    return _get("/ops/outcomes", days=days, engineers=engineers, hourly_rate=hourly_rate)


@mcp.tool()
def open_incident(title: str, severity: str = "sev2", deployment_id: int | None = None) -> dict:
    """Open an incident (feeds recovery-time and change-fail-rate metrics). severity sev1..sev4."""
    return _post("/ops/incidents", json={"title": title, "severity": severity,
                                         "deployment_id": deployment_id})


@mcp.tool()
def resolve_incident(incident_id: int) -> dict:
    """Mark an incident resolved; returns recovery time in hours."""
    return _post(f"/ops/incidents/{incident_id}/resolve")


@mcp.tool()
def pipeline_status() -> dict:
    """Recent GitHub Actions runs and pipeline success rate / duration."""
    return _get("/ops/devops")


if __name__ == "__main__":
    mcp.run()

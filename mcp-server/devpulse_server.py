"""EngineeringPulse MCP server: gives Claude Code first-class tools over live engineering data.

Registered in .mcp.json as "devpulse". Requires the API running (make api or make up).
Tools are thin wrappers over the EngineeringPulse REST API so the same data backs the UI and Claude.

Used by Claude Code (.mcp.json) and by the LangGraph software factory (app/agents), so humans
and agents share the same tools.

Try in Claude Code:  "Use devpulse to check service health and analyze the last 15 min of logs"
"""

import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer
except ImportError:  # SDK 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]

API = os.environ.get("DEVPULSE_API", "http://127.0.0.1:8000")
REPO = Path(__file__).resolve().parents[1]
CODE_DIRS = ("apps/api/app", "apps/api/tests", "apps/web/src", "mcp-server", "scripts", ".github")
BLOCKED = (".env", ".git/", "node_modules", ".venv")
mcp = MCPServer("devpulse")


def _get(path: str, **params: Any) -> Any:
    r = httpx.get(
        f"{API}{path}", params={k: v for k, v in params.items() if v is not None}, timeout=30
    )
    r.raise_for_status()
    return r.json()


def _post(path: str, json: dict | None = None, **params: Any) -> Any:
    r = httpx.post(
        f"{API}{path}",
        json=json,
        params={k: v for k, v in params.items() if v is not None},
        timeout=90,
    )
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
    return _get(
        "/ops/logs",
        window_s=window_seconds,
        level=level,
        route=route,
        min_status=min_status,
        q=query,
        limit=limit,
    )


@mcp.tool()
def analyze_logs(window_seconds: int = 900) -> dict:
    """Deterministic log analysis: error clusters, slow routes, 4xx anomalies and a root-cause
    hypothesis. (Claude does the narrative itself, so the server-side AI summary is skipped.)"""
    return _post("/ops/logs/analyze", window_s=window_seconds, use_ai=False)


@mcp.tool()
def dora_metrics(days: int = 30, team: str | None = None) -> dict:
    """DORA five keys over the last N days with 2024 Elite/High/Medium/Low tier per metric."""
    return _get("/ops/dora", days=days, team=team)


@mcp.tool()
def delivery_metrics(range: str = "90d", team: str | None = None) -> dict:  # noqa: A002
    """Delivery performance vs the January baseline: DORA keys and tiers, partner onboarding,
    feature lead time, bug turnaround, throughput, cost per item. range: 30d|90d|180d|12m.
    team: marketplace|doctor|helixvm|integrations|platform."""
    d = _get("/ops/delivery", range=range, team=team)
    d.pop("months", None)
    return d


@mcp.tool()
def ai_value(range: str = "12m", team: str | None = None) -> dict:  # noqa: A002
    """AI engineering value: adoption, hours saved, AI spend, net value, payback month, ROI."""
    d = _get("/ops/value", range=range, team=team)
    return {k: d[k] for k in ("totals", "payback_month", "trough", "categories", "teams")}


@mcp.tool()
def list_backlog(status: str | None = None) -> list[dict]:
    """Engineering backlog items (Jira-synced). status: todo|in_progress|in_review|done."""
    items = _get("/tasks", status=status)
    return [
        {
            k: t.get(k)
            for k in ("id", "jira_key", "title", "status", "priority", "kind", "description")
        }
        for t in items
    ][:50]


def _safe(path: str) -> Path:
    p = (REPO / path).resolve()
    rel = p.relative_to(REPO).as_posix()
    if any(b in rel for b in BLOCKED):
        raise ValueError("that path is not readable")
    return p


@mcp.tool()
def read_source(path: str, start_line: int = 1, max_lines: int = 200) -> str:
    """Read a source file from the repository (read-only), e.g.
    apps/api/app/services/scheduling.py. Returns numbered lines."""
    lines = _safe(path).read_text(encoding="utf-8").splitlines()
    chunk = lines[start_line - 1 : start_line - 1 + max_lines]
    return "\n".join(f"{i + start_line:4d}  {line}" for i, line in enumerate(chunk))


@mcp.tool()
def search_code(pattern: str, max_results: int = 40) -> list[str]:
    """Regex search across application code, tests, scripts and workflows.
    Returns 'path:line: text' matches."""
    rx = re.compile(pattern, re.IGNORECASE)
    out: list[str] = []
    for d in CODE_DIRS:
        for f in sorted((REPO / d).rglob("*")):
            if f.suffix not in {".py", ".ts", ".tsx", ".yml", ".yaml", ".md"} or not f.is_file():
                continue
            rel = f.relative_to(REPO).as_posix()
            if any(b in rel for b in BLOCKED):
                continue
            for n, line in enumerate(
                f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
            ):
                if rx.search(line):
                    out.append(f"{rel}:{n}: {line.strip()[:160]}")
                    if len(out) >= max_results:
                        return out
    return out


@mcp.tool()
def run_tests(target: str = "tests", keyword: str | None = None) -> dict:
    """Run the API test suite with pytest (read-only: never edits files). target: a path under
    apps/api such as tests or tests/test_telehealth.py. keyword: pytest -k expression.
    Agents working in parallel share one run: the same target and keyword within 2 minutes
    returns the same result instead of starting pytest again."""
    api_dir = REPO / "apps" / "api"
    if ".." in target or target.startswith(("/", "\\")):
        raise ValueError("target must be a path inside apps/api")
    key = (target, keyword or "")
    with _TESTS_LOCK:  # one pytest at a time; a second caller waits and reuses the result
        hit = _TESTS_CACHE.get(key)
        if hit and time.monotonic() - hit[0] < 120:
            return {**hit[1], "cached": True}
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            target,
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
        ]
        if keyword:
            cmd += ["-k", keyword]
        # stdin=DEVNULL: pytest must not inherit this server's stdio (the MCP JSON-RPC pipe).
        r = subprocess.run(
            cmd, cwd=api_dir, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL
        )
        tail = (r.stdout + r.stderr).strip().splitlines()[-40:]
        summary = next(
            (ln for ln in reversed(tail) if " passed" in ln or " failed" in ln or " error" in ln),
            "",
        )
        result = {"exit_code": r.returncode, "summary": summary, "output_tail": "\n".join(tail)}
        _TESTS_CACHE[key] = (time.monotonic(), result)
        return result


_TESTS_LOCK = threading.Lock()
_TESTS_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}


@mcp.tool()
def treatment_eligibility(condition: str, date_of_birth: str, on: str | None = None) -> dict:
    """Call the HelixVM eligibility API (age rules per treatment). Dates are YYYY-MM-DD."""
    r = httpx.post(
        f"{API}/telehealth/eligibility",
        json={"condition": condition, "date_of_birth": date_of_birth, "on": on},
        timeout=30,
    )
    return r.json()


@mcp.tool()
def open_incident(title: str, severity: str = "sev2", deployment_id: int | None = None) -> dict:
    """Open an incident (feeds recovery-time and change-fail-rate metrics). severity sev1..sev4."""
    return _post(
        "/ops/incidents",
        json={"title": title, "severity": severity, "deployment_id": deployment_id},
    )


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

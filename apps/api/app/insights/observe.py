"""Observability: the OpenTelemetry + Prometheus + Grafana stack, the API's golden signals,
recent traces (HTTP requests and agent runs), telemetry coverage per service and detection time.

Traces are real: they come from the in-memory span ring that app.telemetry fills. The stack
status is checked live. Coverage for services other than this API comes from config ([est]).
"""

import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from statistics import median
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import telemetry
from app.config import REPO_ROOT
from app.db import get_db
from app.insights import catalog
from app.models import Deployment, Incident
from app.ops.analysis import summarize
from app.ops.logbuffer import LOGS

router = APIRouter(prefix="/observability", tags=["observability"])

SIGNALS = ("logs", "metrics", "traces", "slo", "alerts", "runbook")


def _client() -> httpx.AsyncClient:  # test hook
    return httpx.AsyncClient(timeout=1.5)


async def stack_status(cfg: dict) -> list[dict[str, Any]]:
    o = cfg["observability"]
    otel = telemetry.status()
    sinks = [f"OTLP to {otel['exporter']}"] if otel["exporter"] else []
    if otel["azure_monitor"]:
        sinks.append("Azure Monitor (Application Insights)")
    targets = "exporting to " + " and ".join(sinks) if sinks else "in-app view only"
    items = [
        ("Prometheus", "Metrics store, SLO alert rules", o["prometheus_url"], "/-/ready"),
        ("Grafana", "Dashboards over Prometheus and traces", o["grafana_url"], "/api/health"),
        ("Jaeger", "Trace viewer (OTLP receiver)", o["jaeger_url"], "/"),
    ]
    async with _client() as c:

        async def check(base: str, path: str) -> bool:
            try:
                r = await c.get(base.rstrip("/") + path)
                return r.status_code < 400
            except httpx.HTTPError:
                return False

        ups = await asyncio.gather(*(check(u, p) for _, _, u, p in items))
    out = [
        {
            "name": "OpenTelemetry SDK",
            "role": "Traces from every API request, database query, outbound call and agent step",
            "url": None,
            "up": otel["enabled"],
            "detail": otel["reason"] or f"service {otel['service_name']}: {targets}",
        },
        {
            "name": "Prometheus /metrics",
            "role": "RED metrics for the API plus agent tokens, cost and tool calls",
            "url": "/metrics",
            "up": True,
            "detail": "devpulse_http_* and devpulse_agent_* series",
        },
    ]
    for (name, role, url, _), up in zip(items, ups, strict=True):
        out.append(
            {
                "name": name,
                "role": role,
                "url": url,
                "up": up,
                "detail": "reachable"
                if up
                else "not running: docker compose --profile observability up",
            }
        )
    return out


def _traces(limit: int = 25) -> list[dict[str, Any]]:
    by: dict[str, list[dict]] = defaultdict(list)
    for s in list(telemetry.RING.spans):
        by[s["trace_id"]].append(s)
    out = []
    for tid, spans in by.items():
        root = next((s for s in spans if s["parent_id"] is None), None)
        if root is None:
            continue
        attrs = root["attributes"]
        out.append(
            {
                "trace_id": tid,
                "name": root["name"],
                "kind": "agent" if root["name"] == "agent.run" else "http",
                "start": datetime.fromtimestamp(root["start_ns"] / 1e9, UTC).isoformat(),
                "duration_ms": root["duration_ms"],
                "spans": len(spans),
                "db_spans": sum(
                    1
                    for s in spans
                    if "db.system" in s["attributes"] or "db.system.name" in s["attributes"]
                ),
                "llm_spans": sum(1 for s in spans if s["name"].startswith("chat ")),
                "tool_spans": sum(1 for s in spans if s["name"].startswith("execute_tool ")),
                "status": "error" if any(s["status"] == "error" for s in spans) else "ok",
                "http_status": attrs.get("http.response.status_code")
                or attrs.get("http.status_code"),
            }
        )
    out.sort(key=lambda t: t["start"], reverse=True)
    return out[:limit]


def coverage(cfg: dict) -> list[dict[str, Any]]:
    """Configured coverage per service, plus this API checked live."""
    rows = [{**s, "verified": False} for s in cfg["observability"]["services"]]
    exists = lambda rel: (REPO_ROOT / rel).exists()  # noqa: E731
    alerts = (
        (REPO_ROOT / "infra/prometheus/alerts.yml").read_text(encoding="utf-8")
        if exists("infra/prometheus/alerts.yml")
        else ""
    )
    rows.insert(
        0,
        {
            "service": "engineeringpulse-api",
            "logs": True,  # structured JSON request logs with request ids (app.main)
            "metrics": True,  # /metrics
            "traces": telemetry.status()["enabled"],
            "slo": exists("docs/sre/SLOS.md"),
            "alerts": "alert:" in alerts,
            "runbook": exists("docs/sre/runbooks/high-error-rate.md"),
            "verified": True,
        },
    )
    for r in rows:
        r["score"] = round(sum(bool(r[k]) for k in SIGNALS) / len(SIGNALS), 2)
    return rows


def _detection(db: Session, cfg: dict) -> list[dict[str, Any]]:
    tl = catalog.timeline(cfg)
    o = cfg["observability"]
    now = datetime.now(UTC).replace(tzinfo=None)
    out = []
    for i, m in enumerate(tl.month_starts):
        m0 = datetime.combine(m, datetime.min.time())
        if m0 >= now:
            break
        m1 = (
            datetime.combine(tl.month_starts[i + 1], datetime.min.time())
            if i + 1 < tl.months
            else now
        )
        q = (
            select(Incident.opened_at, Deployment.deployed_at)
            .join(Deployment, Incident.deployment_id == Deployment.id)
            .where(Incident.opened_at >= m0, Incident.opened_at < m1)
        )
        ttd = [(a - b).total_seconds() / 60 for a, b in db.execute(q).all()]
        out.append(
            {
                "month": f"{m.year}-{m.month:02d}",
                "label": m.strftime("%b"),
                "mttd_minutes": round(median(ttd), 1) if ttd else None,
                "incidents": len(ttd),
                "traces_cover": o["traces_cover"][i] if i < len(o["traces_cover"]) else None,
                "slo_cover": o["slo_cover"][i] if i < len(o["slo_cover"]) else None,
            }
        )
    return out


@router.get("")
async def overview(
    window_s: int = Query(default=900, ge=60, le=86400), db: Session = Depends(get_db)
) -> dict[str, Any]:
    cfg = catalog.load()
    sig = summarize(LOGS.since(window_s), window_s)
    months = _detection(db, cfg)
    known = [m for m in months if m["mttd_minutes"] is not None]
    return {
        "otel": telemetry.status(),
        "stack": await stack_status(cfg),
        "signals": {
            "window_s": window_s,
            "requests": sig.get("requests"),
            "rps": sig.get("rps"),
            "error_rate": sig.get("error_rate"),
            "p50_ms": sig.get("p50_ms"),
            "p95_ms": sig.get("p95_ms"),
            "routes": sig.get("routes", [])[:8],
        },
        "traces": _traces(),
        "coverage": coverage(cfg),
        "months": months,
        "mttd_before": known[0]["mttd_minutes"] if known else None,
        "mttd_now": known[-1]["mttd_minutes"] if known else None,
        "grafana_url": cfg["observability"]["grafana_url"],
        "jaeger_url": cfg["observability"]["jaeger_url"],
    }


@router.get("/traces/{trace_id}")
def trace_detail(trace_id: str) -> dict[str, Any]:
    spans = [s for s in list(telemetry.RING.spans) if s["trace_id"] == trace_id]
    if not spans:
        raise HTTPException(404, "trace not in the in-app buffer (it may have rolled off)")
    t0 = min(s["start_ns"] for s in spans)
    depth: dict[str, int] = {}
    ids = {s["span_id"]: s for s in spans}

    def d(s: dict) -> int:
        if s["span_id"] in depth:
            return depth[s["span_id"]]
        p = ids.get(s["parent_id"] or "")
        depth[s["span_id"]] = 0 if p is None else d(p) + 1
        return depth[s["span_id"]]

    rows = sorted(spans, key=lambda s: s["start_ns"])
    return {
        "trace_id": trace_id,
        "duration_ms": round((max(s["end_ns"] for s in spans) - t0) / 1e6, 2),
        "spans": [
            {
                "span_id": s["span_id"],
                "parent_id": s["parent_id"],
                "name": s["name"],
                "depth": d(s),
                "offset_ms": round((s["start_ns"] - t0) / 1e6, 2),
                "duration_ms": s["duration_ms"],
                "status": s["status"],
                "attributes": {
                    k: v
                    for k, v in s["attributes"].items()
                    if not str(k).startswith(("http.request.header", "db.statement"))
                }
                | (
                    {"db.statement": str(s["attributes"]["db.statement"])[:200]}
                    if "db.statement" in s["attributes"]
                    else {}
                ),
            }
            for s in rows
        ],
    }

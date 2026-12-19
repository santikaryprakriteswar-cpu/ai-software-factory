"""Backs the DevOps, Operations and Log Analyzer screens."""

import time

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app import __version__
from app.config import get_settings
from app.insights import business, catalog
from app.insights import engine as E
from app.ops.analysis import ai_summary, analyze, summarize
from app.ops.github import pipeline_overview
from app.ops.logbuffer import LOGS
from app.ops.value import EVENTS, ValueEvent, report, team_for

router = APIRouter(prefix="/ops", tags=["ops"])


@router.get("/summary")
def ops_summary(window_s: int = Query(default=300, ge=10, le=86400)):
    s = get_settings()
    data = summarize(LOGS.since(window_s), window_s)
    data.update(
        {
            "version": __version__,
            "environment": s.environment,
            "uptime_s": round(time.time() - LOGS.started_at),
            "chaos": {
                "enabled": s.chaos_enabled,
                "latency_ms": s.chaos_latency_ms,
                "error_rate": s.chaos_error_rate,
            },
        }
    )
    return data


@router.get("/logs")
def ops_logs(
    window_s: int = Query(default=900, ge=10, le=86400),
    level: str | None = None,
    route: str | None = None,
    min_status: int | None = Query(default=None, ge=100, le=599),
    q: str | None = None,
    limit: int = Query(default=200, ge=1, le=2000),
):
    recs = LOGS.since(window_s)
    if level:
        recs = [r for r in recs if r.level == level]
    if route:
        recs = [r for r in recs if r.route == route]
    if min_status:
        recs = [r for r in recs if r.status >= min_status]
    if q:
        ql = q.lower()
        recs = [r for r in recs if ql in f"{r.route} {r.detail} {r.request_id} {r.msg}".lower()]
    return {"count": len(recs), "logs": [r.to_dict() for r in reversed(recs[-limit:])]}


@router.post("/logs/analyze")
async def ops_analyze(
    window_s: int = Query(default=900, ge=10, le=86400),
    use_ai: bool = True,
    provider: str | None = Query(default=None, pattern="^(anthropic|bedrock|openai|ollama)$"),
    model: str | None = Query(default=None, max_length=80),
):
    recs = LOGS.since(window_s)
    summary = summarize(recs, window_s)
    result = analyze(recs)
    sample = [r.to_dict() for r in recs if r.status >= 500][-25:]
    result["summary"] = summary
    result["ai"] = (
        await ai_summary(summary, result, sample, provider, model)
        if use_ai
        else {"enabled": False, "text": ""}
    )
    return result


class ChaosIn(BaseModel):
    enabled: bool
    latency_ms: int = Field(default=0, ge=0, le=10000)
    error_rate: float = Field(default=0.0, ge=0, le=1)


@router.post("/chaos")
def set_chaos(body: ChaosIn):
    s = get_settings()
    if s.environment == "production":
        raise HTTPException(403, "chaos controls are disabled in production")
    s.chaos_enabled = body.enabled
    s.chaos_latency_ms = body.latency_ms
    s.chaos_error_rate = body.error_rate
    return {
        "enabled": s.chaos_enabled,
        "latency_ms": s.chaos_latency_ms,
        "error_rate": s.chaos_error_rate,
    }


@router.get("/devops")
async def devops(days: int = Query(default=30, ge=1, le=90), fresh: bool = False):
    """GitHub Actions runs plus live DORA keys from the connected repository (read-only)."""
    return await pipeline_overview(days=days, fresh=fresh)


# ---------------- AI value (DX AI Measurement Framework) ----------------
class ValueEventIn(BaseModel):
    skill: str = Field(min_length=1, max_length=60)
    engineer: str = Field(default="unknown", max_length=120)
    jira_key: str | None = Field(default=None, max_length=40)
    outcome: str = Field(default="completed", pattern="^(completed|abandoned)$")
    minutes_saved: float | None = Field(default=None, ge=-600, le=2400)


@router.post("/value/events", status_code=201)
def record_value_event(body: ValueEventIn):
    """Called by the Claude Code UserPromptSubmit hook each time a project skill runs."""
    EVENTS.add(ValueEvent(ts=time.time(), team=team_for(body.jira_key), **body.model_dump()))
    return {"recorded": True}


def _business_uplift(share: float) -> dict[str, float]:
    """Monthly B2B + HelixVM revenue above the baseline month, times the attribution share."""
    if share <= 0:
        return {}
    b2b_m = {t["period"]: t["revenue"] for t in business.b2b("12m")["trend"]}
    b2c_m = {t["period"]: t["revenue"] for t in business.b2c("12m")["trend"]}
    keys = sorted(b2b_m)
    if not keys:
        return {}
    base = b2b_m[keys[0]] + b2c_m.get(keys[0], 0)
    days0 = business.b2b("12m")["trend"][0]["days"]
    out = {}
    for t in business.b2b("12m")["trend"]:
        k = t["period"]
        rev = b2b_m[k] + b2c_m.get(k, 0)
        expected = base / days0 * t["days"]
        out[k] = max(rev - expected, 0) * share
    return out


@router.get("/value")
def value_report(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    team: str | None = None,
    lens: str = Query(default="engineering", pattern="^(engineering|business)$"),
):
    """J-curve of cumulative AI net value + utilization, impact and cost for the range.

    lens=engineering: engineer time saved only (conservative).
    lens=business: also credits a share of revenue growth (engineering.ai.ai_attribution_share).
    """
    cfg = catalog.load()
    eng = cfg["engineering"]
    tl = catalog.timeline(cfg)
    start, _ = E.range_bounds(range, tl)
    if team == "all":
        team = None
    uplift = (
        _business_uplift(float(eng["ai"].get("ai_attribution_share", 0)))
        if lens == "business"
        else None
    )
    if uplift and team:
        share = next((t["engineers"] for t in eng["teams"] if t["id"] == team), 0) / sum(
            t["engineers"] for t in eng["teams"]
        )
        uplift = {k: v * share for k, v in uplift.items()}
    return {
        "range": {"key": range, "from": start.isoformat()},
        "lens": lens,
        "milestones": cfg["curves"]["milestones"],
        **report(
            EVENTS.all(),
            hourly_rate=float(eng["loaded_hourly_rate_usd"]),
            spend_per_active_engineer=float(eng["ai_spend_per_active_engineer_month_usd"]),
            months=tl.month_starts,
            range_start=start,
            team=team,
            business_uplift=uplift,
        ),
    }

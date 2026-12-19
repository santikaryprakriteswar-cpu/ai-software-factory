"""Backs the DevOps, Operations and Log Analyzer screens."""

import random
import time

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app import __version__
from app.config import get_settings
from app.ops.analysis import ai_summary, analyze, summarize
from app.ops.github import pipeline_overview
from app.ops.logbuffer import LOGS
from app.ops.value import BASELINES, DEFAULT_HOURLY_RATE, EVENTS, ValueEvent, report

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
async def ops_analyze(window_s: int = Query(default=900, ge=10, le=86400), use_ai: bool = True):
    recs = LOGS.since(window_s)
    summary = summarize(recs, window_s)
    result = analyze(recs)
    sample = [r.to_dict() for r in recs if r.status >= 500][-25:]
    result["summary"] = summary
    result["ai"] = (
        await ai_summary(summary, result, sample) if use_ai else {"enabled": False, "text": ""}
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
async def devops():
    return await pipeline_overview()


# ---------------- Business value ----------------
class ValueEventIn(BaseModel):
    skill: str = Field(min_length=1, max_length=60)
    engineer: str = Field(default="unknown", max_length=120)
    jira_key: str | None = Field(default=None, max_length=40)
    outcome: str = Field(default="completed", pattern="^(completed|abandoned)$")


@router.post("/value/events", status_code=201)
def record_value_event(body: ValueEventIn):
    EVENTS.add(ValueEvent(ts=time.time(), **body.model_dump()))
    return {"recorded": True}


@router.get("/value")
def value_report(
    days: int = Query(default=30, ge=1, le=365),
    hourly_rate: float = Query(default=DEFAULT_HOURLY_RATE, gt=0, le=1000),
    ai_cost_per_task: float = Query(default=2.0, ge=0, le=500),
):
    return report(EVENTS.since(days * 86400), hourly_rate, ai_cost_per_task)


@router.post("/value/sample")
def load_sample_value_data(engineers: int = Query(default=6, ge=1, le=50)):
    """Load clearly-flagged SAMPLE events for a demo before real usage accumulates."""
    rng = random.Random(42)
    skills = list(BASELINES)
    weights = [10, 14, 9, 18, 8, 3, 1, 4, 3, 2, 1, 4, 2, 3]
    now = time.time()
    for i in range(engineers * 25):
        EVENTS.add(
            ValueEvent(
                ts=now - rng.uniform(0, 29 * 86400),
                skill=rng.choices(skills, weights)[0],
                engineer=f"engineer-{(i % engineers) + 1}",
                jira_key=f"DP-{rng.randint(1, 60)}",
                outcome="completed" if rng.random() > 0.08 else "abandoned",
                sample=True,
            )
        )
    return {"loaded": engineers * 25, "sample": True}


@router.delete("/value/sample")
def clear_sample_value_data():
    EVENTS.clear_samples()
    return {"cleared": True}

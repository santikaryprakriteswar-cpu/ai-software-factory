"""DORA + business outcomes API (Business Value and DevOps screens).

Real data paths:
  * CI/CD posts each production deploy to POST /ops/deployments (see .github/workflows/ci.yml)
  * Incidents come from POST /ops/incidents (on-call tooling, /incident-triage skill)
  * Work items come from Jira via /integrations/jira/webhook (created/resolved, Bug vs Story,
    "onboarding" and "ai-assisted" labels)
"""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.governance import record
from app.insights import catalog, history
from app.insights import engine as E
from app.models import Deployment, Incident, Task, _now
from app.ops import dora as D

router = APIRouter(prefix="/ops", tags=["dora"])


class DeploymentIn(BaseModel):
    version: str = Field(min_length=1, max_length=60)
    service: str = "devpulse"
    environment: str = "production"
    commit_sha: str = ""
    first_commit_at: datetime | None = None
    deployed_at: datetime | None = None
    unplanned: bool = False
    change_type: str = Field(default="", pattern="^(new|sustaining|)$")


class IncidentIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    severity: str = Field(default="sev3", pattern="^sev[1-4]$")
    deployment_id: int | None = None
    opened_at: datetime | None = None


@router.post("/deployments", status_code=201)
def record_deployment(body: DeploymentIn, db: Session = Depends(get_db)):
    d = Deployment(**body.model_dump(exclude_none=True))
    db.add(d)
    db.commit()
    return {"id": d.id}


@router.post("/incidents", status_code=201)
def open_incident(body: IncidentIn, db: Session = Depends(get_db)):
    inc = Incident(**body.model_dump(exclude_none=True))
    if body.deployment_id:
        dep = db.get(Deployment, body.deployment_id)
        if dep is None:
            raise HTTPException(404, "deployment not found")
        dep.caused_failure = True  # counts toward change fail rate
    db.add(inc)
    db.commit()
    return {"id": inc.id}


@router.post("/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: int, db: Session = Depends(get_db)):
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(404, "incident not found")
    inc.resolved_at = _now()
    db.commit()
    return {"id": inc.id, "recovery_hours": round(D._hours(inc.opened_at, inc.resolved_at), 2)}


def _team(team: str | None) -> dict | None:
    if not team or team == "all":
        return None
    t = next((t for t in catalog.load()["engineering"]["teams"] if t["id"] == team), None)
    if t is None:
        raise HTTPException(404, f"unknown team {team}")
    return t


def _load(db: Session, start: datetime, end: datetime, team: dict | None = None):
    dq = select(Deployment).where(Deployment.deployed_at >= start, Deployment.deployed_at < end)
    iq = select(Incident).where(Incident.opened_at >= start, Incident.opened_at < end)
    tq = select(Task).where(
        Task.resolved_at.is_not(None), Task.resolved_at >= start, Task.resolved_at < end
    )
    if team:
        dq = dq.where(Deployment.service == team["service"])
        iq = iq.join(Deployment, Incident.deployment_id == Deployment.id).where(
            Deployment.service == team["service"]
        )
        tq = tq.where(Task.jira_key.like(f"{team['jira']}-%"))
    return db.scalars(dq).all(), db.scalars(iq).all(), db.scalars(tq).all()


def _dt(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


@router.get("/dora")
def dora_metrics(
    days: int | None = Query(default=None, ge=1, le=365),
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    team: str | None = None,
    db: Session = Depends(get_db),
):
    """DORA keys for a window (`days`, or a named `range`), optionally for one team."""
    t = _team(team)
    end = _now()
    if days:
        start = end - timedelta(days=days)
    else:
        start = _dt(E.range_bounds(range, catalog.timeline())[0])
    deploys, incidents, _ = _load(db, start, end, t)
    span = max((end - start).total_seconds() / 86400, 1)
    return {"days": round(span), **D.dora(deploys, incidents, span), "benchmarks": D.BENCHMARKS}


def _period(db: Session, start: datetime, end: datetime, team: dict | None) -> dict:
    eng = catalog.load()["engineering"]
    engineers = team["engineers"] if team else sum(t["engineers"] for t in eng["teams"])
    deploys, incidents, tasks = _load(db, start, end, team)
    span = max((end - start).total_seconds() / 86400, 1)
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        **D.outcomes(tasks, span, engineers, eng["loaded_hourly_rate_usd"], eng["hours_per_week"]),
        **D.dora(deploys, incidents, span),
    }


@router.get("/delivery")
def delivery(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    team: str | None = None,
    db: Session = Depends(get_db),
):
    """Delivery performance for the selected range vs the baseline month, plus a monthly trend.

    Real data paths: CI posts deploys (POST /ops/deployments), on-call tooling posts incidents,
    Jira posts work items (/integrations/jira/webhook)."""
    t = _team(team)
    tl = catalog.timeline()
    start, end = E.range_bounds(range, tl)
    b0, b1 = E.baseline_bounds(tl)
    current = _period(db, _dt(start), _dt(end) + timedelta(days=1), t)
    baseline = _period(db, _dt(b0), _dt(b1) + timedelta(days=1), t)
    months = []
    for i, m in enumerate(tl.month_starts):
        nxt = tl.month_starts[i + 1] if i + 1 < len(tl.month_starts) else None
        m_end = min(_dt(nxt) if nxt else _now(), _now())
        if _dt(m) >= m_end:
            continue
        p = _period(db, _dt(m), m_end, t)
        months.append(
            {
                "month": f"{m.year}-{m.month:02d}",
                "label": m.strftime("%b"),
                "in_range": m >= date(start.year, start.month, 1),
                **{
                    k: p[k]
                    for k in (
                        "deployment_frequency_per_week",
                        "lead_time_hours",
                        "change_fail_rate",
                        "recovery_time_hours",
                        "throughput_per_week",
                        "bug_turnaround_hours",
                        "feature_lead_days",
                        "onboarding_cycle_days",
                        "ai_assisted_share",
                        "cost_per_item_usd",
                        "overall_tier",
                    )
                },
            }
        )
    return {
        "range": {"key": range, "from": start.isoformat(), "to": end.isoformat()},
        "team": t["name"] if t else None,
        "baseline": baseline,
        "current": current,
        "kpis": D.compare(baseline, current),
        "months": months,
        "benchmarks": D.BENCHMARKS,
    }


@router.get("/outcomes")
def business_outcomes(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    team: str | None = None,
    db: Session = Depends(get_db),
):
    """Kept for API clients: same as /ops/delivery."""
    return delivery(range=range, team=team, db=db)


# ---------------- History (seed script) ----------------
@router.post("/history")
def load_engineering_history(db: Session = Depends(get_db)):
    """Load 12 months of deploys, incidents, Jira items and skill runs that follow the storyline
    in config/business_metrics.toml. Replaces any history loaded before."""
    out = history.load_history(db)
    record(
        db,
        "history loaded",
        "12-month engineering history",
        f"{out['deployments']} deploys, {out['pull_requests']} PRs, {out['work_items']} Jira items",
        actor="history loader",
    )
    return out


@router.delete("/history")
def clear_engineering_history(db: Session = Depends(get_db)):
    history.clear(db)
    return {"cleared": True}

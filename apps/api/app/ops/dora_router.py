"""DORA + business outcomes API (Business Value and DevOps screens).

Real data paths:
  * CI/CD posts each production deploy to POST /ops/deployments (see .github/workflows/ci.yml)
  * Incidents come from POST /ops/incidents (on-call tooling, /incident-triage skill)
  * Work items come from Jira via /integrations/jira/webhook (created/resolved, Bug vs Story,
    "onboarding" and "ai-assisted" labels)
"""

import random
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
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


def _load(db: Session, start: datetime, end: datetime):
    deploys = db.scalars(
        select(Deployment).where(Deployment.deployed_at >= start, Deployment.deployed_at < end)
    ).all()
    incidents = db.scalars(
        select(Incident).where(Incident.opened_at >= start, Incident.opened_at < end)
    ).all()
    tasks = db.scalars(
        select(Task).where(
            Task.resolved_at.is_not(None), Task.resolved_at >= start, Task.resolved_at < end
        )
    ).all()
    return deploys, incidents, tasks


@router.get("/dora")
def dora_metrics(days: int = Query(default=30, ge=1, le=365), db: Session = Depends(get_db)):
    end = _now()
    deploys, incidents, _ = _load(db, end - timedelta(days=days), end)
    return {"days": days, **D.dora(deploys, incidents, days), "benchmarks": D.BENCHMARKS}


@router.get("/outcomes")
def business_outcomes(
    adoption_date: datetime | None = Query(default=None, description="When AI tooling went live"),
    days: int = Query(default=90, ge=7, le=365),
    engineers: int = Query(default=8, ge=1, le=1000),
    hourly_rate: float = Query(default=110, gt=0, le=1000),
    hours_per_week: float = Query(default=40, gt=0, le=80),
    db: Session = Depends(get_db),
):
    """Before-vs-after-AI comparison over equal windows around the adoption date."""
    s = get_settings()
    adoption = adoption_date or s.ai_adoption_date or (_now() - timedelta(days=days))
    (b0, b1), (a0, a1) = D.window(_now(), adoption, days)
    span_days = max((a1 - a0).total_seconds() / 86400, 1)

    def period(start: datetime, end: datetime) -> dict:
        deploys, incidents, tasks = _load(db, start, end)
        return {
            "from": start.isoformat(),
            "to": end.isoformat(),
            **D.outcomes(tasks, span_days, engineers, hourly_rate, hours_per_week),
            **D.dora(deploys, incidents, span_days),
        }

    before, after = period(b0, b1), period(a0, a1)
    sample = db.scalar(select(Task.id).where(Task.is_sample.is_(True)).limit(1)) is not None
    return {
        "adoption_date": adoption.isoformat(),
        "window_days": round(span_days),
        "assumptions": {
            "engineers": engineers,
            "hourly_rate_usd": hourly_rate,
            "hours_per_week": hours_per_week,
        },
        "before": before,
        "after": after,
        "kpis": D.compare(before, after),
        "benchmarks": D.BENCHMARKS,
        "contains_sample_data": sample,
    }


# ---------------- Sample data for demos (clearly flagged, removable) ----------------
@router.post("/outcomes/sample")
def load_sample_outcomes(
    days: int = Query(default=90, ge=14, le=180), db: Session = Depends(get_db)
):
    """Synthesizes `days` before and `days` after an adoption date `days` ago.

    Profiles are modeled on a mid-size team moving from DORA 'medium' to 'high/elite'.
    The response and the UI label everything as SAMPLE DATA.
    """
    clear_sample_outcomes(db)
    rng = random.Random(7)
    now = _now()
    adoption = now - timedelta(days=days)
    profiles = {
        # period: (deploys/week, lead_h, cfr, recovery_h, onboarding_d, feature_d, bug_h, items/wk)
        "before": (2.5, 120, 0.18, 20, 21, 12, 72, 14),
        "after": (9.0, 20, 0.09, 4, 10, 6, 30, 27),
    }
    for name, (dpw, lead, cfr, rec, onb, feat, bug, ipw) in profiles.items():
        start = adoption - timedelta(days=days) if name == "before" else adoption
        ai = name == "after"
        n_deploys = int(dpw * days / 7)
        for i in range(n_deploys):
            at = start + timedelta(days=rng.uniform(0, days))
            fail = rng.random() < cfr
            dep = Deployment(
                version=f"1.{i}.0",
                commit_sha=f"{rng.getrandbits(40):010x}",
                first_commit_at=at - timedelta(hours=rng.lognormvariate(0, 0.5) * lead),
                deployed_at=at,
                caused_failure=fail,
                unplanned=fail and rng.random() < 0.6,
                is_sample=True,
            )
            db.add(dep)
            if fail:
                db.flush()
                db.add(
                    Incident(
                        title=f"Regression after {dep.version}",
                        severity="sev2",
                        deployment_id=dep.id,
                        opened_at=at + timedelta(minutes=20),
                        resolved_at=at + timedelta(hours=rng.lognormvariate(0, 0.4) * rec),
                        is_sample=True,
                    )
                )
        mix = [("feature", feat * 24, 0.45), ("bug", bug, 0.40), ("onboarding", onb * 24, 0.15)]
        for k in range(int(ipw * days / 7)):
            kind, cycle_h, _ = rng.choices(mix, [m[2] for m in mix])[0]
            done = start + timedelta(days=rng.uniform(0, days))
            db.add(
                Task(
                    title=f"[sample] {kind} #{k}",
                    kind=kind,
                    status="done",
                    ai_assisted=ai and rng.random() < 0.8,
                    is_sample=True,
                    created_at=done - timedelta(hours=rng.lognormvariate(0, 0.35) * cycle_h),
                    resolved_at=done,
                )
            )
    db.commit()
    return {"sample": True, "adoption_date": adoption.isoformat(), "days": days}


@router.delete("/outcomes/sample")
def clear_sample_outcomes(db: Session = Depends(get_db)):
    db.execute(delete(Incident).where(Incident.is_sample.is_(True)))
    db.execute(delete(Deployment).where(Deployment.is_sample.is_(True)))
    db.execute(delete(Task).where(Task.is_sample.is_(True)))
    db.commit()
    return {"cleared": True}

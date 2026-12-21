"""Software factory API: readiness, Jira stories, runs, spec sign-off, artefacts."""

import json
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import llm as L
from app.agents import providers as P
from app.db import get_db
from app.factory import jira as JI
from app.factory import pipeline as PL
from app.factory import runner as FR
from app.factory import store
from app.factory.agents import FACTORY_NAMES, FACTORY_ROLES, FACTORY_TOOLS, STAGES
from app.governance import record
from app.models import AgentRun, AgentSpan, FactoryRun

router = APIRouter(prefix="/factory", tags=["software factory"])


class StartIn(BaseModel):
    issue_key: str = Field(pattern=r"^[A-Z][A-Z0-9]+-\d+$")
    provider: str | None = None
    model: str | None = None
    push: bool = True  # False: run everything locally, no push, no PR, Jira unchanged


class ApproveIn(BaseModel):
    approver: str = Field(min_length=2, max_length=80)


class NotesIn(BaseModel):
    notes: str = Field(min_length=3, max_length=4000)


@router.get("/config")
def config(push: bool = True) -> dict[str, Any]:
    plan = P.ModelPlan(P.default_provider(), P.MIX)
    return {
        **FR.readiness(push),
        "settings": PL.cfg(),
        "stages": list(STAGES),
        "agents": [
            {
                "id": a,
                "name": FACTORY_NAMES[a],
                "role": FACTORY_ROLES[a],
                "tools": list(FACTORY_TOOLS[a]),
                "model": plan.model_for(a),
            }
            for a in FACTORY_NAMES
        ],
    }


@router.get("/stories")
def stories() -> dict[str, Any]:
    j = JI.client()
    ok, detail = j.ready()
    base = {"detail": detail, "default_key": j.default_key, "allow_write": j.allow_write}
    if not ok:
        return {**base, "ready": False, "stories": []}
    try:
        items = j.open_stories()
    except JI.JiraError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {**base, "ready": True, "stories": items}


def _row(r: FactoryRun, ar: AgentRun | None) -> dict[str, Any]:
    return {
        "id": r.id,
        "agent_run_id": r.agent_run_id,
        "issue_key": r.issue_key,
        "issue_summary": r.issue_summary,
        "issue_url": r.issue_url,
        "stage": r.stage,
        "status": r.status,
        "push": r.push,
        "provider": r.provider,
        "model_plan": r.model_plan,
        "model_name": P.choice_name(r.model_plan),
        "branch": r.branch,
        "pr_url": r.pr_url,
        "pr_number": r.pr_number,
        "ci_status": r.ci_status,
        "review_rounds": r.review_rounds,
        "ci_fixes": r.ci_fixes,
        "approved_by": r.approved_by,
        "approved_at": r.approved_at.isoformat() + "Z" if r.approved_at else None,
        "error": r.error,
        "created_at": r.created_at.isoformat() + "Z",
        "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
        "current_step": ar.current_step if ar else "",
        "cost_usd": round(ar.cost_usd, 4) if ar else 0.0,
        "tokens": (ar.tokens_in + ar.tokens_out) if ar else 0,
        "llm_calls": ar.llm_calls if ar else 0,
        "tool_calls": ar.tool_calls if ar else 0,
    }


@router.get("/runs")
def list_runs(limit: int = 20, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(select(FactoryRun).order_by(FactoryRun.id.desc()).limit(limit)).all()
    ars = {
        a.id: a
        for a in db.scalars(select(AgentRun).where(AgentRun.id.in_([r.agent_run_id for r in rows])))
    }
    return [_row(r, ars.get(r.agent_run_id)) for r in rows]


@router.get("/runs/{fid}")
def get_run(fid: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(FactoryRun, fid)
    if r is None:
        raise HTTPException(404, "run not found")
    ar = db.get(AgentRun, r.agent_run_id)
    per: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"llm_calls": 0, "tool_calls": 0, "tokens": 0, "cost_usd": 0.0, "ms": 0}
    )
    for s in db.scalars(select(AgentSpan).where(AgentSpan.run_id == r.agent_run_id)):
        if s.agent not in FACTORY_NAMES:
            continue
        a = per[s.agent]
        if s.kind == "llm":
            a["llm_calls"] += 1
            a["tokens"] += s.tokens_in + s.tokens_out
            a["cost_usd"] += s.cost_usd
            a["ms"] += s.duration_ms
        elif s.kind == "tool":
            a["tool_calls"] += 1
            a["ms"] += s.duration_ms
    art = store.artifacts(r)
    plan = P.ModelPlan(r.provider, r.model_plan)
    agents = [
        {
            "id": a,
            "name": FACTORY_NAMES[a],
            "model": plan.model_for(a),
            **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in per[a].items()},
        }
        for a in FACTORY_NAMES
    ]
    art.pop("diff", None)  # served by /patch
    return {**_row(r, ar), "artifacts": art, "agents": agents, "stages": list(STAGES)}


@router.get("/runs/{fid}/patch", response_class=PlainTextResponse)
def patch(fid: int, db: Session = Depends(get_db)) -> str:
    r = db.get(FactoryRun, fid)
    if r is None:
        raise HTTPException(404, "run not found")
    return str(store.artifacts(r).get("diff", ""))


def _guard(fn: Any, *a: Any) -> None:
    try:
        fn(*a)
    except (FR.FactoryError, L.AgentConfigError, P.ProviderError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/runs", status_code=202)
def start(body: StartIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        plan = P.resolve(body.provider, body.model)
        fid = FR.start(body.issue_key, plan, body.push)
    except (FR.FactoryError, L.AgentConfigError, P.ProviderError) as exc:
        raise HTTPException(409, str(exc)) from exc
    record(
        db,
        "factory run started",
        body.issue_key,
        json.dumps(
            {"run": fid, "push": body.push, "provider": plan.provider, "model": plan.choice}
        ),
    )
    return {"id": fid}


@router.post("/runs/{fid}/approve", status_code=202)
def approve(fid: int, body: ApproveIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    _guard(FR.approve, fid, body.approver)
    run = store.get(fid)
    record(
        db,
        "factory spec approved",
        run.issue_key if run else str(fid),
        f"run {fid}",
        actor=body.approver,
    )
    return {"id": fid, "status": "approved"}


@router.post("/runs/{fid}/revise", status_code=202)
def revise(fid: int, body: NotesIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    _guard(FR.revise, fid, body.notes)
    record(db, "factory spec sent back", str(fid), body.notes[:500])
    return {"id": fid, "status": "revising"}


@router.post("/runs/{fid}/reject")
def reject(fid: int, body: NotesIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    _guard(FR.reject, fid, body.notes)
    record(db, "factory spec rejected", str(fid), body.notes[:500])
    return {"id": fid, "status": "rejected"}


@router.post("/runs/{fid}/cancel", status_code=202)
def cancel(fid: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not FR.cancel(fid):
        raise HTTPException(409, "the run is not in progress")
    record(db, "factory run cancelled", str(fid))
    return {"id": fid, "status": "cancelling"}

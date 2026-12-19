"""Agent factory API: missions, runs (with full traces) and aggregate stats."""

import json
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import llm as L
from app.agents import providers as P
from app.agents import runner
from app.agents.missions import AGENT_ROLES, AGENT_TOOLS, MISSIONS
from app.db import get_db
from app.insights import catalog
from app.models import AgentRun, AgentSpan

router = APIRouter(prefix="/agents", tags=["agents"])


class RunIn(BaseModel):
    mission: str
    provider: str | None = None  # anthropic | bedrock; default AI_PROVIDER
    model: str | None = None  # "mix" or one model id for every agent


def _run(r: AgentRun) -> dict:
    dur = (r.finished_at - r.started_at).total_seconds() if r.finished_at else None
    return {
        "id": r.id,
        "mission": r.mission,
        "title": r.title,
        "goal": r.goal,
        "status": r.status,
        "provider": r.provider,
        "model_plan": r.model_plan,
        "model_name": P.choice_name(r.model_plan),
        "iterations": r.iterations,
        "eval_score": r.eval_score,
        "goal_met": r.goal_met,
        "tokens_in": r.tokens_in,
        "tokens_out": r.tokens_out,
        "cost_usd": round(r.cost_usd, 4),
        "llm_calls": r.llm_calls,
        "tool_calls": r.tool_calls,
        "result": r.result,
        "error": r.error,
        "started_at": r.started_at.isoformat() + "Z",
        "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
        "duration_s": round(dur, 1) if dur is not None else None,
    }


def _span(s: AgentSpan) -> dict:
    try:
        content = json.loads(s.content) if s.content else None
    except ValueError:
        content = s.content
    return {
        "seq": s.seq,
        "iteration": s.iteration,
        "kind": s.kind,
        "agent": s.agent,
        "target": s.target,
        "name": s.name,
        "status": s.status,
        "tokens_in": s.tokens_in,
        "tokens_out": s.tokens_out,
        "cost_usd": round(s.cost_usd, 5),
        "started_ms": s.started_ms,
        "duration_ms": s.duration_ms,
        "content": content,
    }


@router.get("/missions")
def missions() -> dict:
    cfg = catalog.load().get("agents", {})
    roles = ["supervisor", "developer", "qa", "devops", "evaluator"]
    plan = P.ModelPlan(P.default_provider(), P.MIX)
    return {
        **_providers(),
        "settings": {k: cfg.get(k) for k in ("max_iterations", "eval_threshold", "max_tool_steps")},
        "agents": [
            {
                "id": a,
                "role": AGENT_ROLES[a],
                "model": plan.model_for(a),
                "tools": list(AGENT_TOOLS.get(a, ())),
            }
            for a in roles
        ],
        "missions": [
            {
                "id": m.id,
                "title": m.title,
                "area": m.area,
                "goal": m.goal,
                "agents": list(m.agents),
                "rubric": list(m.rubric),
                "tags": list(m.tags),
            }
            for m in MISSIONS.values()
        ],
    }


def _providers() -> dict:
    listing = P.listing()
    if L.MODEL_OVERRIDE:  # tests: every provider counts as available
        for p in listing["providers"]:
            p["available"], p["hint"] = True, ""
    return listing


@router.get("/providers")
def providers(refresh: bool = False) -> dict:
    """Providers with availability (Anthropic key, AWS credentials) and model choices."""
    if refresh:
        P.reset_cache()
    return _providers()


@router.post("/runs", status_code=202)
def start_run(body: RunIn) -> dict:
    mission = MISSIONS.get(body.mission)
    if mission is None:
        raise HTTPException(404, f"unknown mission {body.mission}")
    try:
        plan = P.resolve(body.provider, body.model)
    except P.ProviderError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        run_id = runner.start(mission, plan)
    except L.AgentConfigError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"id": run_id, "status": "queued"}


@router.get("/runs")
def list_runs(limit: int = 30, db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(limit)).all()
    return [_run(r) for r in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)) -> dict:
    r = db.get(AgentRun, run_id)
    if r is None:
        raise HTTPException(404, "run not found")
    spans = db.scalars(
        select(AgentSpan).where(AgentSpan.run_id == run_id).order_by(AgentSpan.seq)
    ).all()
    out = _run(r)
    out["spans"] = [_span(s) for s in spans]
    out["models"] = sorted({s.name for s in spans if s.kind == "llm" and s.name})
    edges: dict[tuple[str, str], int] = defaultdict(int)
    for s in spans:
        if s.kind == "message":
            edges[(s.agent, s.target)] += 1
        elif s.kind == "tool":
            edges[(s.agent, "mcp")] += 1
    out["edges"] = [{"from": a, "to": b, "count": n} for (a, b), n in sorted(edges.items())]
    return out


@router.get("/stats")
def stats(db: Session = Depends(get_db)) -> dict:
    runs = db.scalars(select(AgentRun)).all()
    spans = db.scalars(select(AgentSpan).where(AgentSpan.kind.in_(("llm", "tool")))).all()
    done = [r for r in runs if r.status in ("succeeded", "failed")]
    scored = [r.eval_score for r in done if r.eval_score is not None]
    by_model: dict[str, dict] = defaultdict(
        lambda: {"calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
    )
    by_agent: dict[str, dict] = defaultdict(
        lambda: {"llm_calls": 0, "tool_calls": 0, "tokens": 0, "cost_usd": 0.0}
    )
    tools: dict[str, int] = defaultdict(int)
    for s in spans:
        if s.kind == "llm":
            m = by_model[s.name or "unknown"]
            m["calls"] += 1
            m["tokens_in"] += s.tokens_in
            m["tokens_out"] += s.tokens_out
            m["cost_usd"] += s.cost_usd
            a = by_agent[s.agent]
            a["llm_calls"] += 1
            a["tokens"] += s.tokens_in + s.tokens_out
            a["cost_usd"] += s.cost_usd
        else:
            by_agent[s.agent]["tool_calls"] += 1
            tools[s.name] += 1
    return {
        "runs": len(runs),
        "finished": len(done),
        "goal_met": sum(1 for r in done if r.goal_met),
        "success_rate": round(sum(1 for r in done if r.goal_met) / len(done), 3) if done else None,
        "avg_eval_score": round(sum(scored) / len(scored), 3) if scored else None,
        "avg_iterations": round(sum(r.iterations for r in done) / len(done), 2) if done else None,
        "tokens_in": sum(r.tokens_in for r in runs),
        "tokens_out": sum(r.tokens_out for r in runs),
        "cost_usd": round(sum(r.cost_usd for r in runs), 4),
        "avg_cost_usd": round(sum(r.cost_usd for r in done) / len(done), 4) if done else None,
        "by_model": [
            {
                "model": k,
                **{kk: round(vv, 4) if isinstance(vv, float) else vv for kk, vv in v.items()},
            }
            for k, v in sorted(by_model.items())
        ],
        "by_agent": [
            {
                "agent": k,
                **{kk: round(vv, 4) if isinstance(vv, float) else vv for kk, vv in v.items()},
            }
            for k, v in sorted(by_agent.items())
        ],
        "tools": sorted(
            ({"tool": k, "calls": v} for k, v in tools.items()), key=lambda x: -x["calls"]
        ),
    }


@router.get("/compare")
def compare(mission: str | None = None, db: Session = Depends(get_db)) -> dict:
    """Finished runs side by side, grouped by provider and model plan."""
    q = select(AgentRun).where(AgentRun.status.in_(("succeeded", "failed")))
    if mission:
        q = q.where(AgentRun.mission == mission)
    runs = db.scalars(q.order_by(AgentRun.id.desc()).limit(200)).all()
    groups: dict[tuple[str, str], list[AgentRun]] = defaultdict(list)
    for r in runs:
        groups[(r.provider, r.model_plan)].append(r)

    def avg(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 4) if xs else None

    rows = []
    for (prov, plan), rs in sorted(groups.items()):
        durs = [(r.finished_at - r.started_at).total_seconds() for r in rs if r.finished_at]
        rows.append(
            {
                "provider": prov,
                "provider_name": P.LABELS.get(prov, prov),
                "model_plan": plan,
                "model_name": P.choice_name(plan),
                "runs": len(rs),
                "goal_met_rate": round(sum(r.goal_met for r in rs) / len(rs), 3),
                "avg_duration_s": avg(durs),
                "avg_tokens": avg([float(r.tokens_in + r.tokens_out) for r in rs]),
                "avg_cost_usd": avg([r.cost_usd for r in rs]),
                "avg_eval_score": avg([r.eval_score for r in rs if r.eval_score is not None]),
                "avg_iterations": avg([float(r.iterations) for r in rs]),
                "latest_run": rs[0].id,
            }
        )
    return {"mission": mission, "rows": rows}

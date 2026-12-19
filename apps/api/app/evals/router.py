"""Evaluation API: golden datasets, eval runs with per-case traces, and a leaderboard."""

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import llm as L
from app.agents import providers as P
from app.db import get_db
from app.evals import datasets as D
from app.evals import runner
from app.models import EvalCase, EvalRun

router = APIRouter(prefix="/evals", tags=["evaluation"])


def _run(r: EvalRun) -> dict[str, Any]:
    return {
        "id": r.id,
        "dataset": r.dataset,
        "dataset_version": r.dataset_version,
        "provider": r.provider,
        "provider_name": P.LABELS.get(r.provider, r.provider),
        "model_plan": r.model_plan,
        "model_name": P.choice_name(r.model_plan),
        "model": r.model,
        "status": r.status,
        "cases_total": r.cases_total,
        "cases_done": r.cases_done,
        "metrics": json.loads(r.metrics or "{}"),
        "tokens_in": r.tokens_in,
        "tokens_out": r.tokens_out,
        "cost_usd": round(r.cost_usd, 5),
        "error": r.error,
        "started_at": r.started_at.isoformat() + "Z",
        "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
    }


def _case(c: EvalCase) -> dict[str, Any]:
    return {
        "case_id": c.case_id,
        "status": c.status,
        "correct": c.correct,
        "prompt": json.loads(c.prompt or "[]"),
        "answer": json.loads(c.answer or "{}"),
        "raw": c.raw,
        "expected": json.loads(c.expected or "{}"),
        "scoring": json.loads(c.scoring or "{}"),
        "tokens_in": c.tokens_in,
        "tokens_out": c.tokens_out,
        "cost_usd": round(c.cost_usd, 6),
        "latency_ms": c.latency_ms,
        "error": c.error,
    }


@router.get("/datasets")
def datasets() -> dict:
    return {"datasets": [D.summary(d) for d in D.all_datasets().values()]}


@router.get("/datasets/{dataset_id}")
def dataset(dataset_id: str) -> dict:
    try:
        d = D.get(dataset_id)
    except D.DatasetError as exc:
        raise HTTPException(404, str(exc)) from exc
    keys = ("id", "ref", "title", "input", "expected", "rationale", "options")
    return {
        **D.summary(d),
        "instructions": d["instructions"],
        "cases": [{k: c.get(k) for k in keys} for c in d["cases"]],
    }


class EvalIn(BaseModel):
    dataset: str  # a dataset id, or "all"
    provider: str | None = None
    model: str | None = None


@router.post("/runs", status_code=202)
def start(body: EvalIn) -> dict:
    ids = list(D.all_datasets()) if body.dataset == "all" else [body.dataset]
    try:
        plan = P.resolve(body.provider, body.model)
        for i in ids:
            D.get(i)
    except (P.ProviderError, D.DatasetError) as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        runs = [runner.start(i, plan) for i in ids]
    except L.AgentConfigError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"runs": runs}


@router.get("/runs")
def runs(dataset: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    q = select(EvalRun).order_by(EvalRun.id.desc()).limit(100)
    if dataset:
        q = q.where(EvalRun.dataset == dataset)
    return [_run(r) for r in db.scalars(q)]


@router.get("/runs/{run_id}")
def run(run_id: int, db: Session = Depends(get_db)) -> dict:
    r = db.get(EvalRun, run_id)
    if r is None:
        raise HTTPException(404, "eval run not found")
    cases = db.scalars(select(EvalCase).where(EvalCase.run_id == run_id).order_by(EvalCase.id))
    by_id = {c.case_id: _case(c) for c in cases}
    try:
        order = [c["id"] for c in D.get(r.dataset)["cases"]]
    except D.DatasetError:
        order = list(by_id)
    return {**_run(r), "cases": [by_id[i] for i in order if i in by_id]}


@router.get("/leaderboard")
def leaderboard(db: Session = Depends(get_db)) -> dict:
    """Latest finished run per dataset, provider and model."""
    latest: dict[tuple[str, str, str], EvalRun] = {}
    for r in db.scalars(
        select(EvalRun).where(EvalRun.status == "succeeded").order_by(EvalRun.id.desc())
    ):
        latest.setdefault((r.dataset, r.provider, r.model_plan), r)
    rows = []
    for r in latest.values():
        m = json.loads(r.metrics or "{}")
        rows.append(
            {
                "run_id": r.id,
                "dataset": r.dataset,
                "dataset_version": r.dataset_version,
                "provider": r.provider,
                "provider_name": P.LABELS.get(r.provider, r.provider),
                "model_plan": r.model_plan,
                "model_name": P.choice_name(r.model_plan),
                "model": r.model,
                **{
                    k: m.get(k)
                    for k in (
                        "precision",
                        "recall",
                        "f1",
                        "specificity",
                        "accuracy",
                        "kappa",
                        "case_accuracy",
                        "errors",
                        "avg_latency_ms",
                    )
                },
                "cost_usd": round(r.cost_usd, 5),
                "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
            }
        )
    rows.sort(key=lambda x: (x["dataset"], -(x["f1"] or 0), x["cost_usd"]))
    return {"rows": rows}

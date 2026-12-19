"""Runs one model over one golden dataset, case by case, and records the full trace."""

import asyncio
import json
import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any, Literal

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, create_model
from sqlalchemy import select

from app import db as dbmod
from app.agents import llm as L
from app.agents.graph import _limit, _structured
from app.agents.providers import ModelPlan
from app.agents.tracing import cost_of
from app.evals import datasets as D
from app.evals.scoring import aggregate, score_case
from app.insights import catalog
from app.models import EvalCase, EvalRun

log = logging.getLogger("devpulse.evals")
CONCURRENCY = 4
ROLE = "evaluator"  # which model of a "mix" plan grades (the judge model)


def answer_schema(dataset: dict[str, Any], case: dict[str, Any]) -> type[BaseModel]:
    """The structured answer the model must return for this case."""
    fields: dict[str, Any] = {
        "reason": (str, Field(description="Short reasoning: the evidence and rule you used")),
    }
    for f in dataset["fields"]:
        labels = tuple(D.labels_for(f, case))
        lit = Literal.__getitem__(labels)  # type: ignore[attr-defined]
        desc = f.get("help") or f["name"]
        if f["type"] == "multilabel":
            fields[f["name"]] = (list[lit], Field(description=desc))  # type: ignore[valid-type]
        else:
            fields[f["name"]] = (lit, Field(description=desc))
    return create_model("Answer", **fields)


class _Usage(BaseCallbackHandler):
    run_inline = True

    def __init__(self) -> None:
        self.tokens_in = self.tokens_out = self.cache_read = 0
        self.model = ""
        self.raw = ""

    def on_llm_end(self, response, **kwargs):  # type: ignore[no-untyped-def,override]
        gen = (
            response.generations[0][0] if response.generations and response.generations[0] else None
        )
        msg = getattr(gen, "message", None)
        usage = getattr(msg, "usage_metadata", None) or {}
        self.tokens_in += int(usage.get("input_tokens", 0))
        self.tokens_out += int(usage.get("output_tokens", 0))
        self.cache_read += int((usage.get("input_token_details") or {}).get("cache_read", 0) or 0)
        self.model = (getattr(msg, "response_metadata", {}) or {}).get("model_name") or self.model
        content = getattr(msg, "content", "")
        self.raw = content if isinstance(content, str) else json.dumps(content, default=str)


def _messages(dataset: dict[str, Any], case: dict[str, Any]) -> list[Any]:
    return [
        SystemMessage(dataset["instructions"]),
        HumanMessage(case["input"]),
    ]


async def _one(
    run_id: int, dataset: dict[str, Any], case: dict[str, Any], plan: ModelPlan, call_s: float
) -> dict[str, Any]:
    msgs = _messages(dataset, case)
    usage = _Usage()
    t0 = time.perf_counter()
    answer: dict[str, Any] | None = None
    error = ""
    try:
        model = _structured(
            L.chat_model(ROLE, plan), answer_schema(dataset, case), plan.structured()
        )
        parsed = await _limit(
            lambda: model.ainvoke(msgs, config={"callbacks": [usage]}), call_s, "Model call"
        )
        answer = parsed.model_dump() if isinstance(parsed, BaseModel) else dict(parsed)
    except Exception as exc:  # recorded on the case; the run goes on
        error = f"{type(exc).__name__}: {exc}"[:1000]
    latency = int((time.perf_counter() - t0) * 1000)
    scored = score_case(dataset, case, answer)
    model_id = usage.model or plan.model_for(ROLE)
    cost = cost_of(model_id, usage.tokens_in, usage.tokens_out, usage.cache_read)
    with dbmod.SessionLocal() as db:
        db.add(
            EvalCase(
                run_id=run_id,
                case_id=case["id"],
                status="error" if error else "ok",
                prompt=json.dumps([{"role": m.type, "content": m.content} for m in msgs]),
                answer=json.dumps(answer or {}),
                raw=usage.raw[:20000],
                expected=json.dumps(case["expected"]),
                scoring=json.dumps(scored),
                correct=scored["correct"],
                tokens_in=usage.tokens_in,
                tokens_out=usage.tokens_out,
                cost_usd=cost,
                latency_ms=latency,
                error=error,
            )
        )
        run = db.get(EvalRun, run_id)
        if run is not None:
            run.cases_done += 1
            run.tokens_in += usage.tokens_in
            run.tokens_out += usage.tokens_out
            run.cost_usd += cost
            run.model = model_id
        db.commit()
    log.info(
        "eval run %s %s %s: %s",
        run_id,
        dataset["id"],
        case["id"],
        "error " + error if error else ("right" if scored["correct"] else "wrong"),
    )
    return scored


async def execute(run_id: int, dataset: dict[str, Any], plan: ModelPlan) -> None:
    cfg = catalog.load().get("agents", {})
    local = plan.provider == "ollama"
    call_s = float(cfg.get("local_call_timeout_s" if local else "call_timeout_s", 180))
    _update(run_id, status="running")
    sem = asyncio.Semaphore(1 if local else CONCURRENCY)

    async def guarded(case: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            return await _one(run_id, dataset, case, plan, call_s)

    try:
        scored = await asyncio.gather(*(guarded(c) for c in dataset["cases"]))
        metrics = aggregate(dataset, list(scored))
        with dbmod.SessionLocal() as db:
            run = db.get(EvalRun, run_id)
            errors = sum(
                1
                for c in db.scalars(select(EvalCase).where(EvalCase.run_id == run_id))
                if c.status == "error"
            )
            metrics["errors"] = errors
            if run is not None:
                metrics["avg_latency_ms"] = _avg_latency(db, run_id)
        _update(run_id, status="succeeded", metrics=json.dumps(metrics), finished=True)
    except Exception as exc:  # noqa: BLE001
        log.exception("eval run %s failed", run_id)
        _update(run_id, status="failed", error=f"{type(exc).__name__}: {exc}"[:2000], finished=True)


def _avg_latency(db: Any, run_id: int) -> float | None:
    xs = [c.latency_ms for c in db.scalars(select(EvalCase).where(EvalCase.run_id == run_id))]
    return round(sum(xs) / len(xs), 1) if xs else None


def _update(run_id: int, finished: bool = False, **fields: Any) -> None:
    with dbmod.SessionLocal() as db:
        run = db.get(EvalRun, run_id)
        if run is None:
            return
        for k, v in fields.items():
            setattr(run, k, v)
        if finished:
            run.finished_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()


def start(dataset_id: str, plan: ModelPlan, background: bool = True) -> int:
    L.check_ready(plan)
    d = D.get(dataset_id)
    with dbmod.SessionLocal() as db:
        run = EvalRun(
            dataset=d["id"],
            dataset_version=f"{d['version']} · {d['hash']}",
            provider=plan.provider,
            model_plan=plan.choice,
            model=plan.model_for(ROLE),
            cases_total=len(d["cases"]),
        )
        db.add(run)
        db.commit()
        run_id = run.id

    def main() -> None:
        asyncio.run(execute(run_id, d, plan))

    if background:
        threading.Thread(target=main, name=f"eval-run-{run_id}", daemon=True).start()
    else:
        main()
    return run_id


def fail_interrupted() -> int:
    with dbmod.SessionLocal() as db:
        runs = db.scalars(select(EvalRun).where(EvalRun.status.in_(("queued", "running")))).all()
        for r in runs:
            r.status, r.error = "failed", "Interrupted: the API stopped during this evaluation."
            r.finished_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()
        return len(runs)

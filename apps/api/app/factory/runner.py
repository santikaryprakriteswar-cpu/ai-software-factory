"""Runs the factory phases in a background thread, with the same limits, watchdog, cancel and
trace as the agent missions."""

import asyncio
import logging
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import func, select

from app import db as dbmod
from app import telemetry
from app.agents import llm as L
from app.agents import runner as R
from app.agents.providers import ModelPlan
from app.agents.tracing import Tracer
from app.config import REPO_ROOT, get_settings
from app.factory import github as GH
from app.factory import jira as JI
from app.factory import pipeline as P
from app.factory import store
from app.factory.workspace import Workspace
from app.models import AgentRun, AgentSpan, FactoryRun

log = logging.getLogger("devpulse.factory")
MISSION = "software-factory"


class FactoryError(RuntimeError):
    pass


def git_status() -> tuple[bool, str]:
    s = get_settings()
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", s.factory_git_remote],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, "git is not installed or not on PATH"
    if url.returncode != 0:
        return (
            False,
            f"No git remote '{s.factory_git_remote}': push this folder to GitHub (Step 14)",
        )
    clean = url.stdout.strip().split("@")[-1]  # never show credentials embedded in a URL
    return True, f"{s.factory_git_remote} → {clean} · PRs target {s.factory_base_branch}"


def readiness(push: bool) -> dict[str, Any]:
    j_ok, j = JI.client().ready()
    g_ok, g = GH.client().ready()
    r_ok, r = git_status() if (GH.OVERRIDE is None) else (True, "origin")
    return {
        "jira": {"ready": j_ok, "detail": j},
        "github": {"ready": g_ok, "detail": g},
        "git": {"ready": r_ok, "detail": r},
        "can_start": j_ok and (not push or (g_ok and r_ok)),
    }


# ------------------------------------------------------------------ lifecycle
def start(key: str, models: ModelPlan, push: bool) -> int:
    L.check_ready(models)
    ready = readiness(push)
    if not ready["jira"]["ready"]:
        raise FactoryError(ready["jira"]["detail"])
    if push and not ready["github"]["ready"]:
        raise FactoryError(ready["github"]["detail"])
    if push and not ready["git"]["ready"]:
        raise FactoryError(ready["git"]["detail"])
    with dbmod.SessionLocal() as db:
        ar = AgentRun(
            mission=MISSION,
            title=f"{key}: story to pull request",
            goal=f"Take Jira {key} end to end to a reviewed GitHub pull request",
            status="queued",
            provider=models.provider,
            model_plan=models.choice,
        )
        db.add(ar)
        db.flush()
        fr = FactoryRun(
            agent_run_id=ar.id,
            issue_key=key,
            push=push,
            provider=models.provider,
            model_plan=models.choice,
            status="queued",
        )
        db.add(fr)
        db.commit()
        fid = fr.id
    _launch(fid, "spec", "")
    return fid


def approve(fid: int, approver: str) -> None:
    run = _need(fid, "awaiting_approval")
    store.update(fid, approved_by=approver[:80], approved_at=store.now(), status="queued")
    store.stage(fid, "approval", "done", 0, f"Signed off by {approver}")
    _set_agent_run(run.agent_run_id, status="queued", current_step="Spec signed off")
    _launch(fid, "build", "")


def revise(fid: int, notes: str) -> None:
    run = _need(fid, "awaiting_approval")
    store.update(fid, status="queued")
    store.stage(fid, "approval", "done", 0, "Sent back with notes")
    _set_agent_run(run.agent_run_id, status="queued", current_step="Spec sent back")
    _launch(fid, "spec", notes)


def reject(fid: int, reason: str) -> None:
    run = _need(fid, "awaiting_approval")
    store.stage(fid, "approval", "failed", 0, f"Rejected: {reason}"[:200])
    store.update(fid, status="rejected", error=f"Spec rejected: {reason}"[:2000])
    _set_agent_run(
        run.agent_run_id, status="cancelled", error=f"Spec rejected: {reason}", finished=True
    )


def cancel(fid: int) -> bool:
    run = store.get(fid)
    if run is None:
        return False
    if run.status == "awaiting_approval":
        reject(fid, "cancelled from the screen")
        return True
    return R.cancel(run.agent_run_id)


def fail_interrupted() -> int:
    with dbmod.SessionLocal() as db:
        runs = db.scalars(
            select(FactoryRun).where(FactoryRun.status.in_(("queued", "running")))
        ).all()
        for r in runs:
            r.status = "failed"
            r.error = f"Interrupted: the API stopped during the {r.stage} stage. Start again."
            r.finished_at = store.now()
        db.commit()
        return len(runs)


def _need(fid: int, status: str) -> FactoryRun:
    run = store.get(fid)
    if run is None:
        raise FactoryError("run not found")
    if run.status != status:
        raise FactoryError(f"the run is {run.status.replace('_', ' ')}, not {status}")
    return run


def _set_agent_run(ar_id: int, finished: bool = False, **fields: Any) -> None:
    with dbmod.SessionLocal() as db:
        ar = db.get(AgentRun, ar_id)
        if ar is None:
            return
        for k, v in fields.items():
            setattr(ar, k, v)
        if finished:
            ar.finished_at = store.now()
            ar.current_step = ""
        db.commit()


def _launch(fid: int, phase: str, notes: str, background: bool = True) -> None:
    def main() -> None:
        loop = asyncio.new_event_loop()
        pool = ThreadPoolExecutor(16, thread_name_prefix=f"factory-{fid}")
        loop.set_default_executor(pool)
        try:
            loop.run_until_complete(_execute(fid, phase, notes))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            loop.close()

    if background:
        threading.Thread(target=main, name=f"factory-{fid}-{phase}", daemon=True).start()
    else:
        main()


async def _execute(fid: int, phase: str, notes: str) -> None:
    run = store.get(fid)
    assert run is not None
    ar_id = run.agent_run_id
    models = ModelPlan(run.provider, run.model_plan)
    tracer = Tracer(ar_id)
    tracer.provider = models.provider
    with dbmod.SessionLocal() as db:  # phase 2 continues the span numbering of phase 1
        tracer.seq = int(
            db.scalar(select(func.max(AgentSpan.seq)).where(AgentSpan.run_id == ar_id)) or 0
        )
        tracer.iteration = 0
    tracer.otel_root = telemetry.start_run_span(ar_id, MISSION, models.provider, models.choice)
    tracer.update_run(status="running", current_step="Starting")
    store.update(fid, status="running")
    limits = P.cfg()
    limit = limits["run_timeout_s"]

    async def go() -> dict[str, Any]:
        if phase == "spec":
            tracer.span(
                "node",
                "factory",
                name="start",
                content={
                    "issue": run.issue_key,
                    "push": run.push,
                    "provider": models.provider,
                    "model_plan": models.label(),
                    "notes": notes,
                },
            )
            ctx = P.Ctx(fid, tracer, models)
            await P.build_spec_graph(ctx, run.issue_key).ainvoke(
                {"notes": notes}, config={"recursion_limit": 20}
            )
            return {}
        cur = store.get(fid)
        assert cur is not None
        if cur.push:  # the story is now being built; a workflow without the status is fine
            try:
                moved = await asyncio.to_thread(
                    JI.client().transition, cur.issue_key, ["In Progress"]
                )
                tracer.span(
                    "tool", "requirements", target="jira", name="transition", content={"to": moved}
                )
            except JI.JiraError as exc:
                log.warning("factory run %s: Jira transition: %s", fid, exc)
        tracer.step("Creating the factory branch (git worktree)")
        ws = await asyncio.to_thread(
            Workspace.create, fid, cur.issue_key, cur.issue_summary or "change", cur.push
        )
        store.update(fid, branch=ws.branch, worktree=str(ws.path), art={"base_sha": ws.base_sha})
        tracer.span(
            "node",
            "factory",
            name="worktree",
            content={
                "branch": ws.branch,
                "path": str(ws.path),
                "base": ws.base_sha,
                "approved_by": cur.approved_by,
            },
        )
        ctx = P.Ctx(fid, tracer, models, ws)
        return dict(await P.build_pipeline(ctx).ainvoke({}, config={"recursion_limit": 80}))

    task = asyncio.ensure_future(go())
    loop = asyncio.get_running_loop()
    done = threading.Event()
    with R._LOCK:
        R._ACTIVE[ar_id] = (loop, task)
    threading.Thread(
        target=R._watchdog,
        args=(
            ar_id,
            tracer,
            loop,
            task,
            threading.get_ident(),
            done,
            models.provider == "ollama",
            limit,
        ),
        name=f"factory-watchdog-{fid}",
        daemon=True,
    ).start()
    try:
        final = await asyncio.wait_for(task, limit)
        if phase == "spec":
            store.update(fid, status="awaiting_approval", stage="approval")
            store.stage(fid, "approval", "running", 0, "Waiting for the product owner")
            tracer.update_run(status="awaiting_approval", current_step="Waiting for spec sign-off")
            if tracer.otel_root is not None:
                tracer.otel_root.set_attribute("engineeringpulse.status", "awaiting_approval")
                tracer.otel_root.end()
        else:
            _finish(fid, tracer, final)
    except TimeoutError:
        _fail(fid, tracer, "timed_out", f"Stopped after {limit / 60:.0f} min (run_timeout_s)")
    except asyncio.CancelledError:
        _fail(fid, tracer, "cancelled", "Cancelled from the screen")
    except Exception as exc:  # recorded on the run; the API keeps serving
        log.exception("factory run %s failed", fid)
        _fail(fid, tracer, "failed", f"{type(exc).__name__}: {exc}"[:2000])
    finally:
        done.set()
        with R._LOCK:
            R._ACTIVE.pop(ar_id, None)
            R._CANCELLED.discard(ar_id)


def _finish(fid: int, tracer: Tracer, final: dict[str, Any]) -> None:
    run = store.get(fid)
    assert run is not None
    art = store.artifacts(run)
    last = (art.get("rounds") or [{}])[-1]
    gate_ok = bool(final.get("gate_ok"))
    ci = run.ci_status or ("skipped" if not run.push else "")
    ok = gate_ok and ci in ("success", "none", "skipped")
    pr = art.get("pr", {})
    lines = [
        f"**{run.issue_key}: {run.issue_summary}**",
        f"- Pull request: {pr.get('url') or 'committed on ' + run.branch + ' (not pushed)'}"
        + (" (draft)" if pr.get("draft") else ""),
        f"- Tests: {last.get('tests', {}).get('summary', 'n/a')}",
        f"- Reviewer: {last.get('review', {}).get('verdict', 'n/a')} after "
        f"{len(art.get('rounds', []))} round(s)",
        f"- CI: {ci or 'n/a'}" + (f" after {run.ci_fixes} fix" if run.ci_fixes else ""),
        f"- Spec signed off by {run.approved_by}",
    ]
    if not gate_ok:
        lines.append("- Gates not met: " + "; ".join(last.get("gate", {}).get("reasons", [])))
    tracer.span("node", "factory", name="done", content={"gate_ok": gate_ok, "ci": ci})
    tracer.update_run(status="succeeded", result="\n".join(lines), goal_met=ok)
    store.update(fid, status="succeeded", stage="done")


def _fail(fid: int, tracer: Tracer, status: str, reason: str) -> None:
    run = store.get(fid)
    with dbmod.SessionLocal() as db:  # the watchdog may already have failed the agent run
        ar = db.get(AgentRun, run.agent_run_id) if run else None
        if ar is not None and ar.status == "failed" and ar.error:
            status, reason = "failed", ar.error
    if run is not None:
        st = store.artifacts(run).get("stages", {}).get(run.stage, {})
        if st.get("status") == "running":
            store.stage(fid, run.stage, "failed", tracer.now_ms(), reason[:200])
    tracer.span("node", "factory", name=status, status="error", content={"error": reason})
    tracer.update_run(status=status, error=reason)
    store.update(fid, status="cancelled" if status == "cancelled" else "failed", error=reason)

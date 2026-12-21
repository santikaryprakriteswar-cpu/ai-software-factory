"""Runs a mission: opens an MCP session to the EngineeringPulse MCP server, loads its tools into
LangChain, builds the LangGraph factory and executes it in a background thread."""

import asyncio
import logging
import os
import sys
import threading
import time
import traceback
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from sqlalchemy import select

from app import db as dbmod
from app import telemetry
from app.agents import llm as L
from app.agents.graph import build_graph
from app.agents.missions import Mission
from app.agents.providers import ModelPlan
from app.agents.tracing import Tracer
from app.config import REPO_ROOT
from app.insights import catalog
from app.models import AgentRun

MCP_SERVER = Path(REPO_ROOT) / "mcp-server" / "devpulse_server.py"
API_URL = os.environ.get("DEVPULSE_API", "http://127.0.0.1:8000")

# Tests swap this for in-process tools; production talks to the real MCP server over stdio.
log = logging.getLogger("devpulse.agents")

TOOLS_OVERRIDE: Callable[[], list[BaseTool]] | None = None


def mcp_config() -> dict[str, Any]:
    return {
        "devpulse": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(MCP_SERVER)],
            "env": {"DEVPULSE_API": API_URL, "PYTHONIOENCODING": "utf-8"},
        }
    }


# Runs in progress: run id -> (event loop, task), so the API can cancel them from its own thread.
_ACTIVE: dict[int, tuple[asyncio.AbstractEventLoop, asyncio.Task[Any]]] = {}
_CANCELLED: set[int] = set()
_LOCK = threading.Lock()


async def _with_tools(fn: Callable[[list[BaseTool]], Awaitable[dict]], tracer: Tracer) -> dict:
    if TOOLS_OVERRIDE is not None:
        return await fn(TOOLS_OVERRIDE())
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from langchain_mcp_adapters.tools import load_mcp_tools

    client = MultiServerMCPClient(mcp_config())
    stack = AsyncExitStack()
    tracer.step("Starting the EngineeringPulse MCP server")
    # One MCP session (one server process) for the whole run.
    session = await asyncio.wait_for(stack.enter_async_context(client.session("devpulse")), 60)
    try:
        tools = await load_mcp_tools(session)
        return await fn(tools)
    finally:
        # The result is already saved. Closing the MCP server process must not keep the run
        # (or this thread) alive: give it 15 s, then move on.
        try:
            await asyncio.wait_for(stack.aclose(), 15)
        except BaseException as exc:  # noqa: BLE001 - shutdown noise only
            log.warning("agent run %s: MCP server shutdown: %r", tracer.run_id, exc)


def _limits() -> dict[str, float]:
    cfg = catalog.load().get("agents", {})
    return {
        "run_timeout_s": float(cfg.get("run_timeout_s", 1200)),
        "call_timeout_s": float(cfg.get("call_timeout_s", 180)),
        "local_call_timeout_s": float(cfg.get("local_call_timeout_s", 600)),
        "tool_timeout_s": float(cfg.get("tool_timeout_s", 330)),
        "watchdog_grace_s": float(cfg.get("watchdog_grace_s", 60)),
    }


def _stacks(thread_id: int | None, loop: asyncio.AbstractEventLoop) -> str:
    """Where the run is stuck: the run thread's Python stack and every pending asyncio task."""
    out = []
    frame = sys._current_frames().get(thread_id) if thread_id else None
    if frame is not None:
        out.append("Run thread:\n" + "".join(traceback.format_stack(frame)))
    try:
        for t in list(asyncio.all_tasks(loop)):
            stack = t.get_stack(limit=8)
            where = " <- ".join(f"{f.f_code.co_name}:{f.f_lineno}" for f in reversed(stack))
            out.append(f"task {t.get_name()}: {where}")
    except RuntimeError:  # the set changed while we read it; diagnostics only
        pass
    return "\n".join(out)


def _watchdog(
    run_id: int,
    tracer: Tracer,
    loop: asyncio.AbstractEventLoop,
    task: asyncio.Task[Any],
    thread_id: int | None,
    done: threading.Event,
    local: bool,
    run_limit_s: float | None = None,
) -> None:
    """A plain thread that ends a run that has stopped moving, even if its event loop is
    blocked (then asyncio timeouts cannot fire). It logs where the run was stuck."""
    lim = _limits()
    call_s = lim["local_call_timeout_s" if local else "call_timeout_s"]
    grace = lim["watchdog_grace_s"]
    started = time.monotonic()
    while not done.wait(min(2.0, grace)):
        quiet = time.monotonic() - tracer.last_progress
        # A model call may be tried twice; a tool call once. Plus a grace period.
        allowed = (lim["tool_timeout_s"] if tracer.waiting_on == "tool" else 2 * call_s) + grace
        total = time.monotonic() - started
        if quiet < allowed and total < (run_limit_s or lim["run_timeout_s"]) + grace:
            continue
        what = f"no progress for {quiet:.0f} s" if quiet >= allowed else f"{total:.0f} s in total"
        reason = f"Stopped by the watchdog: {what}. Last step: {_step(run_id)}"
        log.error("agent run %s %s\n%s", run_id, reason, _stacks(thread_id, loop))
        tracer.update_run(status="failed", error=reason)
        loop.call_soon_threadsafe(task.cancel)
        return


async def _run(run_id: int, mission: Mission, models: ModelPlan, tracer: Tracer) -> None:
    async def go(tools: list[BaseTool]) -> dict:
        tracer.span(
            "node",
            "factory",
            name="mcp connected",
            target="devpulse-mcp",
            content={"tools": sorted(t.name for t in tools)},
        )
        graph = build_graph(mission, tools, tracer, models)
        final = await graph.ainvoke({"goal": mission.goal}, config={"recursion_limit": 60})
        # Save the result before the MCP session closes.
        tracer.update_run(status="succeeded", result=final.get("report", ""))
        return final

    await _with_tools(go, tracer)


async def execute(run_id: int, mission: Mission, models: ModelPlan) -> None:
    tracer = Tracer(run_id)
    tracer.provider = models.provider
    tracer.otel_root = telemetry.start_run_span(run_id, mission.id, models.provider, models.choice)
    tracer.update_run(status="running", current_step="Starting")
    tracer.span(
        "node",
        "factory",
        name="start",
        content={
            "goal": mission.goal,
            "agents": list(mission.agents),
            "provider": models.provider,
            "model_plan": models.label(),
            "models": {
                a: models.model_for(a) for a in ("supervisor", *mission.agents, "evaluator")
            },
            "limits": _limits(),
        },
    )
    limit = _limits()["run_timeout_s"]
    done = threading.Event()
    log.info(
        "agent run %s started: %s on %s (limit %.0f s)", run_id, mission.id, models.label(), limit
    )
    task = asyncio.ensure_future(_run(run_id, mission, models, tracer))
    loop = asyncio.get_running_loop()
    with _LOCK:
        _ACTIVE[run_id] = (loop, task)
    threading.Thread(
        target=_watchdog,
        args=(run_id, tracer, loop, task, threading.get_ident(), done, models.provider == "ollama"),
        name=f"agent-watchdog-{run_id}",
        daemon=True,
    ).start()
    try:
        await asyncio.wait_for(task, limit)
    except TimeoutError:
        reason = f"Stopped after {limit / 60:.0f} min (run_timeout_s). Last step: {_step(run_id)}"
        tracer.span("node", "factory", name="timeout", status="error", content={"error": reason})
        tracer.update_run(status="timed_out", error=reason)
    except asyncio.CancelledError:
        reason = f"Cancelled from the screen. Last step: {_step(run_id)}"
        tracer.span("node", "factory", name="cancelled", status="error", content={"error": reason})
        tracer.update_run(status="cancelled", error=reason)
    except Exception as exc:  # recorded on the run; the API keeps serving
        log.exception("agent run %s failed", run_id)
        tracer.span("node", "factory", name="error", status="error", content={"error": repr(exc)})
        tracer.update_run(status="failed", error=f"{type(exc).__name__}: {exc}"[:2000])
    finally:
        done.set()
        log.info("agent run %s finished: %s", run_id, _status(run_id))
        with _LOCK:
            _ACTIVE.pop(run_id, None)
            _CANCELLED.discard(run_id)


def _step(run_id: int) -> str:
    with dbmod.SessionLocal() as db:
        run = db.get(AgentRun, run_id)
        return (run.current_step if run else "") or "unknown"


def _status(run_id: int) -> str:
    with dbmod.SessionLocal() as db:
        run = db.get(AgentRun, run_id)
        return f"{run.status} {run.error[:300]}".strip() if run else "unknown"


def cancel(run_id: int) -> bool:
    """Ask a run in progress to stop. Returns False if it is not running in this process."""
    with _LOCK:
        entry = _ACTIVE.get(run_id)
        if entry is None:
            return False
        _CANCELLED.add(run_id)
        loop, task = entry
    loop.call_soon_threadsafe(task.cancel)
    return True


def fail_interrupted_runs() -> int:
    """At API startup: runs still queued/running belonged to a previous process and will never
    finish. Mark them failed with the reason instead of leaving them "running" forever."""
    with dbmod.SessionLocal() as db:
        runs = db.scalars(select(AgentRun).where(AgentRun.status.in_(("queued", "running")))).all()
        for r in runs:
            r.status = "failed"
            r.error = (
                "Interrupted: the API stopped or restarted while this run was in progress. "
                f"Last step: {r.current_step or 'unknown'}"
            )
            r.current_step = ""
            r.finished_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()
        return len(runs)


def create_run(mission: Mission, models: ModelPlan) -> int:
    with dbmod.SessionLocal() as db:
        run = AgentRun(
            mission=mission.id,
            title=mission.title,
            goal=mission.goal,
            status="queued",
            provider=L.provider_label(models),
            model_plan=models.choice,
        )
        db.add(run)
        db.commit()
        return run.id


def _thread_main(run_id: int, mission: Mission, models: ModelPlan) -> None:
    """One event loop per run, with its own thread pool so nothing else can starve it."""
    loop = asyncio.new_event_loop()
    pool = ThreadPoolExecutor(32, thread_name_prefix=f"agent-run-{run_id}")
    loop.set_default_executor(pool)
    try:
        loop.run_until_complete(execute(run_id, mission, models))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # never wait on a stuck worker
        loop.close()


def start(mission: Mission, models: ModelPlan, background: bool = True) -> int:
    L.check_ready(models)
    run_id = create_run(mission, models)
    if background:
        threading.Thread(
            target=_thread_main,
            args=(run_id, mission, models),
            name=f"agent-run-{run_id}",
            daemon=True,
        ).start()
    else:
        _thread_main(run_id, mission, models)
    return run_id

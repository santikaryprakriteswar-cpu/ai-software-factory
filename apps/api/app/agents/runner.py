"""Runs a mission: opens an MCP session to the DevPulse MCP server, loads its tools into
LangChain, builds the LangGraph factory and executes it in a background thread."""

import asyncio
import os
import sys
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

from app import db as dbmod
from app.agents import llm as L
from app.agents.graph import build_graph
from app.agents.missions import Mission
from app.agents.providers import ModelPlan
from app.agents.tracing import Tracer
from app.config import REPO_ROOT
from app.models import AgentRun

MCP_SERVER = Path(REPO_ROOT) / "mcp-server" / "devpulse_server.py"
API_URL = os.environ.get("DEVPULSE_API", "http://127.0.0.1:8000")

# Tests swap this for in-process tools; production talks to the real MCP server over stdio.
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


async def _with_tools(fn: Callable[[list[BaseTool]], Awaitable[dict]]) -> dict:
    if TOOLS_OVERRIDE is not None:
        return await fn(TOOLS_OVERRIDE())
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from langchain_mcp_adapters.tools import load_mcp_tools

    client = MultiServerMCPClient(mcp_config())
    # One MCP session (one server process) for the whole run.
    async with client.session("devpulse") as session:
        tools = await load_mcp_tools(session)
        return await fn(tools)


async def execute(run_id: int, mission: Mission, models: ModelPlan) -> None:
    tracer = Tracer(run_id)
    tracer.update_run(status="running")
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
        },
    )
    try:

        async def go(tools: list[BaseTool]) -> dict:
            tracer.span(
                "node",
                "factory",
                name="mcp connected",
                target="devpulse-mcp",
                content={"tools": sorted(t.name for t in tools)},
            )
            graph = build_graph(mission, tools, tracer, models)
            return await graph.ainvoke({"goal": mission.goal}, config={"recursion_limit": 60})

        final = await _with_tools(go)
        tracer.update_run(status="succeeded", result=final.get("report", ""))
    except Exception as exc:  # recorded on the run; the API keeps serving
        tracer.span("node", "factory", name="error", status="error", content={"error": repr(exc)})
        tracer.update_run(status="failed", error=f"{type(exc).__name__}: {exc}"[:2000])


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


def start(mission: Mission, models: ModelPlan, background: bool = True) -> int:
    L.check_ready(models)
    run_id = create_run(mission, models)
    if background:
        threading.Thread(
            target=lambda: asyncio.run(execute(run_id, mission, models)),
            name=f"agent-run-{run_id}",
            daemon=True,
        ).start()
    else:
        asyncio.run(execute(run_id, mission, models))
    return run_id

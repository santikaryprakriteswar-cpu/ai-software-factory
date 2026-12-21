"""Records every step of an agent run: LLM calls (model, tokens, cost, latency), MCP tool calls,
agent-to-agent messages and evaluations. LangChain callbacks capture LLM and tool events."""

import json
import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from app import db as dbmod
from app import telemetry
from app.insights import catalog
from app.models import AgentRun, AgentSpan
from app.observability import AGENT_COST, AGENT_RUNS, AGENT_TOKENS, AGENT_TOOL_CALLS

TERMINAL = ("succeeded", "failed", "timed_out", "cancelled")


log = logging.getLogger("devpulse.agents")


def price_table() -> dict[str, dict[str, float]]:
    return {p["model"]: p for p in catalog.load().get("agents", {}).get("prices", [])}


def cost_of(model: str, tokens_in: int, tokens_out: int, cache_read: int = 0) -> float:
    """USD for one call. Unpriced models (Ollama, running locally) cost $0."""
    table = price_table()
    p = table.get(model)
    if not p:  # dated or versioned ids such as gpt-6-luna-2026-11-01: longest priced prefix
        key = max((k for k in table if model.startswith(k)), key=len, default=None)
        p = table.get(key) if key else None
    if not p and "anthropic." in model:  # us.anthropic.claude-haiku-5-5: price by Claude family
        family = next((f for f in ("opus", "sonnet", "haiku") if f in model), None)
        p = next((v for k, v in table.items() if family and family in k), None)
    if not p:
        return 0.0
    fresh = max(tokens_in - cache_read, 0)
    return (
        fresh * p["input"] + cache_read * p.get("cache_read", p["input"]) + tokens_out * p["output"]
    ) / 1e6


def _clip(v: Any, n: int = 6000) -> Any:
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= n else s[:n] + f"… [{len(s) - n} more chars]"


class Tracer:
    """Thread-safe span writer for one run."""

    def __init__(self, run_id: int) -> None:
        self.run_id = run_id
        self.t0 = time.perf_counter()
        self.t0_ns = time.time_ns()
        self.otel_root: Any = None  # OpenTelemetry root span for the run (app.telemetry)
        self.provider = ""
        self.seq = 0
        self.iteration = 0
        self._lock = threading.Lock()
        # Read by the run's watchdog thread: when the run last moved, and what it waits on.
        self.last_progress = time.monotonic()
        self.waiting_on = "model"  # model | tool

    def now_ms(self) -> int:
        return int((time.perf_counter() - self.t0) * 1000)

    def span(self, kind: str, agent: str, **kw: Any) -> None:
        self.last_progress = time.monotonic()
        content = kw.pop("content", None)
        with self._lock:
            self.seq += 1
            seq = self.seq
        with dbmod.SessionLocal() as db:
            db.add(
                AgentSpan(
                    run_id=self.run_id,
                    seq=seq,
                    iteration=self.iteration,
                    kind=kind,
                    agent=agent,
                    content=_clip(content) if content is not None else "",
                    **kw,
                )
            )
            run = db.get(AgentRun, self.run_id)
            if run is not None:
                if kind == "llm":
                    run.llm_calls += 1
                    run.tokens_in += kw.get("tokens_in", 0)
                    run.tokens_out += kw.get("tokens_out", 0)
                    run.cost_usd += kw.get("cost_usd", 0.0)
                elif kind == "tool":
                    run.tool_calls += 1
                run.iterations = max(run.iterations, self.iteration)
            db.commit()
        self._log(kind, agent, kw, content)
        name_ = kw.get("name", "")
        if kind == "llm":
            prov = self.provider or "unknown"
            AGENT_TOKENS.labels(prov, name_, "input").inc(kw.get("tokens_in", 0))
            AGENT_TOKENS.labels(prov, name_, "output").inc(kw.get("tokens_out", 0))
            AGENT_COST.labels(prov, name_).inc(kw.get("cost_usd", 0.0))
        elif kind == "tool":
            AGENT_TOOL_CALLS.labels(agent, name_, kw.get("status", "ok")).inc()
        if kind in ("llm", "tool") and self.otel_root is not None:
            start = self.t0_ns + int(kw.get("started_ms", 0)) * 1_000_000
            end = start + int(kw.get("duration_ms", 0)) * 1_000_000
            name = kw.get("name", "")
            telemetry.child_span(
                self.otel_root,
                f"chat {name}" if kind == "llm" else f"execute_tool {name}",
                start,
                end,
                {
                    "gen_ai.operation.name": "chat" if kind == "llm" else "execute_tool",
                    "gen_ai.agent.name": agent,
                    "gen_ai.request.model": name if kind == "llm" else None,
                    "gen_ai.tool.name": name if kind == "tool" else None,
                    "gen_ai.usage.input_tokens": kw.get("tokens_in") if kind == "llm" else None,
                    "gen_ai.usage.output_tokens": kw.get("tokens_out") if kind == "llm" else None,
                    "engineeringpulse.cost_usd": kw.get("cost_usd") if kind == "llm" else None,
                    "server.address": kw.get("target") if kind == "tool" else None,
                },
                kw.get("status", "ok") == "error",
            )

    def _log(self, kind: str, agent: str, kw: dict[str, Any], content: Any) -> None:
        """One console line per step, so the API window shows what the run is doing."""
        if kind == "message":
            return
        name, status = kw.get("name", ""), kw.get("status", "ok")
        extra = ""
        if kind == "llm":
            extra = f" {kw.get('tokens_in', 0)} in / {kw.get('tokens_out', 0)} out tokens"
        if kind in ("llm", "tool"):
            extra += f" in {kw.get('duration_ms', 0) / 1000:.1f} s"
        line = f"agent run {self.run_id} cycle {self.iteration}: {kind} {agent} {name}{extra}"
        if status == "error":
            err = content.get("error") if isinstance(content, dict) else content
            log.warning("%s FAILED: %s", line, str(err)[:500])
        else:
            log.info(line)

    def message(self, frm: str, to: str, text: str, **extra: Any) -> None:
        self.span(
            "message",
            frm,
            target=to,
            name="handoff",
            content={"text": text, **extra},
            started_ms=self.now_ms(),
        )

    def update_run(self, **fields: Any) -> bool:
        """Update the run row. A finished run (any terminal status) is never reopened or
        overwritten, so a late timeout or cancel can't replace a result. Returns whether the
        update was applied."""
        with dbmod.SessionLocal() as db:
            run = db.get(AgentRun, self.run_id)
            if run is None or run.status in TERMINAL:
                return False
            for k, v in fields.items():
                setattr(run, k, v)
            if fields.get("status") in TERMINAL:
                run.finished_at = datetime.now(UTC).replace(tzinfo=None)
                run.current_step = ""
            db.commit()
        if fields.get("status") in TERMINAL:
            AGENT_RUNS.labels(fields["status"]).inc()
            telemetry.end_run_span(self.otel_root, fields["status"])
            self.otel_root = None
        return True

    def step(self, text: str) -> None:
        """The live "now: ..." line on the run (what the factory is waiting on right now)."""
        self.last_progress = time.monotonic()
        self.waiting_on = "tool" if "(MCP)" in text else "model"
        log.info("agent run %s: now %s", self.run_id, text)
        self.update_run(current_step=text[:200])


AGENT_NAMES = {
    "supervisor": "Supervisor",
    "developer": "Developer agent",
    "qa": "QA agent",
    "devops": "DevOps agent",
    "evaluator": "Evaluator",
    "factory": "Factory",
}


class TraceCallbacks(BaseCallbackHandler):
    """LangChain callback handler: one span per chat-model call and per MCP tool call."""

    # Run on the event loop, not in the loop's thread pool: a busy or starved pool must never
    # hold up a model call (DNS lookups for new connections also need that pool).
    run_inline = True

    def __init__(self, tracer: Tracer, agent: str) -> None:
        self.tracer = tracer
        self.agent = agent
        self._starts: dict[UUID, tuple[int, str, Any]] = {}

    # ---- LLM
    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):  # type: ignore[override]
        params = kwargs.get("invocation_params") or {}
        model = params.get("model") or params.get("model_name") or params.get("model_id") or ""
        prompt = [
            {
                "role": m.type,
                "content": _clip(m.content if isinstance(m.content, str) else str(m.content), 1500),
            }
            for m in (messages[0] if messages else [])
        ][-6:]
        self._starts[run_id] = (self.tracer.now_ms(), model, prompt)
        who = AGENT_NAMES.get(self.agent, self.agent)
        self.tracer.step(f"{who} waiting for {model or 'the model'}")

    def on_llm_end(self, response: LLMResult, *, run_id, **kwargs):  # type: ignore[override]
        start, model, prompt = self._starts.pop(run_id, (self.tracer.now_ms(), "", None))
        gen = (
            response.generations[0][0] if response.generations and response.generations[0] else None
        )
        msg = getattr(gen, "message", None)
        usage = getattr(msg, "usage_metadata", None) or {}
        tin, tout = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
        cache_read = int((usage.get("input_token_details") or {}).get("cache_read", 0) or 0)
        model = (getattr(msg, "response_metadata", {}) or {}).get("model_name") or model
        tool_calls = [
            {"name": tc["name"], "args": tc["args"]}
            for tc in (getattr(msg, "tool_calls", None) or [])
        ]
        text = (
            msg.content
            if msg is not None and isinstance(msg.content, str)
            else (
                "".join(b.get("text", "") for b in msg.content if isinstance(b, dict))
                if msg is not None
                else ""
            )
        )
        self.tracer.span(
            "llm",
            self.agent,
            name=model,
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=cost_of(model, tin, tout, cache_read),
            started_ms=start,
            duration_ms=self.tracer.now_ms() - start,
            content={
                "prompt_tail": prompt,
                "output": _clip(text, 3000),
                "tool_calls": tool_calls,
                "cache_read_tokens": cache_read,
                "stop_reason": (getattr(msg, "response_metadata", {}) or {}).get("stop_reason"),
            },
        )

    def on_llm_error(self, error, *, run_id, **kwargs):  # type: ignore[override]
        start, model, _ = self._starts.pop(run_id, (self.tracer.now_ms(), "", None))
        self.tracer.span(
            "llm",
            self.agent,
            name=model,
            status="error",
            started_ms=start,
            duration_ms=self.tracer.now_ms() - start,
            content={"error": str(error)},
        )

"""Records every step of an agent run: LLM calls (model, tokens, cost, latency), MCP tool calls,
agent-to-agent messages and evaluations. LangChain callbacks capture LLM and tool events."""

import json
import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from app import db as dbmod
from app.insights import catalog
from app.models import AgentRun, AgentSpan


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
        self.seq = 0
        self.iteration = 0
        self._lock = threading.Lock()

    def now_ms(self) -> int:
        return int((time.perf_counter() - self.t0) * 1000)

    def span(self, kind: str, agent: str, **kw: Any) -> None:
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

    def message(self, frm: str, to: str, text: str, **extra: Any) -> None:
        self.span(
            "message",
            frm,
            target=to,
            name="handoff",
            content={"text": text, **extra},
            started_ms=self.now_ms(),
        )

    def update_run(self, **fields: Any) -> None:
        with dbmod.SessionLocal() as db:
            run = db.get(AgentRun, self.run_id)
            if run is None:
                return
            for k, v in fields.items():
                setattr(run, k, v)
            if fields.get("status") in ("succeeded", "failed"):
                run.finished_at = datetime.now(UTC).replace(tzinfo=None)
            db.commit()


class TraceCallbacks(BaseCallbackHandler):
    """LangChain callback handler: one span per chat-model call and per MCP tool call."""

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

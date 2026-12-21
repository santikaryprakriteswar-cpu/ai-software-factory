"""The LangGraph software factory.

    START -> supervisor --(Send, in parallel)--> developer / qa / devops --> evaluator
                ^                                                              |
                |----------- goal not met: reason again with feedback ---------|
                                                                               v
                                                         goal met / budget spent -> report -> END

* supervisor (reason): plans and delegates with structured output.
* specialists (act): ReAct loops over MCP tools from the EngineeringPulse MCP server
  (least privilege).
* evaluator (eval): LLM-as-judge against the mission rubric; decides whether the goal is met.
"""

import asyncio
import json
import logging
import operator
import time
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

from app.agents import llm as L
from app.agents.missions import AGENT_ROLES, AGENT_TOOLS, Mission
from app.agents.providers import ModelPlan
from app.agents.tracing import AGENT_NAMES, TraceCallbacks, Tracer
from app.insights import catalog

log = logging.getLogger("devpulse.agents")

Specialist = Literal["developer", "qa", "devops"]


# ------------------------------------------------------------------ structured outputs
class Assignment(BaseModel):
    agent: Specialist
    instruction: str = Field(
        description="Concrete task for this agent, with what to check and return"
    )


class Plan(BaseModel):
    reasoning: str = Field(
        description="Short reasoning: what is known, what is missing, why these tasks"
    )
    assignments: list[Assignment] = Field(description="1 to 3 tasks for specialist agents")


class CriterionScore(BaseModel):
    criterion: str
    score: float = Field(ge=0, le=1)
    reason: str


class Evaluation(BaseModel):
    scores: list[CriterionScore]
    goal_met: bool
    feedback: str = Field(
        description="What is missing or wrong, as instructions for the next cycle"
    )


class FinalReport(BaseModel):
    summary: str = Field(description="Final answer for the human, in Markdown, with evidence")
    next_steps: list[str]


# ------------------------------------------------------------------ state
class Work(TypedDict):
    agent: str
    iteration: int
    instruction: str
    output: str


class FactoryState(TypedDict, total=False):
    goal: str
    iteration: int
    plan: list[dict]
    work: Annotated[list[Work], operator.add]
    evaluations: Annotated[list[dict], operator.add]
    done: bool
    report: str


class AgentTask(TypedDict):
    agent: str
    instruction: str
    iteration: int
    goal: str
    history: str


def _structured(model: BaseChatModel, schema: type[BaseModel], native: bool = True) -> Any:
    """Structured output for the planner, judge and report.

    Native JSON-schema outputs where the model has them (Claude on the Anthropic API and Bedrock,
    OpenAI, Ollama). Forced tool_choice is rejected by the Claude 5.5 models, so json_schema is
    used rather than function calling. Models without native structured outputs (some Bedrock
    families) get the schema in the prompt and their reply is parsed and validated.
    """
    if not native:
        return _JsonByPrompt(model, schema)
    if type(model).__name__ in ("ChatAnthropic", "ChatBedrockConverse", "ChatOpenAI", "ChatOllama"):
        return model.with_structured_output(schema, method="json_schema")
    return model.with_structured_output(schema)


class _JsonByPrompt:
    """Asks for JSON matching the schema, validates it, and retries once with the error."""

    def __init__(self, model: BaseChatModel, schema: type[BaseModel]) -> None:
        self.model, self.schema = model, schema

    async def ainvoke(self, messages: list[BaseMessage], config: RunnableConfig | None = None):  # type: ignore[no-untyped-def]
        ask = (
            "\n\nReply with only one JSON object, no prose and no code fences, that matches this "
            f"JSON Schema:\n{json.dumps(self.schema.model_json_schema())}"
        )
        msgs = list(messages[:-1]) + [HumanMessage(_text(messages[-1]) + ask)]
        error = ""
        for _ in range(2):
            reply = await self.model.ainvoke(msgs, config=config)
            raw = _text(reply)
            start, end = raw.find("{"), raw.rfind("}")
            try:
                return self.schema.model_validate_json(raw[start : end + 1])
            except ValueError as exc:
                error = str(exc)[:500]
                retry = HumanMessage(f"That was not valid: {error}. Try again." + ask)
                msgs = [*msgs, reply, retry]
        raise ValueError(f"model did not return valid {self.schema.__name__} JSON: {error}")


class RunLimitError(RuntimeError):
    """A hard limit was hit (a model call took too long). The run fails with this reason."""


async def _limit(make: Any, seconds: float, what: str) -> Any:
    """Run one model call with a time limit. A call that times out is retried once on a fresh
    connection (a stalled connection is the usual cause); a second timeout fails the run."""
    for attempt in (1, 2):
        try:
            return await asyncio.wait_for(make(), seconds)
        except TimeoutError as exc:
            log.warning("%s timed out after %g s (attempt %s of 2)", what, seconds, attempt)
            if attempt == 2:
                raise RunLimitError(
                    f"{what} took longer than {seconds:g} s twice (call_timeout_s)"
                ) from exc
    raise AssertionError("unreachable")


def _text(msg: BaseMessage) -> str:
    if isinstance(msg.content, str):
        return msg.content
    return "".join(b.get("text", "") for b in msg.content if isinstance(b, dict))


def _history(work: list[Work], evaluations: list[dict]) -> str:
    parts = []
    for w in work:
        parts.append(
            f"### Iteration {w['iteration']} · {w['agent']}\n"
            f"Task: {w['instruction']}\n\n{w['output']}"
        )
    for e in evaluations:
        parts.append(
            f"### Evaluation after iteration {e['iteration']}: score {e['score']:.2f}, "
            f"goal met: {e['goal_met']}\nFeedback: {e['feedback']}"
        )
    return "\n\n".join(parts) or "(nothing yet)"


def build_graph(mission: Mission, tools: list[BaseTool], tracer: Tracer, models: ModelPlan):
    cfg = catalog.load().get("agents", {})
    max_iter = int(cfg.get("max_iterations", 3))
    threshold = float(cfg.get("eval_threshold", 0.8))
    max_steps = int(cfg.get("max_tool_steps", 8))
    local = models.provider == "ollama"
    call_s = float(
        cfg.get("local_call_timeout_s" if local else "call_timeout_s", 600 if local else 180)
    )
    tool_s = float(cfg.get("tool_timeout_s", 330))
    by_name = {t.name: t for t in tools}
    rubric = "\n".join(f"{i + 1}. {r}" for i, r in enumerate(mission.rubric))
    roster = "\n".join(f"- {a}: {AGENT_ROLES[a]}" for a in mission.agents)

    def run_cfg(agent: str) -> RunnableConfig:
        return {"callbacks": [TraceCallbacks(tracer, agent)], "metadata": {"agent": agent}}

    # ---------------------------------------------------------------- supervisor (reason)
    async def supervisor(state: FactoryState) -> dict:
        it = state.get("iteration", 0) + 1
        tracer.iteration = it
        t0 = tracer.now_ms()
        prompt = [
            SystemMessage(
                "You are the supervisor of an AI software factory at Cirventis (B2B medical-order "
                "marketplace) and HelixVM (B2C virtual care). You reason about the goal, then "
                f"delegate concrete tasks to these specialist agents:\n{roster}\n"
                "Specialists use MCP tools against the live platform and repository. Assign only "
                "the work still missing. Each instruction must say what evidence to return."
            ),
            HumanMessage(
                f"Goal:\n{state['goal']}\n\nEvaluation rubric:\n{rubric}\n\n"
                f"This is cycle {it} of at most {max_iter}.\n\nWork so far:\n"
                f"{_history(state.get('work', []), state.get('evaluations', []))}"
            ),
        ]
        planner = _structured(L.chat_model("supervisor", models), Plan, models.structured())
        plan: Plan = await _limit(
            lambda: planner.ainvoke(prompt, config=run_cfg("supervisor")),
            call_s,
            "Supervisor model call",
        )
        assignments = [a for a in plan.assignments if a.agent in mission.agents][:3] or [
            Assignment(agent=mission.agents[0], instruction=state["goal"])  # type: ignore[arg-type]
        ]
        tracer.span(
            "node",
            "supervisor",
            name="reason",
            started_ms=t0,
            duration_ms=tracer.now_ms() - t0,
            content={
                "reasoning": plan.reasoning,
                "assignments": [a.model_dump() for a in assignments],
            },
        )
        for a in assignments:
            tracer.message("supervisor", a.agent, a.instruction)
        return {"iteration": it, "plan": [a.model_dump() for a in assignments]}

    def fan_out(state: FactoryState) -> list[Send]:
        hist = _history(state.get("work", []), state.get("evaluations", []))
        return [
            Send(
                a["agent"],
                AgentTask(
                    agent=a["agent"],
                    instruction=a["instruction"],
                    iteration=state["iteration"],
                    goal=state["goal"],
                    history=hist,
                ),
            )
            for a in state["plan"]
        ]

    # ---------------------------------------------------------------- specialists (act)
    def specialist(name: str):
        allowed = [by_name[t] for t in AGENT_TOOLS[name] if t in by_name]

        async def act(task: AgentTask) -> dict:
            t0 = tracer.now_ms()
            model = L.chat_model(name, models).bind_tools(allowed)
            msgs: list[BaseMessage] = [
                SystemMessage(
                    f"You are the {name} agent in the Cirventis software factory. "
                    f"{AGENT_ROLES[name]} Use the tools to gather real evidence before you answer; "
                    "never invent numbers, file contents or test results. You cannot edit files: "
                    "propose patches and tests as code blocks. Finish with a concise report for "
                    "the supervisor that cites the tool evidence."
                ),
                HumanMessage(
                    f"Mission goal:\n{task['goal']}\n\nYour task from the supervisor:\n"
                    f"{task['instruction']}\n\nContext from earlier cycles:\n{task['history']}"
                ),
            ]
            final = ""
            for _ in range(max_steps):
                ai: AIMessage = await _limit(
                    lambda: model.ainvoke(msgs, config=run_cfg(name)), call_s, f"{name} model call"
                )
                msgs.append(ai)
                if not ai.tool_calls:
                    final = _text(ai)
                    break
                for call in ai.tool_calls:
                    tool = by_name.get(call["name"])
                    s0 = time.perf_counter()
                    start_ms = tracer.now_ms()
                    status = "ok"
                    try:
                        if tool is None or tool not in allowed:
                            raise PermissionError(f"tool {call['name']} is not allowed for {name}")
                        tracer.step(f"{AGENT_NAMES[name]} calling {call['name']} (MCP)")
                        try:
                            result = await asyncio.wait_for(tool.ainvoke(call["args"]), tool_s)
                        except TimeoutError as exc:
                            raise TimeoutError(
                                f"{call['name']} took longer than {tool_s:g} s (tool_timeout_s)"
                            ) from exc
                    except Exception as exc:  # the agent sees the error and can recover
                        result, status = f"ERROR: {exc}", "error"
                    text = result if isinstance(result, str) else json.dumps(result, default=str)
                    if isinstance(result, list):  # MCP content blocks
                        text = "\n".join(
                            b.get("text", json.dumps(b)) if isinstance(b, dict) else str(b)
                            for b in result
                        )
                    tracer.span(
                        "tool",
                        name,
                        target="devpulse-mcp",
                        name=call["name"],
                        status=status,
                        started_ms=start_ms,
                        duration_ms=int((time.perf_counter() - s0) * 1000),
                        content={"args": call["args"], "result": text[:4000]},
                    )
                    msgs.append(ToolMessage(content=text[:12000], tool_call_id=call["id"]))
            else:
                final = (
                    _text(msgs[-1]) or "Stopped: tool-step budget reached before a final answer."
                )
            tracer.span(
                "node",
                name,
                name="act",
                started_ms=t0,
                duration_ms=tracer.now_ms() - t0,
                content={"instruction": task["instruction"], "report": final[:4000]},
            )
            tracer.message(name, "supervisor", final[:1500])
            return {
                "work": [
                    Work(
                        agent=name,
                        iteration=task["iteration"],
                        instruction=task["instruction"],
                        output=final,
                    )
                ]
            }

        return act

    # ---------------------------------------------------------------- evaluator (eval)
    async def evaluator(state: FactoryState) -> dict:
        t0 = tracer.now_ms()
        it = state["iteration"]
        judge = _structured(L.chat_model("evaluator", models), Evaluation, models.structured())
        ev: Evaluation = await _limit(
            lambda: judge.ainvoke(
                [
                    SystemMessage(
                        "You are a strict evaluator (LLM-as-judge). Score each rubric criterion "
                        "from 0 to 1 using only the evidence in the agents' reports; claims "
                        "without tool evidence score low. goal_met is true only if every "
                        "criterion is satisfied."
                    ),
                    HumanMessage(
                        f"Goal:\n{state['goal']}\n\nRubric:\n{rubric}\n\nAgent reports:\n"
                        f"{_history(state.get('work', []), [])}"
                    ),
                ],
                config=run_cfg("evaluator"),
            ),
            call_s,
            "Evaluator model call",
        )
        score = sum(s.score for s in ev.scores) / max(len(ev.scores), 1)
        lowest = min((s.score for s in ev.scores), default=0.0)
        # Deterministic pass rule: average at or above the threshold and no criterion clearly
        # failing. The judge's own goal_met flag can also pass a run, never fail one that meets
        # the rule (small judges often say "not met" at 0.9).
        met = score >= threshold and (ev.goal_met or lowest >= 0.6)
        done = met or it >= max_iter
        tracer.span(
            "eval",
            "evaluator",
            name=f"score {score:.2f}",
            status="pass" if met else "retry",
            started_ms=t0,
            duration_ms=tracer.now_ms() - t0,
            content={
                "scores": [s.model_dump() for s in ev.scores],
                "score": score,
                "goal_met": met,
                "feedback": ev.feedback,
                "threshold": threshold,
            },
        )
        tracer.message(
            "evaluator",
            "supervisor",
            "Goal met." if met else f"Not yet ({score:.2f} < {threshold}). {ev.feedback}",
        )
        tracer.update_run(eval_score=round(score, 3), goal_met=met)
        return {
            "evaluations": [
                {"iteration": it, "score": score, "goal_met": met, "feedback": ev.feedback}
            ],
            "done": done,
        }

    def after_eval(state: FactoryState) -> str:
        return "report" if state.get("done") else "supervisor"

    # ---------------------------------------------------------------- final report
    async def report(state: FactoryState) -> dict:
        t0 = tracer.now_ms()
        tracer.step("Supervisor writing the final answer")
        writer = _structured(L.chat_model("supervisor", models), FinalReport, models.structured())
        history = _history(state.get("work", []), state.get("evaluations", []))
        try:
            final: FinalReport = await _limit(
                lambda: writer.ainvoke(
                    [
                        SystemMessage(
                            "You are the supervisor. Write the final answer for the human "
                            "engineering leader: lead with the outcome, cite evidence, be concise."
                        ),
                        HumanMessage(
                            f"Goal:\n{state['goal']}\n\nAll work and evaluations:\n{history}"
                        ),
                    ],
                    config=run_cfg("supervisor"),
                ),
                call_s,
                "Final answer model call",
            )
            text = (
                final.summary
                + "\n\n**Next steps**\n"
                + "\n".join(f"- {s}" for s in final.next_steps)
            )
        except Exception as exc:  # noqa: BLE001 - the work is done; never lose it here
            # The evaluation already decided the outcome. If the write-up call fails, the
            # answer is assembled from the agents' own reports instead of failing the run.
            log.warning("final answer call failed, using the agents' reports: %r", exc)
            last = state.get("evaluations", [{}])[-1] if state.get("evaluations") else {}
            reports = [w for w in state.get("work", []) if w["iteration"] == state["iteration"]]
            text = (
                f"**Outcome:** evaluator score {last.get('score', 0):.2f}, goal "
                f"{'met' if last.get('goal_met') else 'not met'}.\n\n"
                + "\n\n".join(f"**{w['agent']}**\n\n{w['output']}" for w in reports)
                + f"\n\n_The supervisor's write-up call failed ({type(exc).__name__}); "
                "these are the agents' own reports._"
            )
        tracer.span(
            "node",
            "supervisor",
            name="report",
            started_ms=t0,
            duration_ms=tracer.now_ms() - t0,
            content={"report": text},
        )
        return {"report": text}

    g = StateGraph(FactoryState)
    g.add_node("supervisor", supervisor)
    for name in ("developer", "qa", "devops"):
        g.add_node(name, specialist(name))
        g.add_edge(name, "evaluator")
    g.add_node("evaluator", evaluator)
    g.add_node("report", report)
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", fan_out, ["developer", "qa", "devops"])
    g.add_conditional_edges("evaluator", after_eval, ["supervisor", "report"])
    g.add_edge("report", END)
    return g.compile()

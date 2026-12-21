"""The software factory as two LangGraph graphs with a human sign-off between them.

  Phase 1   intake (Jira) -> requirements agent -> [awaiting approval]
  Phase 2   architecture -> development -> testing -> review --(changes, max N)--> development
                                                         |
                                                         v
            pull request -> CI --(red, max 1)--> CI fix -> CI ... -> Jira update -> END

The two phases are separate graphs so the run survives an API restart while it waits for the
human: the approved spec is in the database, not in a paused process.
"""

import ast
import asyncio
import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from app.agents import llm as L
from app.agents.graph import _limit, _structured, _text
from app.agents.providers import ModelPlan
from app.agents.tracing import TraceCallbacks, Tracer
from app.config import REPO_ROOT, get_settings
from app.factory import github as GH
from app.factory import jira as JI
from app.factory import store
from app.factory.agents import (
    FACTORY_NAMES,
    FACTORY_ROLES,
    FACTORY_TOOLS,
    Design,
    PrText,
    Review,
    Spec,
)
from app.factory.workspace import Workspace
from app.insights import catalog

COMPANY = (
    "You work in the software factory of Cirventis (B2B medical-order marketplace) and HelixVM "
    "(B2C virtual care). The code base is a FastAPI + SQLAlchemy API in apps/api and a React "
    "web app in apps/web. Patient data is synthetic. Regulated context (GxP): every "
    "requirement must be testable and traceable."
)


def cfg() -> dict[str, Any]:
    c = catalog.load().get("factory", {})
    return {
        "max_review_rounds": int(c.get("max_review_rounds", 2)),
        "max_ci_fixes": int(c.get("max_ci_fixes", 1)),
        "max_tool_steps": int(c.get("max_tool_steps", 30)),
        "run_timeout_s": float(c.get("run_timeout_s", 3600)),
        "ci_timeout_s": float(c.get("ci_timeout_s", 1500)),
        "ci_poll_s": float(c.get("ci_poll_s", 20)),
        "ci_no_checks_s": float(c.get("ci_no_checks_s", 180)),
        "jira_review_status": list(c.get("jira_review_status", ["In Review", "Review"])),
        "draft_when_gate_fails": bool(c.get("draft_when_gate_fails", True)),
    }


def _call_s(models: ModelPlan) -> float:
    a = catalog.load().get("agents", {})
    local = models.provider == "ollama"
    return float(
        a.get("local_call_timeout_s" if local else "call_timeout_s", 600 if local else 180)
    )


class Ctx:
    """What every node needs: the run, its tracer, models and (phase 2) the worktree."""

    def __init__(
        self, run_id: int, tracer: Tracer, models: ModelPlan, ws: Workspace | None = None
    ) -> None:
        self.run_id, self.tracer, self.models, self.ws = run_id, tracer, models, ws
        self.call_s = _call_s(models)
        self.c = cfg()

    def run_cfg(self, agent: str) -> RunnableConfig:
        return {"callbacks": [TraceCallbacks(self.tracer, agent)], "metadata": {"agent": agent}}

    def art(self) -> dict[str, Any]:
        run = store.get(self.run_id)
        return store.artifacts(run) if run else {}

    def begin(self, stage: str, note: str = "") -> int:
        store.stage(self.run_id, stage, "running", self.tracer.now_ms(), note)
        return self.tracer.now_ms()

    def end(self, stage: str, status: str = "done", note: str = "") -> None:
        store.stage(self.run_id, stage, status, self.tracer.now_ms(), note)

    async def structured(self, agent: str, schema: type[BaseModel], system: str, human: str) -> Any:
        self.tracer.step(f"{FACTORY_NAMES[agent]} waiting for {self.models.model_for(agent)}")
        model = _structured(L.chat_model(agent, self.models), schema, self.models.structured())
        msgs = [SystemMessage(f"{COMPANY}\n\n{system}"), HumanMessage(human)]
        return await _limit(
            lambda: model.ainvoke(msgs, config=self.run_cfg(agent)),
            self.call_s,
            f"{FACTORY_NAMES[agent]} model call",
        )

    async def react(self, agent: str, system: str, task: str) -> str:
        """A ReAct loop over the agent's worktree tools. Returns the agent's final report."""
        assert self.ws is not None
        tools = self.ws.tools(FACTORY_TOOLS[agent])
        by_name: dict[str, BaseTool] = {t.name: t for t in tools}
        model = L.chat_model(agent, self.models).bind_tools(tools)
        msgs: list[BaseMessage] = [
            SystemMessage(f"{COMPANY}\n\n{FACTORY_ROLES[agent]}\n\n{system}"),
            HumanMessage(task),
        ]
        for _ in range(self.c["max_tool_steps"]):
            ai: AIMessage = await _limit(
                lambda: model.ainvoke(msgs, config=self.run_cfg(agent)),
                self.call_s,
                f"{FACTORY_NAMES[agent]} model call",
            )
            msgs.append(ai)
            if not ai.tool_calls:
                return _text(ai)
            for call in ai.tool_calls:
                tool = by_name.get(call["name"])
                s0, start_ms, status = time.perf_counter(), self.tracer.now_ms(), "ok"
                self.tracer.step(f"{FACTORY_NAMES[agent]} running {call['name']}")
                self.tracer.waiting_on = "tool"
                if tool is None:
                    text, status = f"ERROR: {call['name']} is not allowed for {agent}", "error"
                else:
                    # File and test tools block (pytest, mypy): run them off the event loop.
                    text = str(await blocking(self.tracer, tool.invoke, call["args"]))
                    status = "error" if text.startswith("ERROR:") else "ok"
                self.tracer.span(
                    "tool",
                    agent,
                    target="worktree",
                    name=call["name"],
                    status=status,
                    started_ms=start_ms,
                    duration_ms=int((time.perf_counter() - s0) * 1000),
                    content={"args": _short_args(call["args"]), "result": text[:4000]},
                )
                msgs.append(ToolMessage(content=text[:15000], tool_call_id=call["id"]))
        return _text(msgs[-1]) or "Stopped: tool-step budget reached before a final report."


async def blocking(tracer: Tracer, fn: Callable[..., Any], *args: Any) -> Any:
    """Run a blocking call (pytest, mypy, git, HTTP) in a thread. Long test runs have their own
    time limits, so they keep the run's watchdog fed while they work."""
    fut = asyncio.ensure_future(asyncio.to_thread(fn, *args))
    while True:
        done, _ = await asyncio.wait({fut}, timeout=30)
        if done:
            return fut.result()
        tracer.last_progress = time.monotonic()


def _short_args(args: dict[str, Any]) -> dict[str, Any]:
    return {
        k: (v if not isinstance(v, str) or len(v) < 600 else v[:600] + "…") for k, v in args.items()
    }


# ================================================================== phase 1: intake + spec
class SpecState(TypedDict, total=False):
    notes: str


def build_spec_graph(ctx: Ctx, key: str) -> Any:
    async def intake(state: SpecState) -> dict:
        ctx.begin("intake", f"Reading {key} from Jira")
        ctx.tracer.step(f"Reading {key} from Jira")
        t0 = ctx.tracer.now_ms()
        story = await blocking(ctx.tracer, JI.client().issue, key)
        ctx.tracer.span(
            "tool",
            "requirements",
            target="jira",
            name="get_issue",
            started_ms=t0,
            duration_ms=ctx.tracer.now_ms() - t0,
            content={"key": key, "result": story},
        )
        store.update(
            ctx.run_id,
            issue_summary=story["summary"][:300],
            issue_url=story.get("url", ""),
            art={"story": story},
        )
        ctx.end("intake", note=f"{story['type']} · {story['status']}")
        return {}

    async def requirements(state: SpecState) -> dict:
        ctx.begin("requirements")
        story = ctx.art()["story"]
        notes = state.get("notes", "")
        prev = ctx.art().get("spec")
        human = (
            f"Jira {story['key']} ({story['type']}): {story['summary']}\n\n"
            f"Description:\n{story['description'] or '(empty)'}"
        )
        if notes and prev:
            human += (
                f"\n\nYour previous spec:\n{json.dumps(prev, indent=1)}\n\n"
                f"The product owner sent it back with these notes:\n{notes}"
            )
        spec: Spec = await ctx.structured(
            "requirements",
            Spec,
            "You are the requirements agent. Turn the story into a precise, testable spec: "
            "Given/When/Then scenarios numbered AC-1, AC-2, ... Cover the happy path, every "
            "rule in the acceptance criteria and the main error cases (status codes). Put UI "
            "work in its own scenario. Do not invent requirements the story does not imply: "
            "list them as open questions instead. For a Bug: write the scenarios as the "
            "EXPECTED behaviour (from expected vs actual), one scenario per defect case, plus "
            "scenarios that guard the behaviour that must not change.",
            human,
        )
        ctx.tracer.span("node", "requirements", name="spec", content=spec.model_dump())
        ctx.tracer.message(
            "requirements",
            "human",
            f"Spec ready: {len(spec.scenarios)} scenarios, risk {spec.risk}. Waiting for sign-off.",
        )
        hist = ctx.art().get("spec_history", [])
        if prev and notes:
            hist.append({"spec": prev, "notes": notes})
        store.update(ctx.run_id, art={"spec": spec.model_dump(), "spec_history": hist})
        ctx.end("requirements", note=f"{len(spec.scenarios)} scenarios")
        return {}

    g = StateGraph(SpecState)
    g.add_node("intake", intake)
    g.add_node("requirements", requirements)
    g.add_edge(START, "intake")
    g.add_edge("intake", "requirements")
    g.add_edge("requirements", END)
    return g.compile()


# ================================================================== phase 2: build -> PR
class BuildState(TypedDict, total=False):
    round: int
    feedback: str  # review findings or a CI failure for the coding agent
    gate_ok: bool
    ci_fixes: int
    ci_state: str


def _spec_text(spec: dict[str, Any]) -> str:
    lines = [spec["user_story"], ""]
    for s in spec["scenarios"]:
        lines.append(
            f"{s['id']} {s['title']}: GIVEN {s['given']} WHEN {s['when']} THEN {s['then']}"
        )
    if spec.get("out_of_scope"):
        lines.append("Out of scope: " + "; ".join(spec["out_of_scope"]))
    return "\n".join(lines)


def _design_text(d: dict[str, Any]) -> str:
    files = "\n".join(f"- {f['path']}: {f['change']}" for f in d["files"])
    tests = "\n".join(
        f"- {t['scenario_id']}: {t['test_name']} in {t['file']}" for t in d["test_plan"]
    )
    return (
        f"{d['summary']}\n\nFiles:\n{files}\n\nAPI contract:\n{d['api_contract']}\n\n"
        f"Data changes: {d['data_changes']}\n\nTest plan:\n{tests}"
    )


AC_RX = re.compile(r"\bAC[-_ ]?(\d+)\b", re.I)


def traceability(ws: Workspace, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Which test covers which scenario, read from the test code the branch adds or changes
    (a test names its scenario as 'AC-n' in its docstring or name). Not the model's word."""
    found: dict[str, list[str]] = {s["id"].upper(): [] for s in spec["scenarios"]}
    for rel in ws.changed_files():
        if not (rel.endswith(".py") and "/tests/" in f"/{rel}"):
            continue
        p = ws.path / rel
        if not p.exists():
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
                "test"
            ):
                text = f"{node.name} {ast.get_docstring(node) or ''}"
                for n in {m.group(1) for m in AC_RX.finditer(text)}:
                    key = f"AC-{int(n)}"
                    if key in found:
                        found[key].append(f"{rel}::{node.name}")
    return [
        {"scenario": s["id"], "title": s["title"], "tests": found.get(s["id"].upper(), [])}
        for s in spec["scenarios"]
    ]


def gate(
    tests: dict, lint: dict, trace: list[dict], review: dict, repro: dict | None = None
) -> tuple[bool, list[str]]:
    reasons = []
    if repro is not None and not repro.get("reproduced"):
        reasons.append("bug not reproduced: no regression test failed before the fix")
    if tests.get("exit_code") != 0 or tests.get("failed") or tests.get("errors"):
        reasons.append(f"tests not green: {tests.get('summary') or tests.get('exit_code')}")
    if not lint.get("ok"):
        bad = [k for k in ("ruff", "format", "mypy") if lint.get(k) != "ok"]
        reasons.append("lint/type checks failing: " + ", ".join(bad))
    missing = [t["scenario"] for t in trace if not t["tests"]]
    if missing:
        reasons.append("scenarios without a test: " + ", ".join(missing))
    if review.get("verdict") != "approve":
        reasons.append("reviewer requested changes")
    serious = [f for f in review.get("findings", []) if f["severity"] in ("blocker", "major")]
    if serious:
        reasons.append(f"{len(serious)} blocker/major review finding(s)")
    return not reasons, reasons


def pr_body(
    run: Any,
    art: dict[str, Any],
    text: PrText,
    gate_ok: bool,
    reasons: list[str],
    agents_used: dict[str, str],
) -> str:
    story, spec = art["story"], art["spec"]
    last = art["rounds"][-1]

    def cell(tests: list[str]) -> str:
        names = [f"`{x.split('::')[-1]}`" for x in tests]
        return "<br>".join(names) or "**missing**"

    rows = "\n".join(
        f"| {t['scenario']} | {t['title']} | {cell(t['tests'])} |" for t in last["traceability"]
    )
    tests, lint, review = last["tests"], last["lint"], last["review"]

    def ok(k: str) -> str:
        return "ok" if lint.get(k) == "ok" else "failing"

    findings = (
        "\n".join(
            f"- **{f['severity']}** `{f['file']}`: {f['comment']}" for f in review["findings"]
        )
        or "- None"
    )
    if gate_ok:
        status = "All factory gates passed."
    else:
        status = "**Draft: the factory gates did not all pass.** " + "; ".join(reasons)
    models = "\n".join(f"| {FACTORY_NAMES[a]} | `{m}` |" for a, m in agents_used.items())
    counts = (
        f"{tests.get('passed', 0)} passed, {tests.get('failed', 0)} failed, "
        f"{tests.get('errors', 0)} errors, {tests.get('skipped', 0)} skipped"
    )
    signed = f"**{run.approved_by or 'unknown'}** on {str(run.approved_at)[:16]} UTC"
    repro = art.get("reproduce")
    repro_line = ""
    if repro and repro.get("reproduced"):
        names = ", ".join(f"`{t.split('::')[-1]}`" for t in repro["failing_before_fix"])
        repro_line = (
            f"- Bug reproduced first: {names} failed on the unfixed code "
            f"(commit {repro['commit'][:7]}) and pass now\n"
        )
    elif repro:
        repro_line = "- Bug reproduced first: **no** regression test failed before the fix\n"
    red = ""
    if repro and repro.get("reproduced"):
        red = (
            "\n<details><summary>Red run: the regression tests on the unfixed code</summary>"
            f"\n\n```\n{repro['tests'].get('output_tail', '')[-3000:]}\n```\n</details>\n"
        )
    return f"""## Jira
[{story["key"]}]({story.get("url", "")}): {story["summary"]}

## What & why
{text.summary}

## How tested
- [x] Unit tests added/updated (one per acceptance criterion, table below)
- [x] pytest, ruff, ruff format and mypy run by the factory on this branch (see Evidence)

## AI assistance
- [x] EngineeringPulse software factory (run #{run.id}; models listed under Agents)

## Status
{status}

## Acceptance criteria → tests
Spec signed off by {signed}.

| Scenario | Title | Test |
|---|---|---|
{rows}

## Evidence
{repro_line}- Tests (pytest, JUnit counts): {counts}
- ruff: {ok("ruff")} · format: {ok("format")} · mypy: {ok("mypy")}
- Review rounds: {len(art["rounds"])} · reviewer verdict: **{review["verdict"]}**
{red}
### Reviewer findings
{findings}

## Design
{art["design"]["summary"]}

<details><summary>Spec (user story and scenarios)</summary>

{_spec_text(spec)}
</details>

## Agents
| Agent | Model |
|---|---|
{models}

A human reviews and merges this pull request. The factory cannot merge.

_Generated by the EngineeringPulse software factory, run #{run.id}._
"""


def build_pipeline(ctx: Ctx) -> Any:
    ws = ctx.ws
    assert ws is not None
    c = ctx.c
    s = get_settings()
    run0 = store.get(ctx.run_id)
    assert run0 is not None
    key, push = run0.issue_key, run0.push
    prefix = key.split("-")[0]
    rules = _read(Path(REPO_ROOT) / "AGENTS.md", 12000) + (
        f"\n\nFor this run: the Jira project key is {prefix} (JIRA_PROJECT_KEY), so {key} is "
        f"the valid key for branch, PR title, commits and test docstrings. The factory names "
        f"the branch and the PR title with it and ticks the PR template's AI-assistance box."
    )

    def repro_text(art: dict[str, Any]) -> str:
        """The factory's red-before-green evidence, for the coder and the reviewer."""
        r = art.get("reproduce")
        if not r:
            return ""
        if not r.get("reproduced"):
            return "Bug reproduction: the regression tests did NOT fail on the unfixed code."
        return (
            "Bug reproduction (done by the factory, test-first rule): the test agent wrote the "
            f"regression tests before any fix and committed them as {r['commit'][:7]}. The "
            "factory ran pytest on the UNFIXED code and these failed: "
            f"{', '.join(r['failing_before_fix'])}.\nRed run output (tail):\n"
            f"{r['tests'].get('output_tail', '')[-2500:]}\nThe tests were written by the test "
            "agent; by design the coding agent changes application code only."
        )

    async def architecture(state: BuildState) -> dict:
        ctx.begin("architecture")
        art = ctx.art()
        report = await ctx.react(
            "architect",
            "Read the code that the story touches before you design anything. Prefer the "
            "smallest change that follows the existing patterns (routers, services, schemas, "
            "tests with the client fixture). End with a design report: files and what changes "
            "in each, the API contract, data changes, and one test per scenario.",
            f"Story {key}: {art['story']['summary']}\n\nApproved spec:\n"
            f"{_spec_text(art['spec'])}\n\nRepository rules (AGENTS.md):\n{rules}",
        )
        design: Design = await ctx.structured(
            "architect",
            Design,
            "Turn your design report into the structured design. Use repository-relative paths.",
            f"Approved spec:\n{_spec_text(art['spec'])}\n\nYour design report:\n{report}",
        )
        ctx.tracer.span("node", "architect", name="design", content=design.model_dump())
        ctx.tracer.message("architect", "coder", design.summary)
        store.update(ctx.run_id, art={"design": design.model_dump(), "rounds": []})
        ctx.end("architecture", note=f"{len(design.files)} files")
        return {"round": 0, "feedback": "", "ci_fixes": 0}

    def is_bug() -> bool:
        return str(ctx.art().get("story", {}).get("type", "")).lower() in ("bug", "defect")

    async def reproduce(state: BuildState) -> dict:
        """Bugs: the test agent writes the regression tests first; the factory runs them on the
        unchanged code and records which fail. A bug that no test reproduces is not 'fixed'."""
        if not is_bug():
            ctx.begin("reproduce")
            ctx.end("reproduce", "skipped", "Stories skip this step")
            return {}
        ctx.begin("reproduce", "Regression test before the fix")
        art = ctx.art()
        story = art["story"]
        await ctx.react(
            "tester",
            "This is a bug. Write the regression tests NOW, before anyone fixes the code. Do "
            "not change application code. Use the existing fixtures and helpers. Every test's "
            'docstring starts with its scenario id, e.g. "AC-1: ...". Tests for the defect must '
            "FAIL on the current code; tests guarding existing behaviour must pass. Run "
            "run_tests to confirm, then report which tests fail and why.",
            f"Bug {story['key']}: {story['summary']}\n\n{story['description']}\n\nSpec:\n"
            f"{_spec_text(art['spec'])}\n\nDesign test plan:\n"
            + "\n".join(
                f"- {t['scenario_id']}: {t['test_name']} in {t['file']}"
                for t in art["design"]["test_plan"]
            ),
        )
        ctx.tracer.step("Test agent: running the regression tests on the unfixed code")
        tests = await blocking(ctx.tracer, ws.run_tests)
        trace = traceability(ws, art["spec"])
        new_tests = {t.split("::")[-1] for row in trace for t in row["tests"]}
        failing_new = [f for f in tests.get("failing", []) if f.split("::")[-1] in new_tests]
        repro = {
            "reproduced": bool(failing_new),
            "failing_before_fix": failing_new,
            "tests": tests,
            "traceability": trace,
            "commit": "",
        }
        if failing_new:  # keep the red test as its own commit: the history shows test-first
            repro["commit"] = await blocking(
                ctx.tracer,
                ws.commit,
                f"{story['key']}: add failing regression test\n\nReproduces the bug before "
                f"the fix.\n\nRefs: {story['key']}",
            )
        ctx.tracer.span(
            "eval",
            "tester",
            name="reproduced" if failing_new else "not reproduced",
            status="pass" if failing_new else "retry",
            content=repro,
        )
        ctx.tracer.message(
            "tester",
            "coder",
            f"Reproduced: {', '.join(failing_new)} fail on the current code."
            if failing_new
            else "The regression tests pass on the current code: not reproduced.",
        )
        store.update(ctx.run_id, art={"reproduce": repro})
        ctx.end(
            "reproduce",
            "done" if failing_new else "failed",
            f"{len(failing_new)} failing test(s) before the fix"
            if failing_new
            else "Not reproduced",
        )
        return {}

    async def development(state: BuildState) -> dict:
        rnd = state.get("round", 0) + 1
        ctx.tracer.iteration = rnd
        ctx.begin("development", f"Round {rnd}")
        art = ctx.art()
        fb = state.get("feedback", "")
        task = (
            f"Story {key}: {art['story']['summary']}\n\nApproved spec:\n{_spec_text(art['spec'])}"
            f"\n\nDesign:\n{_design_text(art['design'])}\n\nRepository rules:\n{rules}"
        )
        repro = art.get("reproduce")
        if repro and repro.get("reproduced"):
            task += (
                "\n\n" + repro_text(art) + "\nYour job: fix the application code so those "
                "tests pass. Do not add, change or weaken tests, and do not try to re-run the "
                "red phase: the factory already recorded it."
            )
        if fb:
            task += f"\n\nThe change was sent back. Fix this first:\n{fb}"
        report = await ctx.react(
            "coder",
            "Implement the design in this branch with write_file / edit_file. Read a file "
            "before you edit it. Keep the change minimal and in the existing style. Do not "
            "write the scenario tests (the test agent does), but keep existing tests passing: "
            "run run_tests and run_lint before you finish. End with a short report of what "
            "you changed, file by file.",
            task,
        )
        store.update(ctx.run_id, art={"dev_report": report, "files": ws.changed_files()})
        ctx.tracer.message("coder", "tester", report[:1500])
        ctx.end("development", note=f"Round {rnd}")
        return {"round": rnd}

    async def testing(state: BuildState) -> dict:
        rnd = state["round"]
        ctx.begin("testing", f"Round {rnd}")
        art = ctx.art()
        plan = "\n".join(
            f"- {t['scenario_id']}: {t['test_name']} in {t['file']}"
            for t in art["design"]["test_plan"]
        )
        await ctx.react(
            "tester",
            "Write pytest tests for the scenarios, using the existing fixtures (see "
            "apps/api/tests/conftest.py). One test per scenario at least. Every test's "
            'docstring must start with its scenario id, e.g. "AC-2: rejects a cancelled '
            'appointment": traceability is read from that. Run run_tests and run_lint and fix '
            "test problems. If the application code is wrong, do not change it: say so in "
            "your report.",
            f"Spec:\n{_spec_text(art['spec'])}\n\nTest plan:\n{plan}\n\nFiles changed so far: "
            f"{', '.join(ws.changed_files())}\n\n"
            + (
                "Tests from earlier rounds exist: update them only where needed." if rnd > 1 else ""
            ),
        )
        # The evidence is produced here, by the factory, not taken from the agent's report.
        ctx.tracer.step("Test agent: final pytest run")
        ctx.tracer.waiting_on = "tool"
        tests = await blocking(ctx.tracer, ws.run_tests)
        ctx.tracer.step("Test agent: final ruff + mypy run")
        ctx.tracer.waiting_on = "tool"
        lint = await blocking(ctx.tracer, ws.run_lint)
        trace = traceability(ws, art["spec"])
        ctx.tracer.span(
            "node",
            "tester",
            name="evidence",
            status="ok" if tests["exit_code"] == 0 and lint["ok"] else "error",
            content={"tests": tests, "lint": lint, "traceability": trace},
        )
        rounds = art.get("rounds", [])
        rounds.append(
            {
                "round": rnd,
                "dev_report": art.get("dev_report", ""),
                "tests": tests,
                "lint": lint,
                "traceability": trace,
            }
        )
        store.update(ctx.run_id, art={"rounds": rounds})
        ctx.end("testing", note=tests.get("summary", ""))
        return {}

    async def review(state: BuildState) -> dict:
        ctx.begin("review", f"Round {state['round']}")
        art = ctx.art()
        cur = art["rounds"][-1]
        diff = await blocking(ctx.tracer, ws.diff)
        brief = (
            f"Story {key}. Spec:\n{_spec_text(art['spec'])}\n\nDesign:\n"
            f"{_design_text(art['design'])}\n\nRepository rules:\n{rules}\n\n"
            f"{repro_text(art)}\n\nFactory test run after the fix: "
            f"{cur['tests'].get('summary')}\nFailing tests: {cur['tests'].get('failing')}\n"
            f"Output tail:\n{cur['tests'].get('output_tail', '')[-2000:]}\nLint: "
            f"{json.dumps(cur['lint'])[:3000]}\nTraceability: {json.dumps(cur['traceability'])}"
            f"\nBranch: {ws.branch}\n\nDiff against {ws.base_sha[:7]}:\n{diff[:60000]}"
        )
        notes = await ctx.react(
            "reviewer",
            "You are the reviewer agent: a senior engineer doing a pull request review. Read "
            "the code around the change before you judge it (read_file, search_code): check "
            "that endpoints, helpers and filters the tests rely on exist, and whether a failing "
            "test is caused by this change or is unrelated. Do not ask for evidence the brief "
            "already gives you. End with your review notes.",
            brief,
        )
        rv: Review = await ctx.structured(
            "reviewer",
            Review,
            "Turn your review notes into the structured review. Check the diff against the "
            "spec, the design and the repository rules: correctness, every scenario "
            "implemented and tested, error handling, security, no unrelated changes, style. "
            "'blocker' and 'major' findings must be fixed before the PR. Approve only if you "
            "would merge it yourself.",
            f"{brief[:40000]}\n\nYour review notes:\n{notes}",
        )
        repro = art.get("reproduce") if is_bug() else None
        ok, reasons = gate(cur["tests"], cur["lint"], cur["traceability"], rv.model_dump(), repro)
        cur.update(review=rv.model_dump(), gate={"ok": ok, "reasons": reasons})
        store.update(
            ctx.run_id,
            review_rounds=state["round"],
            art={"rounds": art["rounds"], "diff": diff[:200000]},
        )
        ctx.tracer.span(
            "eval",
            "reviewer",
            name=rv.verdict.replace("_", " "),
            status="pass" if ok else "retry",
            content={"review": rv.model_dump(), "gate": reasons},
        )
        ctx.tracer.message("reviewer", "coder", "Approved." if ok else rv.summary)
        fb = ""
        if not ok:
            fb = "\n".join(
                [f"- {r}" for r in reasons]
                + [
                    f"- [{f.severity}] {f.file}: {f.comment}"
                    for f in rv.findings
                    if f.severity in ("blocker", "major", "minor")
                ]
                + ([f"- failing test: {t}" for t in cur["tests"].get("failing", [])])
                + (
                    [
                        f"- lint: {cur['lint'][k][:800]}"
                        for k in ("ruff", "format", "mypy")
                        if cur["lint"].get(k) != "ok"
                    ]
                )
            )
        ctx.end("review", note="approved" if ok else "changes requested")
        return {"gate_ok": ok, "feedback": fb}

    def after_review(state: BuildState) -> str:
        if state.get("gate_ok") or state["round"] > c["max_review_rounds"]:
            return "pr"
        return "development"

    async def pull_request(state: BuildState) -> dict:
        ctx.begin("pr")
        art = ctx.art()
        run = store.get(ctx.run_id)
        assert run is not None
        cur = art["rounds"][-1]
        text: PrText = await ctx.structured(
            "pr",
            PrText,
            "You are the PR agent. Write the pull request title and a short summary for the "
            "human reviewer. Be factual; the evidence tables are added for you.",
            f"Story {key}: {art['story']['summary']}\n\nDesign:\n{art['design']['summary']}\n\n"
            f"Coding agent report:\n{cur['dev_report'][:4000]}\n\nFiles: "
            f"{', '.join(art.get('files', []))}",
        )
        gate_ok = bool(state.get("gate_ok"))
        reasons = cur.get("gate", {}).get("reasons", [])
        used = {a: ctx.models.model_for(a) for a in FACTORY_NAMES}
        body = pr_body(run, art, text, gate_ok, reasons, used)
        title = f"{key}: {text.title}"
        msg = (
            f"{title}\n\n{text.summary}\n\nRefs: {key}\nFactory-Run: {run.id}\n"
            f"Spec-Approved-By: {run.approved_by}"
        )
        sha = await blocking(ctx.tracer, ws.commit, msg)
        pr: dict[str, Any] = {
            "title": title,
            "body": body,
            "commit": sha,
            "draft": not gate_ok,
            "pushed": False,
        }
        if push:
            ctx.tracer.step(f"PR agent pushing {ws.branch}")
            t0 = ctx.tracer.now_ms()
            await blocking(ctx.tracer, ws.push)
            ctx.tracer.span(
                "tool",
                "pr",
                target="git",
                name="push",
                started_ms=t0,
                duration_ms=ctx.tracer.now_ms() - t0,
                content={"branch": ws.branch, "commit": sha},
            )
            t0 = ctx.tracer.now_ms()
            res = await blocking(
                ctx.tracer,
                GH.client().open_pr,
                ws.branch,
                s.factory_base_branch,
                title,
                body,
                not gate_ok and c["draft_when_gate_fails"],
            )
            ctx.tracer.span(
                "tool",
                "pr",
                target="github",
                name="open_pull_request",
                started_ms=t0,
                duration_ms=ctx.tracer.now_ms() - t0,
                content=res,
            )
            pr.update(pushed=True, number=res["number"], url=res["url"])
            store.update(ctx.run_id, pr_url=res["url"], pr_number=res["number"], head_sha=sha)
            ctx.tracer.message("pr", "human", f"Pull request opened: {res['url']}")
        else:
            store.update(ctx.run_id, head_sha=sha)
            ctx.tracer.message("pr", "human", "Branch committed locally (no push).")
        store.update(ctx.run_id, art={"pr": pr})
        ctx.end("pr", note=pr.get("url", "committed locally, not pushed"))
        return {}

    async def ci(state: BuildState) -> dict:
        ctx.begin("ci")
        if not push:
            ctx.end("ci", "skipped", "Not pushed: local test run is the evidence")
            return {"ci_state": "skipped"}
        run = store.get(ctx.run_id)
        assert run is not None
        gh = GH.client()
        t_start = time.monotonic()
        checks: list[dict[str, Any]] = []
        state_ = "none"
        while True:
            ctx.tracer.step(f"CI agent waiting for GitHub Actions on {run.head_sha[:7]}")
            checks = await blocking(ctx.tracer, gh.checks, run.head_sha)
            state_ = GH.ci_state(checks)
            waited = time.monotonic() - t_start
            store.update(
                ctx.run_id,
                ci_status=state_,
                art={"ci": {**ctx.art().get("ci", {}), "checks": checks, "state": state_}},
            )
            if state_ in ("success", "failure"):
                break
            if state_ == "none" and waited > c["ci_no_checks_s"]:
                break
            if waited > c["ci_timeout_s"]:
                state_ = "timed_out"
                break
            await asyncio.sleep(c["ci_poll_s"])
        ctx.tracer.span(
            "tool",
            "ci",
            target="github",
            name=f"checks: {state_}",
            status="error" if state_ == "failure" else "ok",
            content={"checks": checks},
        )
        store.update(ctx.run_id, ci_status=state_)
        fb = ""
        if state_ == "failure":
            logs = []
            for chk in [x for x in checks if x["conclusion"] == "failure"][:3]:
                logs.append(f"### {chk['name']}\n{await blocking(ctx.tracer, gh.failed_log, chk)}")
            fb = "GitHub Actions failed on the pull request. Job log tails:\n\n" + "\n\n".join(logs)
            ci_art = ctx.art().get("ci", {})
            ci_art.setdefault("failures", []).append(
                {
                    "checks": [x["name"] for x in checks if x["conclusion"] == "failure"],
                    "log": fb[:8000],
                }
            )
            store.update(ctx.run_id, art={"ci": ci_art})
        ctx.end("ci", "failed" if state_ in ("failure", "timed_out") else "done", state_)
        return {"ci_state": state_, "feedback": fb}

    def after_ci(state: BuildState) -> str:
        if state.get("ci_state") == "failure" and state.get("ci_fixes", 0) < c["max_ci_fixes"]:
            return "ci_fix"
        return "jira"

    async def ci_fix(state: BuildState) -> dict:
        n = state.get("ci_fixes", 0) + 1
        ctx.begin("development", f"CI fix {n}")
        art = ctx.art()
        report = await ctx.react(
            "coder",
            "CI is red on the pull request. Find the cause in the log, fix it with the "
            "smallest change, then run run_tests and run_lint. End with what you fixed.",
            f"Story {key}. Spec:\n{_spec_text(art['spec'])}\n\n{state.get('feedback', '')}",
        )
        ctx.end("development", note=f"CI fix {n}")
        ctx.begin("testing", f"CI fix {n}")
        tests = await blocking(ctx.tracer, ws.run_tests)
        lint = await blocking(ctx.tracer, ws.run_lint)
        ctx.end("testing", note=tests.get("summary", ""))
        ctx.begin("pr", "Pushing the CI fix")
        sha = await blocking(
            ctx.tracer, ws.commit, f"{key}: fix CI\n\n{report[:1500]}\n\nRefs: {key}"
        )
        await blocking(ctx.tracer, ws.push)
        ci_art = art.get("ci", {})
        ci_art.setdefault("fixes", []).append(
            {"report": report, "tests": tests, "lint": lint, "commit": sha}
        )
        store.update(
            ctx.run_id,
            head_sha=sha,
            ci_fixes=n,
            art={
                "ci": ci_art,
                "files": ws.changed_files(),
                "diff": (await blocking(ctx.tracer, ws.diff))[:200000],
            },
        )
        ctx.end("pr", note=f"CI fix pushed ({sha[:7]})")
        return {"ci_fixes": n}

    async def jira(state: BuildState) -> dict:
        ctx.begin("jira")
        art = ctx.art()
        run = store.get(ctx.run_id)
        assert run is not None
        if not push:
            ctx.end("jira", "skipped", "Not pushed: Jira unchanged")
            return {}
        cur = art["rounds"][-1]
        trace = "\n".join(
            f"- {t['scenario']} {t['title']}: "
            f"{', '.join(x.split('::')[-1] for x in t['tests']) or 'no test'}"
            for t in cur["traceability"]
        )
        comment = (
            f"Pull request opened by the EngineeringPulse software factory: {run.pr_url}\n\n"
            f"Spec signed off by {run.approved_by}. Tests: {cur['tests'].get('summary')}. "
            f"CI: {run.ci_status or 'n/a'}. Reviewer: {cur['review']['verdict']}.\n\n"
            f"Acceptance criteria and tests:\n\n{trace}"
        )
        j = JI.client()
        if not j.allow_write:
            # Read-only Jira: keep the comment the factory would have posted, send nothing.
            store.update(
                ctx.run_id,
                art={"jira": {"comment": comment, "moved_to": None, "read_only": True}},
            )
            ctx.tracer.span(
                "node",
                "ci",
                name="jira read-only",
                content={"skipped": "JIRA_ALLOW_WRITE=false", "comment": comment},
            )
            ctx.end("jira", "skipped", "Read-only Jira (JIRA_ALLOW_WRITE=false): not sent")
            return {}
        t0 = ctx.tracer.now_ms()
        await blocking(ctx.tracer, j.comment, key, comment)
        moved = None
        if state.get("gate_ok") and run.ci_status in ("success", "none"):
            moved = await blocking(ctx.tracer, j.transition, key, c["jira_review_status"])
        ctx.tracer.span(
            "tool",
            "ci",
            target="jira",
            name="comment + transition",
            started_ms=t0,
            duration_ms=ctx.tracer.now_ms() - t0,
            content={"comment": comment, "moved_to": moved},
        )
        store.update(ctx.run_id, art={"jira": {"comment": comment, "moved_to": moved}})
        ctx.end("jira", note=f"Moved to {moved}" if moved else "Commented")
        return {}

    g = StateGraph(BuildState)
    for name, fn in (
        ("architecture", architecture),
        ("reproduce", reproduce),
        ("development", development),
        ("testing", testing),
        ("review", review),
        ("pr", pull_request),
        ("ci", ci),
        ("ci_fix", ci_fix),
        ("jira", jira),
    ):
        g.add_node(name, fn)
    g.add_edge(START, "architecture")
    g.add_edge("architecture", "reproduce")
    g.add_edge("reproduce", "development")
    g.add_edge("development", "testing")
    g.add_edge("testing", "review")
    g.add_conditional_edges("review", after_review, ["development", "pr"])
    g.add_edge("pr", "ci")
    g.add_conditional_edges("ci", after_ci, ["ci_fix", "jira"])
    g.add_edge("ci_fix", "ci")
    g.add_edge("jira", END)
    return g.compile()


def _read(p: Path, n: int) -> str:
    try:
        return p.read_text(encoding="utf-8")[:n]
    except OSError:
        return "(none)"

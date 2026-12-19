"""The agent factory end to end, with a scripted chat model and in-process tools (no network)."""

import json
import time

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool

from app.agents import llm, providers, runner


class Script:
    def __init__(self) -> None:
        self.evals = 0
        self.sleep: dict[str, float] = {}  # role -> seconds per model call
        self.sleep_once: dict[str, float] = {}  # role -> seconds, first call only
        self.judge_says_met: bool | None = None  # override the judge's goal_met flag
        self.fail_report = False


class FakeModel(BaseChatModel):
    role: str
    script: Script
    model: str = "claude-sonnet-5-5"

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kw):  # type: ignore[override]
        return self

    def with_structured_output(self, schema, **kw):  # type: ignore[override]
        return self | RunnableLambda(lambda m: schema.model_validate_json(m.content))

    def _reply(self, messages) -> AIMessage:
        system = messages[0].content
        if self.role == "supervisor" and "final answer" in system:
            if self.script.fail_report:
                raise RuntimeError("write-up call failed")
            body = {"summary": "Root cause found in scheduling.overlaps.", "next_steps": ["Review"]}
        elif self.role == "supervisor":
            body = {
                "reasoning": "Need code evidence.",
                "assignments": [{"agent": "developer", "instruction": "Read scheduling.py"}],
            }
        elif self.role == "evaluator":
            self.script.evals += 1
            ok = self.script.evals > 1
            body = {
                "scores": [
                    {
                        "criterion": "root cause",
                        "score": 0.9 if ok else 0.4,
                        "reason": "cited" if ok else "no evidence",
                    }
                ],
                "goal_met": ok
                if self.script.judge_says_met is None
                else self.script.judge_says_met,
                "feedback": "" if ok else "Run the tests too.",
            }
        elif not any(isinstance(m, ToolMessage) for m in messages):
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "read_source",
                        "args": {"path": "apps/api/app/services/scheduling.py"},
                        "id": "call_1",
                    }
                ],
            )
        else:
            return AIMessage(content="Found `<=` in overlaps(); patch attached.")
        return AIMessage(content=json.dumps(body))

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        time.sleep(self.script.sleep.get(self.role, 0) + self.script.sleep_once.pop(self.role, 0))
        msg = self._reply(messages)
        msg.usage_metadata = {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200}
        msg.response_metadata = {"model_name": self.model}
        return ChatResult(generations=[ChatGeneration(message=msg)])


@tool
def read_source(path: str) -> str:
    """Read a file."""
    return f"{path}: return a.start <= b.end and b.start <= a.end"


@pytest.fixture()
def fake_factory(monkeypatch):
    script = Script()
    monkeypatch.setattr(
        llm,
        "MODEL_OVERRIDE",
        lambda role, plan: FakeModel(role=role, script=script, model=plan.model_for(role)),
    )
    monkeypatch.setattr(runner, "TOOLS_OVERRIDE", lambda: [read_source])
    return script


def _wait(client, run_id: int) -> dict:
    for _ in range(100):
        run = client.get(f"/agents/runs/{run_id}").json()
        if run["status"] in ("succeeded", "failed"):
            return run
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_missions_listed(client):
    body = client.get("/agents/missions").json()
    ids = {m["id"] for m in body["missions"]}
    assert {"fix-scheduling-bug", "release-readiness", "qa-coverage"} <= ids
    assert {a["id"] for a in body["agents"]} >= {"supervisor", "evaluator"}


def test_unknown_mission_404(client, fake_factory):
    assert client.post("/agents/runs", json={"mission": "nope"}).status_code == 404


def test_reason_act_eval_loop_until_goal_met(client, fake_factory):
    run_id = client.post("/agents/runs", json={"mission": "fix-scheduling-bug"}).json()["id"]
    run = _wait(client, run_id)
    assert run["status"] == "succeeded", run["error"]
    assert run["goal_met"] is True
    assert run["iterations"] == 2  # first eval failed, supervisor reasoned again
    assert fake_factory.evals == 2
    kinds = [s["kind"] for s in run["spans"]]
    assert {"llm", "tool", "message", "eval", "node"} <= set(kinds)
    tool = next(s for s in run["spans"] if s["kind"] == "tool")
    assert tool["name"] == "read_source" and tool["target"] == "devpulse-mcp"
    evals = [s for s in run["spans"] if s["kind"] == "eval"]
    assert [e["status"] for e in evals] == ["retry", "pass"]
    assert run["tokens_in"] > 0 and run["cost_usd"] > 0
    # Default model: Claude Haiku 5.5 for every agent (the cheapest current Claude model).
    assert run["model_plan"] == "claude-haiku-5-5"
    assert run["models"] == ["claude-haiku-5-5"]
    assert any(e["from"] == "supervisor" and e["to"] == "developer" for e in run["edges"])
    assert "Root cause" in run["result"]

    stats = client.get("/agents/stats").json()
    assert stats["runs"] == 1 and stats["success_rate"] == 1.0
    assert any(t["tool"] == "read_source" for t in stats["tools"])


def test_missing_key_returns_503(client, monkeypatch):
    monkeypatch.setattr(llm, "MODEL_OVERRIDE", None)
    monkeypatch.setattr(
        providers,
        "get_settings",
        lambda: type("S", (), {"ai_provider": "anthropic", "anthropic_api_key": ""})(),
    )
    r = client.post("/agents/runs", json={"mission": "qa-coverage", "provider": "anthropic"})
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_bedrock_run_uses_inference_profiles_and_compares(client, fake_factory):
    a = client.post("/agents/runs", json={"mission": "fix-scheduling-bug", "provider": "anthropic"})
    _wait(client, a.json()["id"])
    fake_factory.evals = 0
    b = client.post(
        "/agents/runs",
        json={"mission": "fix-scheduling-bug", "provider": "bedrock", "model": "claude-sonnet-5-5"},
    )
    run = _wait(client, b.json()["id"])
    assert run["status"] == "succeeded", run["error"]
    assert run["provider"] == "bedrock" and run["model_plan"] == "claude-sonnet-5-5"
    assert run["models"] == ["us.anthropic.claude-sonnet-5-5"]
    assert run["cost_usd"] > 0  # priced by model family
    cmp = client.get("/agents/compare", params={"mission": "fix-scheduling-bug"}).json()
    assert {(r["provider"], r["model_plan"]) for r in cmp["rows"]} == {
        ("anthropic", "claude-haiku-5-5"),
        ("bedrock", "claude-sonnet-5-5"),
    }


def test_unknown_model_for_provider_is_rejected(client, fake_factory):
    r = client.post(
        "/agents/runs",
        json={"mission": "qa-coverage", "provider": "bedrock", "model": "claude-nope"},
    )
    assert r.status_code == 422


def test_providers_listing(client, fake_factory):
    body = client.get("/agents/providers").json()
    ids = {p["id"]: p for p in body["providers"]}
    assert set(ids) == {"anthropic", "bedrock", "openai", "ollama"}
    bedrock_models = {m.get("model") for m in ids["bedrock"]["models"]}
    assert {
        "us.anthropic.claude-haiku-5-5",
        "us.anthropic.claude-opus-5-5",
        "us.meta.llama4-maverick-17b-instruct-v1:0",
    } <= bedrock_models
    assert ids["anthropic"]["default_model"] == "claude-haiku-5-5"
    assert ids["bedrock"]["default_model"] == "claude-haiku-5-5"
    assert ids["openai"]["default_model"] == "gpt-6-luna"
    assert "gpt-6.3-astra" in {m["id"] for m in ids["openai"]["models"]}
    assert all(s["pull"].startswith("ollama pull ") for s in ids["ollama"]["suggested"])


def _fake_ollama(monkeypatch, models: list[dict]) -> None:
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": models})
        name = json.loads(request.content)["model"]
        caps = ["completion", "tools"] if not name.startswith("nomic") else ["embedding"]
        return httpx.Response(200, json={"capabilities": caps})

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        providers, "_ollama_client", lambda base: httpx.Client(base_url=base, transport=transport)
    )
    providers.reset_cache()


def test_ollama_lists_only_tool_models_and_runs_free(client, fake_factory, monkeypatch):
    _fake_ollama(
        monkeypatch,
        [
            {"name": "nomic-embed-text:latest", "size": 2.7e8, "details": {"family": "nomic"}},
            {"name": "qwen4:latest", "size": 5.2e9, "details": {"family": "qwen4"}},
        ],
    )
    ollama = next(p for p in providers.listing()["providers"] if p["id"] == "ollama")
    assert ollama["available"] is True
    assert [m["id"] for m in ollama["models"]] == ["qwen4:latest"]
    assert ollama["default_model"] == "qwen4:latest"  # first suggested model that is installed
    assert {s["id"]: s["installed"] for s in ollama["suggested"]}["qwen4"] is True

    r = client.post(
        "/agents/runs", json={"mission": "qa-coverage", "provider": "ollama", "model": "qwen4"}
    )
    run = _wait(client, r.json()["id"])
    assert run["status"] == "succeeded", run["error"]
    assert run["models"] == ["qwen4:latest"]
    assert run["tokens_in"] > 0 and run["cost_usd"] == 0  # local model: $0 per token
    providers.reset_cache()


def test_ollama_not_running_is_explained(monkeypatch):
    import httpx

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(
        providers,
        "_ollama_client",
        lambda base: httpx.Client(base_url=base, transport=httpx.MockTransport(down)),
    )
    providers.reset_cache()
    st = providers.status("ollama")
    providers.reset_cache()
    assert st["available"] is False and "ollama pull" in st["hint"]


def test_openai_run_is_priced(client, fake_factory):
    r = client.post(
        "/agents/runs", json={"mission": "qa-coverage", "provider": "openai", "model": "gpt-6-luna"}
    )
    run = _wait(client, r.json()["id"])
    assert run["status"] == "succeeded", run["error"]
    assert run["models"] == ["gpt-6-luna"]
    # 1000 in / 200 out per call at $0.10 / $0.50 per million tokens
    assert run["cost_usd"] == pytest.approx(run["llm_calls"] * 0.0002, rel=1e-6)


def test_openai_needs_a_key(monkeypatch):
    s = type("S", (), {"openai_api_key": ""})()
    monkeypatch.setattr(providers, "get_settings", lambda: s)
    st = providers.status("openai")
    assert st["available"] is False and "OPENAI_API_KEY" in st["hint"]


def test_bedrock_llama_uses_json_prompt_and_tool_metrics(client, fake_factory):
    model = "us.meta.llama4-maverick-17b-instruct-v1:0"
    assert providers.ModelPlan("bedrock", model).structured() is False
    r = client.post(
        "/agents/runs",
        json={"mission": "fix-scheduling-bug", "provider": "bedrock", "model": model},
    )
    run = _wait(client, r.json()["id"])
    assert run["status"] == "succeeded", run["error"]
    assert run["models"] == [model]
    row = next(x for x in client.get("/agents/compare").json()["rows"] if x["model_plan"] == model)
    assert row["tool_calls"] > 0 and row["tool_success_rate"] == 1.0
    assert row["avg_eval_score"] is not None and row["avg_llm_latency_ms"] is not None


def test_haiku_is_offered_on_bedrock():
    plan = providers.resolve("bedrock", "claude-haiku-5-5")
    assert plan.model_for("developer") == "us.anthropic.claude-haiku-5-5"
    assert providers.resolve("bedrock", None).choice == "claude-haiku-5-5"


def test_blank_aws_profile_is_ignored(monkeypatch):
    # Some tools export every .env line, blanks included: AWS_PROFILE= must not break boto3.
    monkeypatch.setenv("AWS_PROFILE", "")
    monkeypatch.setenv("AWS_SESSION_TOKEN", " ")
    s = type(
        "S",
        (),
        {
            "aws_access_key_id": "",
            "aws_secret_access_key": "",
            "aws_session_token": " ",
            "aws_profile": "  ",
            "aws_region": "us-east-1",
        },
    )()
    monkeypatch.setattr(providers, "get_settings", lambda: s)
    assert providers.aws_kwargs() == {}
    providers.aws_session()  # would raise ProfileNotFound for profile "" before the fix
    import os

    assert "AWS_PROFILE" not in os.environ and "AWS_SESSION_TOKEN" not in os.environ


def test_bedrock_unavailable_without_aws_credentials(monkeypatch):
    import boto3

    providers.reset_cache()
    monkeypatch.setattr(boto3.Session, "get_credentials", lambda self: None)
    st = providers.status("bedrock")
    providers.reset_cache()
    assert st["available"] is False and "AWS" in st["hint"]


def test_env_aws_keys_reach_boto3(monkeypatch):
    s = type(
        "S",
        (),
        {
            "aws_access_key_id": "AKIAEXAMPLE",
            "aws_secret_access_key": "secret",
            "aws_session_token": "",
            "aws_profile": "ignored",
            "aws_region": "us-east-1",
        },
    )()
    monkeypatch.setattr(providers, "get_settings", lambda: s)
    assert providers.aws_kwargs() == {
        "aws_access_key_id": "AKIAEXAMPLE",
        "aws_secret_access_key": "secret",
    }
    creds = providers.aws_session().get_credentials()
    assert creds.access_key == "AKIAEXAMPLE"
    s.aws_access_key_id = ""
    assert providers.bedrock_chat_kwargs() == {"credentials_profile_name": "ignored"}


def test_benchmark_queues_one_run_per_target(client, fake_factory):
    r = client.post(
        "/agents/benchmark",
        json={
            "mission": "qa-coverage",
            "targets": [
                {"provider": "anthropic", "model": "claude-haiku-5-5"},
                {"provider": "openai", "model": "gpt-6-luna"},
                {"provider": "openai", "model": "not-a-model"},
            ],
        },
    )
    body = r.json()
    assert r.status_code == 202 and len(body["queued"]) == 2 and len(body["skipped"]) == 1
    for q in body["queued"]:
        assert _wait(client, q["id"])["status"] == "succeeded"
    rows = client.get("/agents/compare", params={"mission": "qa-coverage"}).json()["rows"]
    assert {r["provider"] for r in rows} == {"anthropic", "openai"}


@pytest.fixture()
def limits(monkeypatch):
    """Override [agents] limits for one test."""
    import copy

    from app.insights import catalog

    data = copy.deepcopy(catalog.load())
    monkeypatch.setattr(catalog, "load", lambda: data)
    return data["agents"]


def _wait_status(client, run_id: int, statuses: tuple[str, ...], tries: int = 200) -> dict:
    for _ in range(tries):
        run = client.get(f"/agents/runs/{run_id}").json()
        if run["status"] in statuses:
            return run
        time.sleep(0.05)
    raise AssertionError(f"run stayed {run['status']}")


def test_stalled_model_call_fails_the_run_with_a_reason(client, fake_factory, limits):
    limits["call_timeout_s"] = 0.2
    fake_factory.sleep = {"supervisor": 1.0}
    rid = client.post("/agents/runs", json={"mission": "qa-coverage"}).json()["id"]
    run = _wait_status(client, rid, ("failed",))
    assert "Supervisor model call took longer than" in run["error"]
    assert run["finished_at"] and run["current_step"] == ""


def test_run_timeout_marks_the_run_timed_out(client, fake_factory, limits):
    limits["run_timeout_s"] = 0.4
    fake_factory.sleep = {"developer": 0.3, "qa": 0.3}
    rid = client.post("/agents/runs", json={"mission": "fix-scheduling-bug"}).json()["id"]
    run = _wait_status(client, rid, ("timed_out",))
    assert "run_timeout_s" in run["error"] and "Last step" in run["error"]


def test_cancel_stops_a_run_and_keeps_its_trace(client, fake_factory):
    fake_factory.sleep = {"supervisor": 0.2, "developer": 0.2, "qa": 0.2, "evaluator": 0.2}
    rid = client.post("/agents/runs", json={"mission": "fix-scheduling-bug"}).json()["id"]
    _wait_status(client, rid, ("running",))
    time.sleep(0.3)
    live = client.get(f"/agents/runs/{rid}").json()
    assert live["current_step"]  # the live "now: ..." line
    assert client.post(f"/agents/runs/{rid}/cancel").status_code == 202
    run = _wait_status(client, rid, ("cancelled",))
    assert "Cancelled" in run["error"] and run["spans"]
    assert client.post(f"/agents/runs/{rid}/cancel").status_code == 409


def test_hung_tool_call_is_an_error_the_agent_sees(client, monkeypatch, limits):
    import asyncio as aio

    from app.agents import runner as r

    @tool
    async def read_source(path: str) -> str:
        """Read a file (hangs)."""
        await aio.sleep(5)
        return "never"

    script = Script()
    monkeypatch.setattr(
        llm, "MODEL_OVERRIDE", lambda role, plan: FakeModel(role=role, script=script)
    )
    monkeypatch.setattr(r, "TOOLS_OVERRIDE", lambda: [read_source])
    limits["tool_timeout_s"] = 0.2
    rid = client.post("/agents/runs", json={"mission": "fix-scheduling-bug"}).json()["id"]
    run = _wait_status(client, rid, ("succeeded", "failed"))
    assert run["status"] == "succeeded", run["error"]
    tool_spans = [s for s in run["spans"] if s["kind"] == "tool"]
    assert tool_spans and all(s["status"] == "error" for s in tool_spans)
    assert "tool_timeout_s" in tool_spans[0]["content"]["result"]


def test_runs_left_running_by_a_previous_api_are_failed_at_startup(client):
    from app import db as dbmod
    from app.models import AgentRun

    with dbmod.SessionLocal() as db:
        db.add(
            AgentRun(
                mission="qa-coverage",
                title="t",
                goal="g",
                status="running",
                current_step="QA agent calling run_tests (MCP)",
            )
        )
        db.commit()
    assert runner.fail_interrupted_runs() == 1
    run = client.get("/agents/runs").json()[0]
    assert run["status"] == "failed"
    assert "Interrupted" in run["error"] and "run_tests" in run["error"]


def test_a_timed_out_model_call_is_retried_once(client, fake_factory, limits):
    limits["call_timeout_s"] = 0.3
    fake_factory.sleep_once = {"supervisor": 1.0}  # first attempt stalls, the retry answers
    rid = client.post("/agents/runs", json={"mission": "qa-coverage"}).json()["id"]
    run = _wait_status(client, rid, ("succeeded", "failed"))
    assert run["status"] == "succeeded", run["error"]


def test_a_high_score_passes_even_if_the_judge_hesitates(client, fake_factory):
    fake_factory.evals = 1  # first evaluation already scores 0.9
    fake_factory.judge_says_met = False
    rid = client.post("/agents/runs", json={"mission": "fix-scheduling-bug"}).json()["id"]
    run = _wait_status(client, rid, ("succeeded", "failed"))
    assert run["status"] == "succeeded" and run["goal_met"] is True
    assert run["iterations"] == 1  # finished without another supervisor cycle


def test_a_failed_write_up_keeps_the_result(client, fake_factory):
    fake_factory.fail_report = True
    rid = client.post("/agents/runs", json={"mission": "fix-scheduling-bug"}).json()["id"]
    run = _wait_status(client, rid, ("succeeded", "failed"))
    assert run["status"] == "succeeded", run["error"]
    assert "agents' own reports" in run["result"] and "Found" in run["result"]


def test_watchdog_ends_a_run_whose_event_loop_is_blocked(client, monkeypatch, limits, caplog):
    from app.agents import runner as r

    @tool
    async def read_source(path: str) -> str:
        """Read a file (blocks the whole event loop, like a stuck sync call would)."""
        time.sleep(3)
        return "late"

    script = Script()
    monkeypatch.setattr(
        llm, "MODEL_OVERRIDE", lambda role, plan: FakeModel(role=role, script=script)
    )
    monkeypatch.setattr(r, "TOOLS_OVERRIDE", lambda: [read_source])
    limits.update(tool_timeout_s=0.2, watchdog_grace_s=0.3)
    with caplog.at_level("ERROR", logger="devpulse.agents"):
        rid = client.post("/agents/runs", json={"mission": "fix-scheduling-bug"}).json()["id"]
        run = _wait_status(client, rid, ("failed",), tries=60)  # well before the 3 s block ends
    assert "watchdog" in run["error"] and "read_source" in run["error"]
    assert any("Run thread" in rec.getMessage() for rec in caplog.records)  # stack logged
    time.sleep(3.2)  # the blocked call returns; the result must not be overwritten
    assert client.get(f"/agents/runs/{rid}").json()["status"] == "failed"

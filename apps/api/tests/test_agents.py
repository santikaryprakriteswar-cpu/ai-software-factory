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
                "goal_met": ok,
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
    assert "claude-opus-5-5" in run["models"]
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
        ("anthropic", "mix"),
        ("bedrock", "claude-sonnet-5-5"),
    }


def test_unknown_model_for_provider_is_rejected(client, fake_factory):
    r = client.post(
        "/agents/runs",
        json={"mission": "qa-coverage", "provider": "bedrock", "model": "claude-haiku-5-5"},
    )
    assert r.status_code == 422


def test_providers_listing(client, fake_factory):
    body = client.get("/agents/providers").json()
    ids = {p["id"]: p for p in body["providers"]}
    assert set(ids) == {"anthropic", "bedrock"}
    bedrock_models = {m.get("model") for m in ids["bedrock"]["models"]}
    assert "us.anthropic.claude-opus-5-5" in bedrock_models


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

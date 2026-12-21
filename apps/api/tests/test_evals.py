"""Evaluation: golden datasets, traced scoring and classification metrics."""

import json
import time
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda

from app.agents import llm
from app.evals import datasets as D
from app.evals.scoring import aggregate, confusion_metrics, score_case


class GoldenFake(BaseChatModel):
    """Answers each golden case from a lookup (input text -> answer); raises for 'boom'."""

    answers: dict[str, Any]

    @property
    def _llm_type(self) -> str:
        return "golden-fake"

    def with_structured_output(self, schema, **kw):  # type: ignore[override]
        return self | RunnableLambda(lambda m: schema.model_validate_json(m.content))

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        ans = self.answers[messages[-1].content]
        if ans == "boom":
            raise RuntimeError("provider error")
        msg = AIMessage(content=json.dumps({"reason": "per policy", **ans}))
        msg.usage_metadata = {"input_tokens": 500, "output_tokens": 50, "total_tokens": 550}
        msg.response_metadata = {"model_name": "claude-haiku-5-5"}
        return ChatResult(generations=[ChatGeneration(message=msg)])


def _answers(dataset_id: str, overrides: dict[str, object] | None = None) -> dict[str, dict]:
    d = D.get(dataset_id)
    out = {}
    for c in d["cases"]:
        out[c["input"]] = (overrides or {}).get(c["id"], c["expected"])
    return out


@pytest.fixture()
def fake(monkeypatch):
    table: dict[str, dict] = {}
    monkeypatch.setattr(llm, "MODEL_OVERRIDE", lambda role, plan: GoldenFake(answers=table))
    return table


def _wait(client, run_id: int) -> dict:
    for _ in range(200):
        r = client.get(f"/evals/runs/{run_id}").json()
        if r["status"] in ("succeeded", "failed"):
            return r
        time.sleep(0.05)
    raise AssertionError("eval run did not finish")


def test_golden_datasets_load_and_are_viewable(client):
    body = client.get("/evals/datasets").json()
    ids = {d["id"] for d in body["datasets"]}
    assert ids == {
        "bug-localization",
        "release-gate",
        "incident-triage",
        "story-readiness",
        "test-gaps",
        "judge-calibration",
    }
    d = client.get("/evals/datasets/release-gate").json()
    assert d["cases"] and all(c["expected"] and c["rationale"] for c in d["cases"])
    assert d["positive"] == "block" and len(d["hash"]) == 12
    assert "release policy" in d["instructions"]
    assert client.get("/evals/datasets/nope").status_code == 404


def test_bug_localization_cases_quote_the_real_code():
    """Golden cases are frozen snapshots: BL-01 quotes scheduling.py as it was when the bug was
    reported (evals/snapshots/BL-01). Fixing the bug in the app must not break the dataset."""
    from pathlib import Path

    from app.config import REPO_ROOT

    line = "return existing.start_time <= end and start <= existing.end_time"
    snapshot = (Path(REPO_ROOT) / "evals/snapshots/BL-01/scheduling.py").read_text()
    case = D.get("bug-localization")["cases"][0]
    assert case["id"] == "BL-01"
    assert line in snapshot and line in case["input"]
    # Every function the case quotes is in the snapshot, verbatim.
    for block in case["input"].split("```python\n")[1:]:
        first = block.split("\n")[0]
        assert first in snapshot


def test_confusion_metrics():
    m = confusion_metrics(tp=6, fp=1, fn=1, tn=6)
    assert m["precision"] == pytest.approx(6 / 7, abs=1e-4)
    assert m["recall"] == pytest.approx(6 / 7, abs=1e-4)
    assert m["specificity"] == pytest.approx(6 / 7, abs=1e-4)
    assert m["f1"] == pytest.approx(6 / 7, abs=1e-4)
    assert m["kappa"] == pytest.approx(0.7143, abs=1e-3)


def test_scoring_explains_each_outcome():
    d = D.get("release-gate")
    case = next(c for c in d["cases"] if c["id"] == "RG-02")  # truth: block
    s = score_case(d, case, {"decision": "go"})
    assert s["fields"]["decision"]["outcome"] == "FN" and "missed" in s["fields"]["decision"]["why"]
    s = score_case(d, case, None)  # the call failed
    assert s["fields"]["decision"]["outcome"] == "FN" and not s["correct"]

    tri = D.get("incident-triage")
    inc = next(c for c in tri["cases"] if c["id"] == "IT-01")
    s = score_case(tri, inc, {"decision": "incident", "route": "intake"})
    assert s["fields"]["decision"]["outcome"] == "TP"
    assert s["fields"]["route"]["correct"] is False and not s["correct"]
    calm = next(c for c in tri["cases"] if c["id"] == "IT-02")
    s = score_case(tri, calm, {"decision": "no_incident", "route": "intake"})
    assert s["fields"]["route"]["scored"] is False and s["correct"]  # route only for incidents


def test_multilabel_scoring_counts_every_label():
    d = D.get("story-readiness")
    case = next(c for c in d["cases"] if c["id"] == "SR-02")  # missing phi + metric
    s = score_case(d, case, {"missing": ["phi_handling", "edge_cases"]})
    f = s["fields"]["missing"]
    assert (
        f["tp"] == ["phi_handling"] and f["fp"] == ["edge_cases"] and f["fn"] == ["success_metric"]
    )
    m = aggregate(d, [s])
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 2)


def test_eval_run_traces_every_case_and_computes_metrics(client, fake):
    # Two deliberate mistakes: a false alarm (RG-01) and a missed block (RG-02).
    fake.update(
        _answers("release-gate", {"RG-01": {"decision": "block"}, "RG-02": {"decision": "go"}})
    )
    r = client.post("/evals/runs", json={"dataset": "release-gate", "provider": "anthropic"})
    assert r.status_code == 202
    run = _wait(client, r.json()["runs"][0])
    assert run["status"] == "succeeded", run["error"]
    m = run["metrics"]
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (6, 1, 1, 6)
    assert m["recall"] == pytest.approx(6 / 7, abs=1e-4)
    assert m["specificity"] == pytest.approx(6 / 7, abs=1e-4)
    assert run["cases_done"] == 14 and run["cost_usd"] > 0
    rg01 = next(c for c in run["cases"] if c["case_id"] == "RG-01")
    assert (
        rg01["prompt"][0]["role"] == "system" and "release policy" in rg01["prompt"][0]["content"]
    )
    assert rg01["answer"]["decision"] == "block" and rg01["expected"] == {"decision": "go"}
    assert "false alarm" in rg01["scoring"]["fields"]["decision"]["why"]
    board = client.get("/evals/leaderboard").json()["rows"]
    assert board[0]["dataset"] == "release-gate" and board[0]["f1"] == pytest.approx(
        6 / 7, abs=1e-4
    )


def test_errors_count_as_wrong_answers(client, fake):
    fake.update(_answers("judge-calibration", {"JC-01": "boom"}))
    rid = client.post("/evals/runs", json={"dataset": "judge-calibration"}).json()["runs"][0]
    run = _wait(client, rid)
    assert run["status"] == "succeeded"
    assert run["metrics"]["errors"] == 1 and run["metrics"]["fn"] == 1  # JC-01 is a pass
    case = next(c for c in run["cases"] if c["case_id"] == "JC-01")
    assert case["status"] == "error" and "provider error" in case["error"]


def test_per_case_options_and_perfect_multilabel(client, fake):
    fake.update(_answers("test-gaps"))
    rid = client.post("/evals/runs", json={"dataset": "test-gaps"}).json()["runs"][0]
    run = _wait(client, rid)
    assert run["metrics"]["f1"] == 1.0 and run["metrics"]["case_accuracy"] == 1.0


def test_run_all_datasets_and_reject_unknown(client, fake):
    for d in D.all_datasets():
        fake.update(_answers(d))
    r = client.post(
        "/evals/runs", json={"dataset": "all", "provider": "openai", "model": "gpt-6-luna"}
    )
    assert r.status_code == 202 and len(r.json()["runs"]) == 6
    for rid in r.json()["runs"]:
        assert _wait(client, rid)["metrics"]["case_accuracy"] == 1.0
    assert client.post("/evals/runs", json={"dataset": "nope"}).status_code == 422

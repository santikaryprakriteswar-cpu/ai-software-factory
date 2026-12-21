"""AI governance: inventory with owners, controls checked against the repo, audit log."""

import json
from datetime import datetime

from app import db as dbmod
from app.models import AgentRun, AgentSpan, EvalRun


def test_inventory_lists_agents_models_tools_and_skills_with_owners(client):
    r = client.get("/governance").json()
    agents = {a["id"]: a for a in r["agents"]}
    missions = {"supervisor", "developer", "qa", "devops", "evaluator"}
    factory = {"requirements", "architect", "coder", "tester", "reviewer", "pr", "ci"}
    assert set(agents) == missions | factory
    assert all(a["owner"] for a in agents.values())
    # Mission agents hold no write tool; factory agents write only to their worktree branch.
    assert all(not agents[a]["writes"] for a in missions)
    assert {a for a in factory if agents[a]["writes"]} == {"coder", "tester", "pr"}
    assert not any("merge" in t for a in agents.values() for t in a["tools"])
    providers = {m["provider"] for m in r["models"]}
    assert providers == {"anthropic", "bedrock", "openai", "ollama"}
    haiku = next(m for m in r["models"] if m["model"] == "claude-haiku-5-5")
    assert haiku["status"] == "approved" and haiku["owner"] and haiku["review_due"]
    bedrock = next(m for m in r["models"] if m["provider"] == "bedrock")
    assert bedrock["runtime_id"].startswith("us.anthropic.")
    tools = {t["tool"]: t for t in r["tools"]}
    assert (
        tools["read_source"]["effect"] == "read" and "developer" in tools["read_source"]["agents"]
    )
    assert tools["open_incident"]["effect"] == "write" and tools["open_incident"]["agents"] == []
    assert len(r["skills"]) >= 10 and r["skills"][0]["skill"].startswith("/")
    assert r["summary"]["agents"] == 12 and r["summary"]["write_tools"] == 2


def test_controls_are_checked_against_the_repository(client):
    ctl = {c["id"]: c for c in client.get("/governance").json()["controls"]}
    for cid in ("AG-1", "AG-2", "AG-3", "AG-4", "CC-1", "CC-2", "CC-3", "GH-1", "OW-1", "SF-1"):
        assert ctl[cid]["status"] == "pass", (cid, ctl[cid]["evidence"])
    assert ".env" in ctl["AG-2"]["evidence"]
    # No evaluation on record yet: the model control asks for one instead of passing.
    assert ctl["MD-1"]["status"] == "attention"
    assert ctl["DP-1"]["status"] == "declared"


def _add_runs():
    with dbmod.SessionLocal() as db:
        run = AgentRun(
            mission="fix-scheduling-bug",
            title="Fix: back-to-back HelixVM visits rejected",
            goal="g",
            status="succeeded",
            provider="anthropic",
            model_plan="claude-haiku-5-5",
            goal_met=True,
            eval_score=0.9,
            tool_calls=1,
            cost_usd=0.012,
            started_at=datetime(2026, 12, 1, 9),
            finished_at=datetime(2026, 12, 1, 9, 4),
        )
        db.add(run)
        db.flush()
        db.add(
            AgentSpan(
                run_id=run.id,
                seq=1,
                kind="tool",
                agent="developer",
                target="devpulse-mcp",
                name="read_source",
                status="ok",
                started_ms=5000,
                content=json.dumps({"args": {"path": "apps/api/app/routers/telehealth.py"}}),
            )
        )
        for ds in ("bug-localization", "release-gate"):
            db.add(
                EvalRun(
                    dataset=ds,
                    dataset_version="1",
                    provider="anthropic",
                    model_plan="claude-haiku-5-5",
                    model="claude-haiku-5-5",
                    status="succeeded",
                    metrics=json.dumps({"f1": 0.8}),
                    started_at=datetime(2026, 12, 2, 9),
                    finished_at=datetime(2026, 12, 2, 9, 3),
                )
            )
        db.commit()


def test_usage_and_eval_coverage_come_from_real_runs(client):
    _add_runs()
    r = client.get("/governance").json()
    haiku = next(
        m for m in r["models"] if m["model"] == "claude-haiku-5-5" and m["provider"] == "anthropic"
    )
    assert haiku["agent_runs"] == 1 and haiku["goal_met"] == 1
    assert haiku["eval_datasets"] == 2 and haiku["eval_mean_f1"] == 0.8
    dev = next(a for a in r["agents"] if a["id"] == "developer")
    assert dev["tool_calls"] == 1


def test_audit_log_merges_runs_tool_calls_evals_and_actions(client):
    _add_runs()
    client.post("/ops/history")
    ev = client.get("/governance/audit").json()["events"]
    kinds = {e["kind"] for e in ev}
    assert kinds == {"agent", "tool", "eval", "system"}
    assert ev == sorted(ev, key=lambda e: e["at"], reverse=True)
    tool = next(e for e in ev if e["kind"] == "tool")
    assert tool["actor"] == "developer agent" and tool["target"] == "devpulse-mcp.read_source"
    assert "telehealth.py" in tool["detail"]
    assert any(e["action"] == "history loaded" for e in ev)
    only = client.get("/governance/audit", params={"kind": "eval"}).json()["events"]
    assert only and {e["kind"] for e in only} == {"eval"}
    assert client.get("/governance/audit", params={"kind": "nope"}).status_code == 422


def test_downloading_validation_evidence_is_audited(client):
    client.post("/ops/history")
    flow = client.get("/release/flow").json()
    version = next(r["version"] for r in flow["releases"] if r["status"] == "released")
    assert client.get(f"/release/{version}/evidence.md").status_code == 200
    ev = client.get("/governance/audit", params={"kind": "system"}).json()["events"]
    assert any(e["action"] == "validation report downloaded" and version in e["target"] for e in ev)

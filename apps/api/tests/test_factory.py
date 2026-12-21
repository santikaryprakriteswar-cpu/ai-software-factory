"""Software factory end to end: Jira story -> spec sign-off -> design -> code -> tests -> review
loop -> PR -> red CI -> fix -> green CI -> Jira. Scripted models, an in-memory Jira and GitHub,
and a real git repository with a real pytest, ruff and mypy run (no network)."""

import json
import subprocess
import time
from pathlib import Path

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda

from app.agents import llm
from app.factory import github as GH
from app.factory import jira as JI
from app.factory import pipeline as PL
from app.factory import runner as FR
from app.factory import workspace as WS
from app.factory.workspace import Workspace, WorkspaceError

FEATURE = '''"""Visit length rules."""


def visit_minutes(start: int, end: int) -> int:
    """Minutes between two minute-of-day values."""
    if end <= start:
        raise ValueError("end must be after start")
    return end - start
'''

TESTS = '''import pytest

from app.visits import visit_minutes


def test_ac1_length() -> None:
    """AC-1: a 30 minute visit is 30 minutes long."""
    assert visit_minutes(540, 570) == 30


def test_rejects_reversed() -> None:
    """AC-2: an end before the start is rejected."""
    with pytest.raises(ValueError):
        visit_minutes(570, 540)
'''


def _call(name: str, **args) -> dict:
    return {"tool": name, "args": args}


def _script() -> dict[str, list]:
    spec = {
        "user_story": "As a coordinator I want visit lengths so that I can plan the day",
        "scenarios": [
            {
                "id": "AC-1",
                "title": "Length",
                "given": "a visit 09:00-09:30",
                "when": "length is asked",
                "then": "30 minutes",
            },
            {
                "id": "AC-2",
                "title": "Reversed",
                "given": "end before start",
                "when": "length is asked",
                "then": "an error",
            },
        ],
        "out_of_scope": ["UI"],
        "open_questions": [],
        "risk": "low",
        "risk_reason": "No patient data changes",
    }
    design = {
        "summary": "Add app/visits.py with visit_minutes().",
        "files": [{"path": "apps/api/app/visits.py", "change": "new function"}],
        "api_contract": "None (library function)",
        "data_changes": "None",
        "test_plan": [
            {"scenario_id": "AC-1", "test_name": "test_ac1_length", "file": "tests/test_visits.py"},
            {
                "scenario_id": "AC-2",
                "test_name": "test_rejects_reversed",
                "file": "tests/test_visits.py",
            },
        ],
        "risks": [],
    }
    return {
        "requirements": [spec],
        "architect": [
            _call("read_file", path="apps/api/app/core.py"),
            "Design: add app/visits.py.",
            design,
        ],
        "coder": [
            _call("write_file", path="apps/api/app/visits.py", content=FEATURE),
            _call("write_file", path=".github/workflows/ci.yml", content="hacked"),
            "Added visit_minutes().",
            "Round 2: tightened the error message.",  # after the review
            _call(
                "edit_file",
                path="apps/api/app/visits.py",
                old_text='"""Visit length rules."""',
                new_text='"""Visit length rules (minutes)."""',
            ),
            "Fixed the CI failure.",  # after red CI
        ],
        "tester": [
            _call("write_file", path="apps/api/tests/test_visits.py", content=TESTS),
            _call("run_tests", keyword="visits"),
            "Two tests, both pass.",
            "No changes needed.",
        ],
        "reviewer": [
            "Read scheduling and the tests; one finding.",
            {
                "verdict": "request_changes",
                "summary": "Message unclear",
                "findings": [
                    {
                        "severity": "major",
                        "file": "apps/api/app/visits.py",
                        "comment": "Say which value is wrong",
                    }
                ],
            },
            "Looks good now.",
            {"verdict": "approve", "summary": "Good", "findings": []},
        ],
        "pr": [{"title": "Add visit length rule", "summary": "- Adds visit_minutes()"}],
    }


class Fake(BaseChatModel):
    role: str
    queue: dict
    model: str = "claude-sonnet-5-5"

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kw):  # type: ignore[override]
        return self

    def with_structured_output(self, schema, **kw):  # type: ignore[override]
        return self | RunnableLambda(lambda m: schema.model_validate_json(m.content))

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        q = self.queue.setdefault(self.role, [])
        item = q.pop(0) if q else "Done."
        if isinstance(item, dict) and "tool" in item:
            msg = AIMessage(
                content="",
                tool_calls=[
                    {"name": item["tool"], "args": item["args"], "id": f"c{time.time_ns()}"}
                ],
            )
        elif isinstance(item, dict):
            msg = AIMessage(content=json.dumps(item))
        else:
            msg = AIMessage(content=item)
        msg.usage_metadata = {"input_tokens": 500, "output_tokens": 100, "total_tokens": 600}
        msg.response_metadata = {"model_name": self.model}
        return ChatResult(generations=[ChatGeneration(message=msg)])


class FakeJira:
    allow_write = True
    default_key = ""
    issue_type = "Story"

    def __init__(self) -> None:
        self.comments: list[tuple[str, str]] = []
        self.moves: list[str] = []

    def ready(self):
        return True, "fake"

    def issue(self, key):
        return {
            "key": key,
            "summary": "Visit length rule",
            "type": self.issue_type,
            "status": "To Do",
            "labels": [],
            "description": "Acceptance: lengths in minutes; reject reversed.",
            "url": f"https://jira.local/browse/{key}",
        }

    def open_stories(self, limit=30):
        return [self.issue("HVM-7")]

    def comment(self, key, text):
        self.comments.append((key, text))

    def transition(self, key, names):
        self.moves.append((key, names[0]))
        return names[0]


class FakeGitHub:
    def __init__(self) -> None:
        self.prs: list[dict] = []
        self.polls = 0
        self.shas: list[str] = []

    def ready(self):
        return True, "acme/helixvm"

    def open_pr(self, head, base, title, body, draft):
        self.prs.append({"head": head, "base": base, "title": title, "body": body, "draft": draft})
        return {"number": 42, "url": "https://github.com/acme/helixvm/pull/42", "updated": False}

    def checks(self, sha):
        self.polls += 1
        if sha not in self.shas:
            self.shas.append(sha)
        first = self.shas.index(sha) == 0
        if self.polls == 1:
            return [
                {
                    "id": 1,
                    "name": "API",
                    "status": "in_progress",
                    "conclusion": None,
                    "url": "",
                    "app": "github-actions",
                }
            ]
        return [
            {
                "id": 1,
                "name": "API",
                "status": "completed",
                "conclusion": "failure" if first else "success",
                "url": "",
                "app": "github-actions",
            }
        ]

    def failed_log(self, check):
        return "E   AssertionError: docstring check"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture()
def repo(tmp_path) -> Path:
    """A small git repo shaped like this one (apps/api with app/ and tests/), with an origin."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    root = tmp_path / "repo"
    api = root / "apps" / "api"
    (api / "app").mkdir(parents=True)
    (api / "tests").mkdir()
    (api / "app" / "__init__.py").write_text("")
    (api / "app" / "core.py").write_text('def ping() -> str:\n    return "pong"\n')
    (api / "tests" / "test_core.py").write_text(
        'from app.core import ping\n\n\ndef test_ping() -> None:\n    assert ping() == "pong"\n'
    )
    (api / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\npythonpath = ["."]\n'
        "[tool.ruff]\nline-length = 100\n"
    )
    (root / "AGENTS.md").write_text("Keep changes small. Tests for every rule.\n")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text("name: CI\n")
    _git(root.parent, "init", "-q", "-b", "main", str(root))
    _git(root, "config", "user.email", "dev@example.com")
    _git(root, "config", "user.name", "Dev")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    _git(root, "remote", "add", "origin", str(origin))
    _git(root, "push", "-q", "origin", "main")
    return root


@pytest.fixture()
def factory(monkeypatch, repo):
    queue = _script()
    jira, gh = FakeJira(), FakeGitHub()
    monkeypatch.setattr(
        llm,
        "MODEL_OVERRIDE",
        lambda role, plan: Fake(role=role, queue=queue, model=plan.model_for(role)),
    )
    monkeypatch.setattr(JI, "OVERRIDE", jira)
    monkeypatch.setattr(GH, "OVERRIDE", gh)
    monkeypatch.setattr(WS, "REPO_ROOT", repo)
    monkeypatch.setattr(FR, "REPO_ROOT", repo)
    monkeypatch.setattr(PL, "REPO_ROOT", repo)
    base = PL.cfg()
    monkeypatch.setattr(PL, "cfg", lambda: {**base, "ci_poll_s": 0.01})
    return {"jira": jira, "gh": gh, "repo": repo, "queue": queue}


def _wait(client, fid: int, statuses: tuple[str, ...], tries: int = 1200) -> dict:
    for _ in range(tries):
        run = client.get(f"/factory/runs/{fid}").json()
        if run["status"] in statuses:
            return run
        if run["status"] == "failed":
            raise AssertionError(run["error"])
        time.sleep(0.05)
    raise AssertionError(f"run stuck at {run['status']} / {run['stage']}")


def test_story_to_pull_request(client, factory):
    cfg = client.get("/factory/config").json()
    assert cfg["can_start"] and len(cfg["agents"]) == 7
    assert client.get("/factory/stories").json()["stories"][0]["key"] == "HVM-7"

    fid = client.post(
        "/factory/runs", json={"issue_key": "HVM-7", "provider": "anthropic", "model": "mix"}
    ).json()["id"]
    run = _wait(client, fid, ("awaiting_approval",))
    spec = run["artifacts"]["spec"]
    assert [s["id"] for s in spec["scenarios"]] == ["AC-1", "AC-2"]
    assert run["artifacts"]["stages"]["requirements"]["status"] == "done"
    assert run["branch"] == ""  # nothing is written before the sign-off

    assert (
        client.post(f"/factory/runs/{fid}/approve", json={"approver": "Santi (PO)"}).status_code
        == 202
    )
    run = _wait(client, fid, ("succeeded",))
    art = run["artifacts"]

    # Review loop: changes requested in round 1, approved in round 2.
    assert run["review_rounds"] == 2 and len(art["rounds"]) == 2
    assert art["rounds"][0]["gate"]["ok"] is False and art["rounds"][1]["gate"]["ok"] is True
    last = art["rounds"][-1]
    assert last["tests"]["exit_code"] == 0 and last["tests"]["passed"] == 3
    assert last["lint"]["ok"], last["lint"]
    assert all(t["tests"] for t in last["traceability"])
    # The agent's write to the CI workflow was refused.
    assert "hacked" not in (factory["repo"] / ".github/workflows/ci.yml").read_text()

    # PR opened (not draft) with the traceability table, CI went red once, was fixed, then green.
    pr = factory["gh"].prs[0]
    assert pr["title"].startswith("HVM-7: ") and not pr["draft"]
    assert "AC-1" in pr["body"] and "test_rejects_reversed" in pr["body"]
    assert "Santi (PO)" in pr["body"]
    assert run["pr_url"].endswith("/pull/42") and run["ci_status"] == "success"
    assert run["ci_fixes"] == 1 and len(factory["gh"].shas) == 2
    branch = run["branch"]
    assert branch.startswith("factory/HVM-7-")
    assert _git(factory["repo"].parent / "origin.git", "rev-parse", branch) == factory["gh"].shas[1]

    # Jira: comment with the PR and the scenario -> test list, moved to In Review.
    key, text = factory["jira"].comments[0]
    assert key == "HVM-7" and "pull/42" in text and "AC-2" in text
    assert factory["jira"].moves == [("HVM-7", "In Progress"), ("HVM-7", "In Review")]

    # Same run in Agent Trace, with goal met and cost per factory agent.
    ar = client.get(f"/agents/runs/{run['agent_run_id']}").json()
    assert ar["status"] == "succeeded" and ar["goal_met"]
    assert {a["id"] for a in run["agents"] if a["llm_calls"]} >= {
        "requirements",
        "architect",
        "coder",
        "tester",
        "reviewer",
        "pr",
    }
    assert "visit_minutes" in client.get(f"/factory/runs/{fid}/patch").text
    audit = client.get("/governance/audit").json()
    assert any("factory spec approved" in json.dumps(e) for e in audit.get("events", audit))


def test_local_rehearsal_does_not_push_or_touch_jira(client, factory):
    fid = client.post(
        "/factory/runs",
        json={"issue_key": "HVM-7", "provider": "anthropic", "model": "mix", "push": False},
    ).json()["id"]
    _wait(client, fid, ("awaiting_approval",))
    client.post(f"/factory/runs/{fid}/approve", json={"approver": "Santi"})
    run = _wait(client, fid, ("succeeded",))
    assert factory["gh"].prs == [] and factory["jira"].comments == []
    assert run["artifacts"]["stages"]["ci"]["status"] == "skipped"
    assert run["artifacts"]["pr"]["pushed"] is False and "AC-1" in run["artifacts"]["pr"]["body"]


def test_spec_sent_back_then_rejected(client, factory):
    factory["queue"]["requirements"].append(factory["queue"]["requirements"][0])
    fid = client.post(
        "/factory/runs", json={"issue_key": "HVM-7", "provider": "anthropic", "model": "mix"}
    ).json()["id"]
    _wait(client, fid, ("awaiting_approval",))
    assert (
        client.post(f"/factory/runs/{fid}/revise", json={"notes": "Add a UI scenario"}).status_code
        == 202
    )
    for _ in range(400):
        run = client.get(f"/factory/runs/{fid}").json()
        if run["status"] == "awaiting_approval" and run["artifacts"].get("spec_history"):
            break
        time.sleep(0.05)
    assert run["artifacts"]["spec_history"][0]["notes"] == "Add a UI scenario"
    assert (
        client.post(f"/factory/runs/{fid}/reject", json={"notes": "Not this sprint"}).status_code
        == 200
    )
    run = client.get(f"/factory/runs/{fid}").json()
    assert run["status"] == "rejected" and factory["gh"].prs == []
    assert (
        client.post(f"/factory/runs/{fid}/approve", json={"approver": "Santi"}).status_code == 409
    )


def test_cannot_start_without_jira(client, monkeypatch):
    monkeypatch.setattr(llm, "MODEL_OVERRIDE", lambda role, plan: None)

    class NoJira(FakeJira):
        def ready(self):
            return False, "Set JIRA_BASE_URL"

    monkeypatch.setattr(JI, "OVERRIDE", NoJira())
    r = client.post(
        "/factory/runs",
        json={"issue_key": "HVM-7", "provider": "anthropic", "model": "mix", "push": False},
    )
    assert r.status_code == 409 and "JIRA_BASE_URL" in r.json()["detail"]
    assert client.post("/factory/runs", json={"issue_key": "bad key"}).status_code == 422


def test_workspace_guards(repo, monkeypatch):
    monkeypatch.setattr(WS, "REPO_ROOT", repo)
    ws = Workspace.create(99, "HVM-1", "Guard check", fetch=False)
    assert ws.branch == "factory/HVM-1-guard-check"
    for bad in ("../outside.txt", ".env", ".github/workflows/ci.yml", "AGENTS.md"):
        with pytest.raises(WorkspaceError):
            ws.write_file(bad, "x")
    assert "ERROR" in ws.tools(("read_file",))[0].invoke({"path": "../../etc/passwd"})
    assert ws.read_file("./apps/api/app/core.py").strip().endswith('return "pong"')
    with pytest.raises(WorkspaceError):
        ws.edit_file("apps/api/app/core.py", "missing text", "x")
    with pytest.raises(WorkspaceError):
        Workspace(1, ws.path, "main", ws.base_sha, repo).push()


def test_gate_rules():
    green = {"exit_code": 0, "failed": 0, "errors": 0}
    trace = [{"scenario": "AC-1", "tests": ["t"]}, {"scenario": "AC-2", "tests": []}]
    ok, why = PL.gate(green, {"ok": True}, trace, {"verdict": "approve", "findings": []})
    assert not ok and "AC-2" in why[0]
    ok, why = PL.gate(
        green, {"ok": True}, trace[:1], {"verdict": "approve", "findings": [{"severity": "major"}]}
    )
    assert not ok and "major" in why[0]
    assert PL.gate(green, {"ok": True}, trace[:1], {"verdict": "approve", "findings": []})[0]
    assert GH.ci_state([]) == "none"
    assert (
        GH.ci_state(
            [
                {"status": "completed", "conclusion": "success"},
                {"status": "queued", "conclusion": None},
            ]
        )
        == "pending"
    )


def test_jira_text_round_trip():
    doc = JI.adf("Intro line\n\n- one\n- two\n\nhttps://example.com/x")
    assert doc["content"][1]["type"] == "bulletList"
    text = JI.adf_to_text(doc)
    assert "Intro line" in text and "- two" in text and "https://example.com/x" in text


def test_github_ci_reads_actions_runs(monkeypatch):
    gh = GH.GitHub()
    calls = []

    def fake(method, path, body=None, **kw):
        calls.append(path)
        if "/actions/runs?head_sha=abc" in path:
            return {
                "workflow_runs": [
                    {
                        "id": 1,
                        "name": "CI",
                        "status": "completed",
                        "conclusion": "failure",
                        "html_url": "u1",
                    },
                    {
                        "id": 3,
                        "name": "CI",
                        "status": "completed",
                        "conclusion": "success",
                        "html_url": "u3",
                    },  # a re-run wins
                    {"id": 2, "name": "Jira Sync", "status": "in_progress", "conclusion": None},
                ]
            }
        if path.endswith("/runs/1/jobs"):
            return {
                "jobs": [
                    {"id": 7, "name": "API", "conclusion": "failure"},
                    {"id": 8, "name": "Web", "conclusion": "success"},
                ]
            }
        if path.endswith("/jobs/7/logs"):
            return "FAILED tests/test_x.py::test_y"
        raise AssertionError(path)

    monkeypatch.setattr(gh, "_req", fake)
    checks = gh.checks("abc")
    assert [(c["name"], c["id"]) for c in checks] == [("CI", 3), ("Jira Sync", 2)]
    assert GH.ci_state(checks) == "pending"
    log = gh.failed_log({"id": 1})
    assert "job: API" in log and "test_y" in log and not any("/jobs/8/" in c for c in calls)


def test_draft_pr_falls_back_to_wip_on_free_plans(monkeypatch):
    gh = GH.GitHub()
    sent = []

    def fake(method, path, body=None, **kw):
        if method == "GET":
            return []
        sent.append(body)
        if body["draft"]:
            raise GH.GitHubError("GitHub POST -> 422: Draft pull requests are not supported")
        return {"number": 5, "html_url": "https://github.com/a/b/pull/5"}

    monkeypatch.setattr(gh, "_req", fake)
    monkeypatch.setattr(gh, "repo", "a/b")
    res = gh.open_pr("factory/HVM-1-x", "main", "HVM-1: x", "body", draft=True)
    assert res["number"] == 5 and sent[-1]["title"] == "WIP: HVM-1: x" and not sent[-1]["draft"]


def test_read_only_jira_sends_nothing_but_keeps_the_comment(client, factory):
    factory["jira"].allow_write = False
    fid = client.post(
        "/factory/runs", json={"issue_key": "HVM-7", "provider": "anthropic", "model": "mix"}
    ).json()["id"]
    _wait(client, fid, ("awaiting_approval",))
    client.post(f"/factory/runs/{fid}/approve", json={"approver": "Santi"})
    run = _wait(client, fid, ("succeeded",))
    assert factory["jira"].comments == [] and factory["jira"].moves == []
    assert factory["gh"].prs  # GitHub side unaffected
    art = run["artifacts"]
    assert art["jira"]["read_only"] and "pull/42" in art["jira"]["comment"]
    assert art["stages"]["jira"]["status"] == "skipped"
    assert "JIRA_ALLOW_WRITE" in art["stages"]["jira"]["note"]


def _jira_env(monkeypatch, **kw):
    base = {
        "JIRA_BASE_URL": "https://helix-vm.atlassian.net",
        "JIRA_EMAIL": "me@example.com",
        "JIRA_API_TOKEN": "tok",
        "JIRA_PROJECT_KEY": "ASF",
        "JIRA_CLOUD_ID": "",
        "JIRA_TOKEN_SCOPED": "",
        "JIRA_ALLOW_WRITE": "",
        "JIRA_ISSUE_KEY": "",
    }
    for k, v in {**base, **kw}.items():
        monkeypatch.setenv(k, v)


def test_jira_scoped_token_uses_the_atlassian_api_gateway(monkeypatch):
    _jira_env(
        monkeypatch, JIRA_TOKEN_SCOPED="true", JIRA_ALLOW_WRITE="false", JIRA_ISSUE_KEY="asf-1"
    )
    seen = []

    class Resp:
        def __init__(self, status, body):
            self.status_code, self._body = status, body
            self.content = json.dumps(body).encode()
            self.text = json.dumps(body)

        def json(self):
            return self._body

        def raise_for_status(self):
            pass

    def fake_get(url, timeout):
        seen.append(("tenant", url))
        return Resp(200, {"cloudId": "c-123"})

    def fake_request(method, url, json=None, auth=None, headers=None, timeout=None):
        seen.append((method, url))
        if "/search/jql" in url:
            return Resp(200, {"issues": []})
        return Resp(
            200,
            {
                "key": "ASF-1",
                "fields": {
                    "summary": "First story",
                    "issuetype": {"name": "Story"},
                    "status": {"name": "To Do"},
                },
            },
        )

    monkeypatch.setattr(JI.httpx, "get", fake_get)
    monkeypatch.setattr(JI.httpx, "request", fake_request)
    j = JI.Jira()
    ok, detail = j.ready()
    assert ok and "scoped token" in detail and "read-only" in detail
    assert j.default_key == "ASF-1" and j.project == "ASF" and not j.allow_write
    stories = j.open_stories()
    # The default story is listed first even when the search does not return it.
    assert stories[0]["key"] == "ASF-1"
    assert stories[0]["url"] == "https://helix-vm.atlassian.net/browse/ASF-1"
    assert seen[0] == ("tenant", "https://helix-vm.atlassian.net/_edge/tenant_info")
    assert seen[1] == ("POST", "https://api.atlassian.com/ex/jira/c-123/rest/api/3/search/jql")
    assert seen[2][1].startswith("https://api.atlassian.com/ex/jira/c-123/rest/api/3/issue/ASF-1")
    with pytest.raises(JI.JiraError, match="JIRA_ALLOW_WRITE=false"):
        j.comment("ASF-1", "hello")
    assert len(seen) == 3  # nothing was sent


def test_jira_classic_token_and_given_cloud_id(monkeypatch):
    _jira_env(monkeypatch)
    j = JI.Jira()
    assert j.api_root() == "https://helix-vm.atlassian.net" and j.allow_write
    _jira_env(monkeypatch, JIRA_TOKEN_SCOPED="true", JIRA_CLOUD_ID="abc")
    assert JI.Jira().api_root() == "https://api.atlassian.com/ex/jira/abc"


BUGGY = '''"""Visit length rules."""


def visit_minutes(start: int, end: int) -> int:
    """Minutes between two minute-of-day values."""
    return end - start + 1
'''

BUG_TESTS = '''from app.visits import visit_minutes


def test_ac1_exact_length() -> None:
    """AC-1: a 09:00-09:30 visit is 30 minutes, not 31."""
    assert visit_minutes(540, 570) == 30


def test_ac2_zero_length() -> None:
    """AC-2: a visit that ends when it starts is 0 minutes."""
    assert visit_minutes(540, 540) == 0
'''


def test_bug_is_reproduced_with_a_failing_test_before_the_fix(client, factory):
    repo = factory["repo"]
    (repo / "apps/api/app/visits.py").write_text(BUGGY)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "visits")
    factory["jira"].issue_type = "Bug"
    q = factory["queue"]
    q["architect"] = ["Fix the off-by-one in visit_minutes.", q["architect"][2]]
    q["tester"] = [
        _call("write_file", path="apps/api/tests/test_visits.py", content=BUG_TESTS),
        "AC-1 and AC-2 fail on the current code.",
        "Tests unchanged.",
    ]
    q["coder"] = [
        _call(
            "edit_file",
            path="apps/api/app/visits.py",
            old_text="end - start + 1",
            new_text="end - start",
        ),
        "Removed the off-by-one.",
    ]
    q["reviewer"] = q["reviewer"][2:]
    fid = client.post(
        "/factory/runs",
        json={"issue_key": "HVM-7", "provider": "anthropic", "model": "mix", "push": False},
    ).json()["id"]
    _wait(client, fid, ("awaiting_approval",))
    client.post(f"/factory/runs/{fid}/approve", json={"approver": "Santi"})
    run = _wait(client, fid, ("succeeded",))
    art = run["artifacts"]
    rep = art["reproduce"]
    assert rep["reproduced"] and {f.split("::")[-1] for f in rep["failing_before_fix"]} == {
        "test_ac1_exact_length",
        "test_ac2_zero_length",
    }
    assert art["stages"]["reproduce"]["status"] == "done"
    last = art["rounds"][-1]
    assert last["tests"]["failed"] == 0 and last["gate"]["ok"]
    assert "Bug reproduced first" in art["pr"]["body"]
    log = _git(repo, "log", "--format=%s", run["branch"])
    assert log.splitlines()[1].endswith("add failing regression test")


def test_story_skips_the_reproduce_step(client, factory):
    fid = client.post(
        "/factory/runs",
        json={"issue_key": "HVM-7", "provider": "anthropic", "model": "mix", "push": False},
    ).json()["id"]
    _wait(client, fid, ("awaiting_approval",))
    client.post(f"/factory/runs/{fid}/approve", json={"approver": "Santi"})
    run = _wait(client, fid, ("succeeded",))
    assert run["artifacts"]["stages"]["reproduce"]["status"] == "skipped"
    assert "reproduce" not in run["artifacts"]


def test_bug_gate_needs_a_reproduction():
    green = {"exit_code": 0, "failed": 0, "errors": 0}
    ok, why = PL.gate(
        green,
        {"ok": True},
        [{"scenario": "AC-1", "tests": ["t"]}],
        {"verdict": "approve", "findings": []},
        {"reproduced": False},
    )
    assert not ok and "not reproduced" in why[0]

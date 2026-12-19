"""Live DORA keys from GitHub (mocked GitHub REST API)."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.ops import github as G

NOW = datetime.now(UTC).replace(microsecond=0)


def iso(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


def run(i, sha, msg, hours_ago, *, name="CI", branch="main", event="push", ok=True):
    return {
        "id": i,
        "name": name,
        "head_branch": branch,
        "event": event,
        "status": "completed",
        "conclusion": "success" if ok else "failure",
        "head_sha": sha,
        "head_commit": {"message": msg, "timestamp": iso(hours_ago + 1)},
        "run_started_at": iso(hours_ago + 0.2),
        "created_at": iso(hours_ago + 0.2),
        "updated_at": iso(hours_ago),
        "html_url": f"https://github.com/acme/helixvm/actions/runs/{i}",
        "actor": {"login": "dev1"},
    }


RUNS = [
    run(1, "a" * 40, "HVM-1418: enforce GLP-1 age floor (#41)", 200),
    run(2, "b" * 40, "CIR-2153: partner referral age check (#42)", 120),
    run(3, "c" * 40, 'Revert "CIR-2153: partner referral age check (#42)"', 118),
    run(4, "d" * 40, "HVM-1412: allow back-to-back visits (#43)", 30),
    run(5, "e" * 40, "wip", 20, branch="feature/x", event="pull_request"),
    run(6, "f" * 40, "HVM-1474: leap day (#44)", 10, ok=False),
    run(7, "9" * 40, "nightly", 5, name="Engineering Metrics"),
]
PRS = {"a": 41, "b": 42, "d": 43}
FIRST_COMMIT_HOURS = {41: 230, 42: 150, 43: 54}  # first PR commit, hours ago


def handler(req: httpx.Request) -> httpx.Response:
    p = req.url.path.removeprefix("/repos/acme/helixvm")
    if p == "":
        return httpx.Response(200, json={"default_branch": "main"})
    if p == "/actions/runs":
        assert req.url.params["created"].startswith(">=")
        return httpx.Response(200, json={"workflow_runs": RUNS})
    if p.startswith("/commits/") and p.endswith("/pulls"):
        sha = p.split("/")[2]
        n = PRS.get(sha[0])
        body = (
            [{"number": n, "title": f"PR {n}", "merged_at": iso(1), "html_url": "u"}] if n else []
        )
        return httpx.Response(200, json=body)
    if p.startswith("/pulls/") and p.endswith("/commits"):
        n = int(p.split("/")[2])
        h = FIRST_COMMIT_HOURS[n]
        return httpx.Response(
            200,
            json=[
                {"commit": {"author": {"date": iso(h)}}},
                {"commit": {"author": {"date": iso(h - 5)}}},
            ],
        )
    if p == "/issues":
        assert req.url.params["labels"] == "incident"
        return httpx.Response(
            200,
            json=[
                {
                    "number": 7,
                    "title": "Partner referrals 500",
                    "created_at": iso(119),
                    "closed_at": iso(117),
                    "html_url": "i7",
                },
                {
                    "number": 8,
                    "title": "Video latency",
                    "created_at": iso(3),
                    "closed_at": None,
                    "html_url": "i8",
                },
                {
                    "number": 9,
                    "title": "PR",
                    "created_at": iso(3),
                    "pull_request": {},
                    "closed_at": None,
                },
            ],
        )
    return httpx.Response(404)


@pytest.fixture()
def github(monkeypatch):
    s = G.get_settings()
    monkeypatch.setattr(s, "github_token", "t")
    monkeypatch.setattr(s, "github_repository", "acme/helixvm")
    monkeypatch.setattr(s, "deploy_workflow_name", "CI")
    monkeypatch.setattr(
        G, "_client", lambda headers: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    G.reset_cache()
    yield
    G.reset_cache()


def test_live_dora_from_github(client, github):
    body = client.get("/ops/devops", params={"days": 30}).json()
    assert body["configured"] and not body.get("error")
    d = body["dora"]
    # Deployments: successful CI pushes to main only (not the PR run, failed run, other workflow).
    assert d["deployments"] == 4
    shas = [x["sha"][0] for x in d["deploys"]]
    assert shas == ["d", "c", "b", "a"]  # newest first
    # The revert undid deploy b: one failed change out of four; the revert itself is rework.
    by = {x["sha"][0]: x for x in d["deploys"]}
    assert by["b"]["failed"] and "undone by ccccccc" in by["b"]["failed_because"]
    assert by["c"]["remediation"] and not by["c"]["failed"]
    assert d["change_fail_rate"] == 0.25 and d["deployment_rework_rate"] == 0.25
    # Lead time from the PR's first commit: a 30h, b 30h, d 24h; c has no PR -> 1h commit time.
    assert by["a"]["lead_time_hours"] == 30 and by["a"]["pr"]["number"] == 41
    assert by["d"]["lead_time_hours"] == 24
    assert by["c"]["pr"] is None and by["c"]["lead_time_hours"] == 1
    assert d["lead_time_hours"] == 27.0
    # Recovery from incident issues: one closed after 2h, one still open; PRs ignored.
    assert d["recovery_time_hours"] == 2.0 and d["open_incidents"] == 1 and d["incidents"] == 2
    assert d["tiers"]["recovery_time"] == "high" and d["tiers"]["lead_time"] == "high"
    assert d["overall_tier"] == "medium"  # weakest link: 25% change fail rate
    assert body["metrics"]["runs"] == 7 and body["runs"][0]["id"] == 7


def test_bad_token_explains_itself(client, monkeypatch, github):
    monkeypatch.setattr(
        G,
        "_client",
        lambda headers: httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(401))
        ),
    )
    body = client.get("/ops/devops", params={"fresh": True}).json()
    assert body["configured"] and "invalid or expired" in body["error"] and body["dora"] is None


@pytest.mark.parametrize(
    ("msg", "yes"),
    [
        ('Revert "x"', True),
        ("hotfix: null check", True),
        ("Rollback deploy 41", True),
        ("[hotfix] payer timeout", True),
        ("Add revert button to admin", False),
        ("HVM-1412: overlaps", False),
    ],
)
def test_remediation_commits(msg, yes):
    assert G.is_remediation(msg) is yes

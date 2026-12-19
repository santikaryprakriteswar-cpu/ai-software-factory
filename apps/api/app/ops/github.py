"""Live delivery data from GitHub: pipeline runs plus the four DORA keys, read-only.

What counts as what (all configurable in .env):
  * Deployment    = a successful run of DEPLOY_WORKFLOW_NAME on the default branch, from a push.
  * Lead time     = first commit of the PR that shipped it -> that deployment finished.
                    (No PR: the pushed commit's own timestamp.)
  * Failed change = a deployment that a later deployment had to undo: the later head commit is
                    a revert, hotfix or rollback. The undoing deployment counts as rework.
  * Recovery      = GitHub issues labelled GITHUB_INCIDENT_LABEL: opened -> closed.
Nothing is stored; the screen reads GitHub on demand (cached for a few minutes).
"""

import asyncio
import re
import time
from datetime import UTC, datetime, timedelta
from statistics import median
from types import SimpleNamespace
from typing import Any

import httpx

from app.config import get_settings
from app.ops import dora as D

API = "https://api.github.com"
CACHE_S = 300
MAX_LEAD_LOOKUPS = 40
REMEDIATION = re.compile(r"^\s*(revert\b|hotfix\b|rollback\b|roll back\b)|\[hotfix\]", re.I)

_cache: dict[tuple, tuple[float, dict]] = {}


def reset_cache() -> None:
    _cache.clear()


def _parse(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


def delivery_metrics(runs: list[dict], deploy_workflow: str) -> dict:
    """Pipeline health over the runs fetched (all workflows)."""
    done = [r for r in runs if r.get("status") == "completed"]
    ok = [r for r in done if r.get("conclusion") == "success"]
    durations = []
    for r in done:
        start, end = _parse(r.get("run_started_at")), _parse(r.get("updated_at"))
        if start and end:
            durations.append((end - start).total_seconds() / 60)
    deploy_runs = [r for r in done if r.get("name") == deploy_workflow]
    deploy_ok = sum(1 for r in deploy_runs if r.get("conclusion") == "success")
    return {
        "runs": len(done),
        "success_rate": round(len(ok) / len(done), 3) if done else None,
        "median_duration_min": round(median(durations), 1) if durations else None,
        "deploy_workflow_runs": len(deploy_runs),
        "deploy_workflow_success_rate": (
            round(deploy_ok / len(deploy_runs), 3) if deploy_runs else None
        ),
    }


def is_remediation(message: str) -> bool:
    return bool(REMEDIATION.search(message or ""))


def classify(deploys: list[dict]) -> None:
    """Marks failed changes and rework in place. `deploys` is oldest first."""
    for d in deploys:
        d["failed"] = False
        d["failed_because"] = ""
    for i, d in enumerate(deploys):
        d["remediation"] = is_remediation(d["message"])
        if d["remediation"] and i > 0:
            prev = deploys[i - 1]
            prev["failed"] = True
            prev["failed_because"] = f"undone by {d['sha'][:7]}: {d['message'][:60]}"


class GitHubError(Exception):
    HINTS = {
        401: "the token is invalid or expired",
        403: "the token lacks read access to Actions, Contents, Pull requests or Issues, "
        "or the rate limit was hit",
        404: "repository not found, or the token can't see it",
    }

    def __init__(self, status: int, path: str):
        hint = self.HINTS.get(status, "request failed")
        super().__init__(f"GitHub API {status} on {path or '/'}: {hint}")
        self.status = status


class _GitHub:
    def __init__(self, client: httpx.AsyncClient, repo: str):
        self.c, self.repo = client, repo
        self.calls = 0

    async def get(self, path: str, **params: Any) -> Any:
        self.calls += 1
        r = await self.c.get(f"{API}/repos/{self.repo}{path}", params=params)
        if r.status_code != 200:
            raise GitHubError(r.status_code, path)
        return r.json()

    async def pages(self, path: str, key: str | None, pages: int = 3, **params: Any) -> list:
        out: list = []
        for page in range(1, pages + 1):
            body = await self.get(path, per_page=100, page=page, **params)
            items = body[key] if key else body
            out.extend(items)
            if len(items) < 100:
                break
        return out


async def _lead_start(gh: _GitHub, d: dict) -> tuple[datetime | None, dict | None]:
    """First commit time of the PR that shipped this commit, else the commit's own time."""
    try:
        pulls = await gh.get(f"/commits/{d['sha']}/pulls")
    except GitHubError:
        pulls = []
    pr = next((p for p in pulls if p.get("merged_at")), None)
    if not pr:
        return _parse(d.get("committed_at")), None
    commits = await gh.get(f"/pulls/{pr['number']}/commits", per_page=100)
    times = [
        t
        for c in commits
        if (t := _parse(((c.get("commit") or {}).get("author") or {}).get("date")))
    ]
    info = {"number": pr["number"], "title": pr.get("title", ""), "url": pr.get("html_url")}
    return (min(times) if times else _parse(pr.get("created_at"))), info


def _hours(a: datetime | None, b: datetime | None) -> float | None:
    return round(D._hours(a, b), 2) if a and b else None


async def live_dora(
    client: httpx.AsyncClient, repo: str, workflow: str, label: str, days: int
) -> tuple[list[dict], dict]:
    gh = _GitHub(client, repo)
    since = datetime.now(UTC) - timedelta(days=days)
    runs = await gh.pages("/actions/runs", "workflow_runs", created=f">={since.date()}")
    branch = (await gh.get("")).get("default_branch", "main")

    deploy_runs = sorted(
        (
            r
            for r in runs
            if r.get("name") == workflow
            and r.get("head_branch") == branch
            and r.get("event") in ("push", "workflow_dispatch")
            and r.get("conclusion") == "success"
        ),
        key=lambda r: r.get("updated_at") or "",
    )
    deploys = [
        {
            "run_id": r["id"],
            "sha": r.get("head_sha", ""),
            "message": ((r.get("head_commit") or {}).get("message") or "").split("\n")[0][:120],
            "committed_at": (r.get("head_commit") or {}).get("timestamp"),
            "deployed_at": r.get("updated_at"),
            "url": r.get("html_url"),
            "pr": None,
            "first_commit_at": None,
            "lead_time_hours": None,
        }
        for r in deploy_runs
    ]
    classify(deploys)

    sem = asyncio.Semaphore(5)

    async def lead(d: dict) -> None:
        async with sem:
            start, pr = await _lead_start(gh, d)
        d["pr"] = pr
        d["first_commit_at"] = start.isoformat() if start else None
        d["lead_time_hours"] = _hours(start, _parse(d["deployed_at"]))

    await asyncio.gather(*(lead(d) for d in deploys[-MAX_LEAD_LOOKUPS:]))

    issues = await gh.pages(
        "/issues", None, pages=2, labels=label, state="all", since=since.isoformat()
    )
    incidents = []
    for i in issues:
        opened = _parse(i.get("created_at"))
        if "pull_request" in i or not opened or opened < since:
            continue
        closed = _parse(i.get("closed_at"))
        incidents.append(
            {
                "number": i["number"],
                "title": i.get("title", ""),
                "opened_at": i.get("created_at"),
                "closed_at": i.get("closed_at"),
                "hours": _hours(opened, closed),
                "url": i.get("html_url"),
            }
        )

    rows = []
    for d in deploys:
        fc = _parse(d["first_commit_at"])
        rows.append(
            SimpleNamespace(
                environment="production",
                deployed_at=_naive(_parse(d["deployed_at"]) or since),
                first_commit_at=_naive(fc) if fc else None,
                caused_failure=d["failed"],
                unplanned=d["remediation"],
            )
        )
    inc_rows = []
    for i in incidents:
        c = _parse(i["closed_at"])
        inc_rows.append(
            SimpleNamespace(
                opened_at=_naive(_parse(i["opened_at"]) or since),
                resolved_at=_naive(c) if c else None,
            )
        )
    keys = D.dora(rows, inc_rows, days)  # type: ignore[arg-type]
    return runs, {
        **keys,
        "days": days,
        "branch": branch,
        "workflow": workflow,
        "incident_label": label,
        "open_incidents": sum(1 for i in incidents if not i["closed_at"]),
        "deploys": list(reversed(deploys)),
        "incident_list": incidents,
        "api_calls": gh.calls,
        "as_of": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def _not_ready(**kw: Any) -> dict:
    return {"runs": [], "metrics": None, "dora": None, **kw}


async def pipeline_overview(days: int = 30, limit: int = 30, fresh: bool = False) -> dict:
    s = get_settings()
    if not (s.github_token and s.github_repository):
        return _not_ready(
            configured=False,
            message="Set GITHUB_TOKEN and GITHUB_REPOSITORY on the API to show live pipelines.",
        )
    key = (s.github_repository, s.deploy_workflow_name, s.github_incident_label, days)
    hit = _cache.get(key)
    if hit and not fresh and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    headers = {
        "Authorization": f"Bearer {s.github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        async with _client(headers) as client:
            raw, dora = await live_dora(
                client, s.github_repository, s.deploy_workflow_name, s.github_incident_label, days
            )
    except GitHubError as e:
        return _not_ready(configured=True, error=str(e))
    except httpx.HTTPError as e:
        return _not_ready(configured=True, error=f"Could not reach GitHub ({type(e).__name__})")
    raw.sort(key=lambda w: w.get("run_started_at") or w.get("created_at") or "", reverse=True)
    runs = [
        {
            "id": w["id"],
            "workflow": w.get("name"),
            "branch": w.get("head_branch"),
            "event": w.get("event"),
            "status": w.get("status"),
            "conclusion": w.get("conclusion"),
            "actor": (w.get("actor") or {}).get("login"),
            "commit": ((w.get("head_commit") or {}).get("message") or "").split("\n")[0][:90],
            "started_at": w.get("run_started_at"),
            "url": w.get("html_url"),
        }
        for w in raw[:limit]
    ]
    out = {
        "configured": True,
        "repository": s.github_repository,
        "runs": runs,
        "metrics": delivery_metrics(raw, s.deploy_workflow_name),
        "dora": dora,
    }
    _cache[key] = (time.monotonic(), out)
    return out


def _client(headers: dict) -> httpx.AsyncClient:
    """Test hook: tests swap this for a client on httpx.MockTransport."""
    return httpx.AsyncClient(timeout=20, headers=headers)

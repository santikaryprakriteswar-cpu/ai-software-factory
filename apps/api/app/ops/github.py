"""DevOps data from GitHub Actions: recent pipeline runs + DORA-style delivery metrics."""

from datetime import datetime
from statistics import median

import httpx

from app.config import get_settings

API = "https://api.github.com"


def _parse(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def delivery_metrics(runs: list[dict], deploy_workflow: str) -> dict:
    done = [r for r in runs if r.get("status") == "completed"]
    ok = [r for r in done if r.get("conclusion") == "success"]
    durations = []
    for r in done:
        start, end = _parse(r.get("run_started_at")), _parse(r.get("updated_at"))
        if start and end:
            durations.append((end - start).total_seconds() / 60)
    deploys = [r for r in ok if r.get("name") == deploy_workflow and r.get("head_branch") == "main"]
    days = 30
    return {
        "runs": len(done),
        "success_rate": round(len(ok) / len(done), 3) if done else None,
        "median_duration_min": round(median(durations), 1) if durations else None,
        "deploys_30d": len(deploys),
        "deploy_frequency_per_week": round(len(deploys) / (days / 7), 2),
        "change_failure_rate": round(
            sum(
                1
                for r in done
                if r.get("name") == deploy_workflow and r.get("conclusion") != "success"
            )
            / max(1, sum(1 for r in done if r.get("name") == deploy_workflow)),
            3,
        ),
    }


async def pipeline_overview(limit: int = 30) -> dict:
    s = get_settings()
    if not (s.github_token and s.github_repository):
        return {
            "configured": False,
            "message": "Set GITHUB_TOKEN and GITHUB_REPOSITORY on the API to show live pipelines.",
            "runs": [],
            "metrics": None,
        }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(
            f"{API}/repos/{s.github_repository}/actions/runs",
            params={"per_page": limit},
            headers={
                "Authorization": f"Bearer {s.github_token}",
                "Accept": "application/vnd.github+json",
            },
        )
    if r.status_code != 200:
        return {
            "configured": True,
            "error": f"GitHub API {r.status_code}",
            "runs": [],
            "metrics": None,
        }
    raw = r.json().get("workflow_runs", [])
    runs = [
        {
            "id": w["id"],
            "workflow": w.get("name"),
            "branch": w.get("head_branch"),
            "event": w.get("event"),
            "status": w.get("status"),
            "conclusion": w.get("conclusion"),
            "actor": (w.get("actor") or {}).get("login"),
            "commit": (w.get("head_commit") or {}).get("message", "").split("\n")[0][:90],
            "started_at": w.get("run_started_at"),
            "url": w.get("html_url"),
        }
        for w in raw
    ]
    return {
        "configured": True,
        "repository": s.github_repository,
        "runs": runs,
        "metrics": delivery_metrics(raw, s.deploy_workflow_name),
    }

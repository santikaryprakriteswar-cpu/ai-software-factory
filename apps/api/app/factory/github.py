"""GitHub REST for the factory: open the pull request and read its CI checks.

Uses FACTORY_GITHUB_TOKEN (a fine-grained token on one repository with Contents and Pull
requests read/write, Actions read). Falls back to GITHUB_TOKEN. The factory has no
merge call: a human merges.
"""

import re
from typing import Any, Protocol

import httpx

from app.config import get_settings

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


class GitHubLike(Protocol):
    def ready(self) -> tuple[bool, str]: ...
    def open_pr(self, head: str, base: str, title: str, body: str, draft: bool) -> dict: ...
    def checks(self, sha: str) -> list[dict[str, Any]]: ...
    def failed_log(self, check: dict[str, Any]) -> str: ...


class GitHub:
    def __init__(self) -> None:
        s = get_settings()
        self.repo = s.github_repository.strip()
        self.token = (s.factory_github_token or s.github_token).strip()

    def ready(self) -> tuple[bool, str]:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", self.repo) or self.repo.startswith("your-"):
            return False, "Set GITHUB_REPOSITORY=owner/repo in .env (Step 19)."
        if not self.token:
            return False, "Set FACTORY_GITHUB_TOKEN in .env (Step 19)."
        return True, self.repo

    def _req(self, method: str, path: str, body: dict | None = None, **kw: Any) -> Any:
        ok, hint = self.ready()
        if not ok:
            raise GitHubError(hint)
        try:
            r = httpx.request(
                method,
                f"{API}{path}",
                json=body,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
                timeout=30,
                follow_redirects=True,
                **kw,
            )
        except httpx.HTTPError as exc:
            raise GitHubError(f"GitHub {method} {path}: {exc}") from exc
        if r.status_code >= 400:
            raise GitHubError(f"GitHub {method} {path} -> {r.status_code}: {r.text[:400]}")
        ctype = r.headers.get("content-type", "")
        return r.json() if "json" in ctype else r.text

    def open_pr(self, head: str, base: str, title: str, body: str, draft: bool) -> dict:
        owner = self.repo.split("/")[0]
        existing = self._req("GET", f"/repos/{self.repo}/pulls?head={owner}:{head}&state=open")
        if existing:  # a re-run of the same story updates the open PR instead of failing
            pr = existing[0]
            self._req("PATCH", f"/repos/{self.repo}/pulls/{pr['number']}", {"body": body})
            return {"number": pr["number"], "url": pr["html_url"], "updated": True}
        req = {"title": title, "head": head, "base": base, "body": body, "draft": draft}
        try:
            pr = self._req("POST", f"/repos/{self.repo}/pulls", req)
        except GitHubError as exc:
            # Draft PRs need a paid plan on private repos: open a normal PR marked WIP instead.
            if not (draft and "draft" in str(exc).lower()):
                raise
            req.update(draft=False, title=f"WIP: {title}")
            pr = self._req("POST", f"/repos/{self.repo}/pulls", req)
        return {"number": pr["number"], "url": pr["html_url"], "updated": False}

    def checks(self, sha: str) -> list[dict[str, Any]]:
        """GitHub Actions workflow runs for the commit. (The Checks API is not open to
        fine-grained tokens; the Actions API is, with Actions: read.)"""
        res = self._req("GET", f"/repos/{self.repo}/actions/runs?head_sha={sha}&per_page=50")
        latest: dict[str, dict[str, Any]] = {}
        for r in res.get("workflow_runs", []):
            name = r.get("name") or str(r.get("workflow_id"))
            if name not in latest or r["id"] > latest[name]["id"]:  # re-runs: keep the newest
                latest[name] = r
        return [
            {
                "id": r["id"],
                "name": name,
                "status": r["status"],
                "conclusion": r.get("conclusion"),
                "url": r.get("html_url", ""),
            }
            for name, r in sorted(latest.items())
        ]

    def failed_log(self, check: dict[str, Any]) -> str:
        """Log tails of the failed jobs of a failed workflow run."""
        try:
            jobs = self._req("GET", f"/repos/{self.repo}/actions/runs/{check['id']}/jobs")
            out = []
            for job in jobs.get("jobs", []):
                if job.get("conclusion") not in ("failure", "timed_out"):
                    continue
                text = self._req("GET", f"/repos/{self.repo}/actions/jobs/{job['id']}/logs")
                out.append(f"--- job: {job.get('name')}\n{str(text)[-5000:]}")
            return "\n\n".join(out)[-9000:] or "(no failed job log found)"
        except GitHubError as exc:
            return f"(log not available: {exc})"


def ci_state(checks: list[dict[str, Any]]) -> str:
    """pending | success | failure | none (no checks reported yet)."""
    if not checks:
        return "none"
    if any(c["status"] != "completed" for c in checks):
        return "pending"
    bad = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}
    return "failure" if any(c["conclusion"] in bad for c in checks) else "success"


# Tests swap this for an in-memory GitHub.
OVERRIDE: GitHubLike | None = None


def client() -> GitHubLike:
    return OVERRIDE if OVERRIDE is not None else GitHub()

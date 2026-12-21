"""Jira Cloud REST v3 for the factory: read a story, list open stories, comment, transition.

Auth is the same as WINDOWS_SETUP Step 16: JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN in .env.
"""

import os
from typing import Any, Protocol

import httpx

from app.config import REPO_ROOT


class JiraError(RuntimeError):
    pass


class JiraLike(Protocol):
    def ready(self) -> tuple[bool, str]: ...
    def issue(self, key: str) -> dict[str, Any]: ...
    def open_stories(self, limit: int = 30) -> list[dict[str, Any]]: ...
    def comment(self, key: str, text: str) -> None: ...
    def transition(self, key: str, names: list[str]) -> str | None: ...


def _env() -> dict[str, str]:
    """JIRA_* from the process environment, else from the repo-root .env (the API settings
    object does not carry them, and the Jira scripts read the same file)."""
    keys = ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT_KEY")
    out = {k: os.environ.get(k, "") for k in keys}
    env = REPO_ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            k = k.strip()
            if sep and k in out and not out[k]:
                out[k] = v.strip().strip('"').strip("'")
    return out


def adf_to_text(node: Any) -> str:
    """Atlassian Document Format -> plain text (paragraphs, lists, headings, code)."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    t = node.get("type")
    if t == "text":
        return str(node.get("text", ""))
    if t == "hardBreak":
        return "\n"
    inner = "".join(adf_to_text(c) for c in node.get("content", []) or [])
    if t == "listItem":
        return "- " + inner.strip() + "\n"
    if t in ("paragraph", "heading", "codeBlock", "blockquote"):
        return inner.strip() + "\n\n"
    return inner


def adf(text: str) -> dict[str, Any]:
    """Plain text -> ADF: blank lines split paragraphs; lines starting with '- ' become a list."""
    content: list[dict[str, Any]] = []
    for block in [b for b in text.strip().split("\n\n") if b.strip()]:
        lines = block.strip().splitlines()
        if all(ln.startswith("- ") for ln in lines):
            content.append(
                {
                    "type": "bulletList",
                    "content": [
                        {
                            "type": "listItem",
                            "content": [
                                {"type": "paragraph", "content": [_txt(ln[2:])]},
                            ],
                        }
                        for ln in lines
                    ],
                }
            )
        else:
            parts: list[dict[str, Any]] = []
            for i, ln in enumerate(lines):
                if i:
                    parts.append({"type": "hardBreak"})
                parts.append(_txt(ln))
            content.append({"type": "paragraph", "content": parts})
    return {"type": "doc", "version": 1, "content": content}


def _txt(s: str) -> dict[str, Any]:
    if s.startswith("http://") or s.startswith("https://"):
        return {"type": "text", "text": s, "marks": [{"type": "link", "attrs": {"href": s}}]}
    return {"type": "text", "text": s or " "}


class Jira:
    def __init__(self) -> None:
        cfg = _env()
        self.base = cfg["JIRA_BASE_URL"].rstrip("/")
        self.project = cfg["JIRA_PROJECT_KEY"] or "HVM"
        self._auth = (cfg["JIRA_EMAIL"], cfg["JIRA_API_TOKEN"])

    def ready(self) -> tuple[bool, str]:
        if not (self.base and all(self._auth)) or "your-site" in self.base:
            return False, "Set JIRA_BASE_URL, JIRA_EMAIL and JIRA_API_TOKEN in .env (Step 16)."
        return True, f"{self.base} · project {self.project}"

    def _req(self, method: str, path: str, body: dict | None = None) -> Any:
        ok, hint = self.ready()
        if not ok:
            raise JiraError(hint)
        try:
            r = httpx.request(
                method,
                f"{self.base}{path}",
                json=body,
                auth=self._auth,
                headers={"Accept": "application/json"},
                timeout=30,
            )
        except httpx.HTTPError as exc:
            raise JiraError(f"Jira {method} {path}: {exc}") from exc
        if r.status_code >= 400:
            raise JiraError(f"Jira {method} {path} -> {r.status_code}: {r.text[:400]}")
        return r.json() if r.content else {}

    def _story(self, it: dict[str, Any]) -> dict[str, Any]:
        f = it.get("fields", {})
        return {
            "key": it["key"],
            "summary": f.get("summary", ""),
            "type": (f.get("issuetype") or {}).get("name", ""),
            "status": (f.get("status") or {}).get("name", ""),
            "labels": f.get("labels", []),
            "description": adf_to_text(f.get("description")).strip(),
            "url": f"{self.base}/browse/{it['key']}",
        }

    def issue(self, key: str) -> dict[str, Any]:
        fields = "summary,description,issuetype,status,labels"
        return self._story(self._req("GET", f"/rest/api/3/issue/{key}?fields={fields}"))

    def open_stories(self, limit: int = 30) -> list[dict[str, Any]]:
        jql = (
            f'project = "{self.project}" AND issuetype in (Story, Bug, Task) '
            "AND statusCategory != Done ORDER BY created DESC"
        )
        body = {
            "jql": jql,
            "maxResults": limit,
            "fields": ["summary", "description", "issuetype", "status", "labels"],
        }
        res = self._req("POST", "/rest/api/3/search/jql", body)
        return [self._story(i) for i in res.get("issues", [])]

    def comment(self, key: str, text: str) -> None:
        self._req("POST", f"/rest/api/3/issue/{key}/comment", {"body": adf(text)})

    def transition(self, key: str, names: list[str]) -> str | None:
        ts = self._req("GET", f"/rest/api/3/issue/{key}/transitions").get("transitions", [])
        wanted = [n.lower() for n in names]
        for t in ts:
            if t["to"]["name"].lower() in wanted or t["name"].lower() in wanted:
                self._req(
                    "POST",
                    f"/rest/api/3/issue/{key}/transitions",
                    {"transition": {"id": t["id"]}},
                )
                return str(t["to"]["name"])
        return None


# Tests swap this for an in-memory Jira.
OVERRIDE: JiraLike | None = None


def client() -> JiraLike:
    return OVERRIDE if OVERRIDE is not None else Jira()

"""Minimal Jira Cloud REST v3 client (stdlib only). Auth: email + API token (basic auth)."""

import base64
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from _env import load_env, require  # noqa: E402


class Jira:
    """Classic API token: calls the site URL. Token with scopes (JIRA_TOKEN_SCOPED=true): calls
    https://api.atlassian.com/ex/jira/<cloud id> (JIRA_CLOUD_ID, looked up if blank).
    JIRA_ALLOW_WRITE=false refuses every write."""

    def __init__(self) -> None:
        load_env()
        cfg = require("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN")
        site = cfg["JIRA_BASE_URL"].rstrip("/")
        self.site = site
        self.allow_write = _flag("JIRA_ALLOW_WRITE", True)
        if _flag("JIRA_TOKEN_SCOPED", False):
            cloud = os.environ.get("JIRA_CLOUD_ID", "").strip() or _cloud_id(site)
            self.base = f"https://api.atlassian.com/ex/jira/{cloud}"
        else:
            self.base = site
        token = base64.b64encode(f"{cfg['JIRA_EMAIL']}:{cfg['JIRA_API_TOKEN']}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def request(self, method: str, path: str, body: dict | None = None) -> dict:
        if method != "GET" and not self.allow_write:
            raise SystemExit(f"JIRA_ALLOW_WRITE=false: not sending {method} {path}")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{self.base}{path}", data=data, method=method,
                                     headers=self.headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:800]
            raise SystemExit(f"Jira {method} {path} -> {e.code}: {detail}") from None

    # --- helpers -------------------------------------------------------------------------
    def myself(self) -> dict:
        return self.request("GET", "/rest/api/3/myself")

    def issue_types(self, project_key: str) -> dict[str, str]:
        proj = self.request("GET", f"/rest/api/3/project/{project_key}")
        return {t["name"].lower(): t["id"] for t in proj.get("issueTypes", [])}

    def create_issue(self, fields: dict) -> dict:
        return self.request("POST", "/rest/api/3/issue", {"fields": fields})

    def comment(self, key: str, text: str) -> None:
        self.request("POST", f"/rest/api/3/issue/{key}/comment", {"body": adf(text)})

    def transition(self, key: str, target_names: list[str]) -> str | None:
        """Move an issue to the first transition whose target status matches a name."""
        ts = self.request("GET", f"/rest/api/3/issue/{key}/transitions").get("transitions", [])
        wanted = [n.lower() for n in target_names]
        for t in ts:
            if t["to"]["name"].lower() in wanted or t["name"].lower() in wanted:
                self.request("POST", f"/rest/api/3/issue/{key}/transitions",
                             {"transition": {"id": t["id"]}})
                return t["to"]["name"]
        return None


def _flag(name: str, default: bool) -> bool:
    v = os.environ.get(name, "").strip().lower()
    return default if not v else v in ("1", "true", "yes", "on")


def _cloud_id(site: str) -> str:
    """A Jira site's cloud ID from its public tenant_info endpoint."""
    try:
        with urllib.request.urlopen(f"{site}/_edge/tenant_info", timeout=15) as r:
            return json.loads(r.read())["cloudId"]
    except (urllib.error.URLError, KeyError, ValueError) as e:
        raise SystemExit(f"Could not look up the cloud ID of {site} ({e}); set JIRA_CLOUD_ID") from None


def adf(text: str) -> dict:
    """Plain text (paragraphs split on blank lines) -> Atlassian Document Format."""
    paras = [p for p in text.strip().split("\n\n") if p.strip()]
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": p.strip()}]} for p in paras
        ],
    }

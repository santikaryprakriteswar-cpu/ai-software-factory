#!/usr/bin/env python3
"""UserPromptSubmit hook: record which EngineeringPulse skill an engineer ran.

Feeds the Business Value screen (POST /ops/value/events). Never blocks the prompt:
any failure (API down, bad input) is swallowed and the hook exits 0.
Records only the skill name, git user and Jira key — never prompt text or code.
"""

import json
import os
import re
import subprocess
import sys
import urllib.request

API = os.environ.get("DEVPULSE_API", "http://127.0.0.1:8000")


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    prompt = (data.get("prompt") or "").strip()
    m = re.match(r"^/([a-z0-9-]+)\b(.*)", prompt, re.S)
    if not m:
        return
    skill, rest = m.group(1), m.group(2)
    skills_dir = os.path.join(os.environ.get("CLAUDE_PROJECT_DIR", "."), ".claude", "skills")
    if not os.path.isdir(os.path.join(skills_dir, skill)):
        return  # built-in command (/help, /mcp...) or unknown
    jira = re.search(r"\b[A-Z][A-Z0-9]+-\d+\b", rest)
    try:
        engineer = subprocess.run(
            ["git", "config", "user.email"], capture_output=True, text=True, timeout=2
        ).stdout.strip() or "unknown"
    except Exception:
        engineer = "unknown"
    body = json.dumps(
        {"skill": skill, "engineer": engineer, "jira_key": jira.group(0) if jira else None}
    ).encode()
    req = urllib.request.Request(
        f"{API}/ops/value/events", data=body, headers={"content-type": "application/json"}
    )
    try:
        urllib.request.urlopen(req, timeout=2)
    except Exception:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)

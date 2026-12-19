#!/usr/bin/env python3
"""GitHub PR -> Jira sync (called by .github/workflows/jira-sync.yml).

Finds Jira keys in the PR title/branch, comments with the PR link, and transitions:
  opened / ready_for_review -> "In Review"   merged -> "Done"
Exits 0 (with a notice) when Jira secrets are not configured, so forks/CI never break.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))

KEY_RE = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")


def main() -> None:
    if not all(os.environ.get(k) for k in ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN")):
        print("::notice::Jira secrets not set; skipping Jira sync.")
        return
    from jira_api import Jira

    title = os.environ.get("PR_TITLE", "")
    branch = os.environ.get("PR_BRANCH", "")
    url = os.environ.get("PR_URL", "")
    action = os.environ.get("PR_ACTION", "")
    merged = os.environ.get("PR_MERGED", "false") == "true"

    keys = sorted(set(KEY_RE.findall(f"{title} {branch}")))
    if not keys:
        print("::notice::No Jira key in PR title or branch.")
        return

    if action == "closed" and merged:
        note, targets = f"Merged: {url}", ["Done", "Closed", "Resolved"]
    elif action == "closed":
        print("PR closed without merge; no transition.")
        return
    else:
        note, targets = f"Pull request opened: {url}\n\n{title}", ["In Review", "Code Review"]

    jira = Jira()
    for key in keys:
        jira.comment(key, note)
        moved = jira.transition(key, targets)
        print(f"{key}: commented; transition -> {moved or 'none available'}")


if __name__ == "__main__":
    main()

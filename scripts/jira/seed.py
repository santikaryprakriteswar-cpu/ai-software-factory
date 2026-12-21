#!/usr/bin/env python3
"""Create the EngineeringPulse demo backlog in your Jira Cloud project.

Usage:
  cp .env.example .env    # set JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, JIRA_PROJECT_KEY
  python3 scripts/jira/seed.py --dry-run
  python3 scripts/jira/seed.py

Works with Scrum/Kanban software projects (company- or team-managed). Children are linked to
epics via the `parent` field. Prints a key map you can paste into the demo playbook.
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from jira_api import Jira, adf  # noqa: E402

HERE = Path(__file__).parent


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print what would be created")
    ap.add_argument("--file", default=str(HERE / "tickets.json"))
    args = ap.parse_args()

    data = json.loads(Path(args.file).read_text())
    if args.dry_run:
        for e in data["epics"]:
            print(f"EPIC  {e['summary']}")
            for c in e["children"]:
                print(f"  {c['type']:<6} {c['summary']}  {c.get('labels', [])}")
        return

    jira = Jira()
    project = os.environ.get("JIRA_PROJECT_KEY", "DP")
    me = jira.myself()
    print(f"Connected as {me.get('displayName')} -> project {project}")
    types = jira.issue_types(project)
    for needed in ("epic", "story", "bug", "task"):
        if needed not in types:
            print(f"warning: issue type '{needed}' not in project; available: {list(types)}")

    created: list[tuple[str, str, str]] = []
    for e in data["epics"]:
        epic = jira.create_issue({
            "project": {"key": project},
            "issuetype": {"id": types.get("epic") or types["task"]},
            "summary": e["summary"],
            "description": adf(e["description"]),
            "labels": ["devpulse-demo"],
        })
        created.append((epic["key"], "Epic", e["summary"]))
        print(f"created {epic['key']}  Epic  {e['summary']}")
        for c in e["children"]:
            fields = {
                "project": {"key": project},
                "issuetype": {"id": types.get(c["type"].lower()) or types["task"]},
                "summary": c["summary"],
                "description": adf(c["description"]),
                "labels": ["devpulse-demo", *c.get("labels", [])],
                "parent": {"key": epic["key"]},
            }
            if c.get("priority"):
                fields["priority"] = {"name": c["priority"]}
            try:
                issue = jira.create_issue(fields)
            except SystemExit as err:
                if "priority" in str(err):  # priority scheme may not allow setting it
                    fields.pop("priority")
                    issue = jira.create_issue(fields)
                else:
                    raise
            created.append((issue["key"], c["type"], c["summary"]))
            print(f"created {issue['key']}  {c['type']:<6} {c['summary']}")

    out = HERE / "seeded_keys.json"
    out.write_text(json.dumps([{"key": k, "type": t, "summary": s} for k, t, s in created],
                              indent=2))
    print(f"\n{len(created)} issues created. Key map written to {out}")


if __name__ == "__main__":
    main()

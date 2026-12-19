#!/usr/bin/env python3
"""Engineering productivity report from GitHub (stdlib only).

Metrics over the lookback window:
  * PR throughput, PR cycle time (open -> merge), time to first review, PR size
  * AI-assisted share (PRs with the template box "[x] Claude Code used" or label "ai-assisted")
    and cycle time AI vs non-AI
  * CI success rate and median duration

Usage: GITHUB_TOKEN=... GITHUB_REPOSITORY=owner/repo python3 scripts/metrics/eng_metrics.py --days 30
       add --markdown for GitHub job-summary output.
"""

import argparse
import json
import os
import statistics
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from _env import load_env, require  # noqa: E402

API = "https://api.github.com"


def gh(path: str, token: str, **params) -> list | dict:
    url = f"{API}{path}?{urllib.parse.urlencode(params)}" if params else f"{API}{path}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def ts(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def med(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 1) if xs else None


def is_ai(pr: dict) -> bool:
    body = (pr.get("body") or "").lower()
    labels = {lbl["name"].lower() for lbl in pr.get("labels", [])}
    return "[x] claude code used" in body or "ai-assisted" in labels or "claude" in (
        pr.get("user", {}).get("login", "").lower())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args()
    load_env()
    cfg = require("GITHUB_TOKEN", "GITHUB_REPOSITORY")
    token, repo = cfg["GITHUB_TOKEN"], cfg["GITHUB_REPOSITORY"]
    since = datetime.now(UTC) - timedelta(days=args.days)

    prs: list[dict] = []
    for page in range(1, 6):
        batch = gh(f"/repos/{repo}/pulls", token, state="closed", per_page=100, page=page,
                   sort="updated", direction="desc")
        if not batch:
            break
        prs += [p for p in batch if p.get("merged_at") and ts(p["merged_at"]) >= since]
        if ts(batch[-1]["updated_at"]) < since:
            break

    cycle_ai, cycle_other, first_review, sizes = [], [], [], []
    for p in prs:
        hours = (ts(p["merged_at"]) - ts(p["created_at"])).total_seconds() / 3600
        (cycle_ai if is_ai(p) else cycle_other).append(hours)
        reviews = gh(f"/repos/{repo}/pulls/{p['number']}/reviews", token)
        if reviews:
            first = min(ts(r["submitted_at"]) for r in reviews if r.get("submitted_at"))
            first_review.append((first - ts(p["created_at"])).total_seconds() / 3600)
        detail = gh(f"/repos/{repo}/pulls/{p['number']}", token)
        sizes.append(detail.get("additions", 0) + detail.get("deletions", 0))

    runs = gh(f"/repos/{repo}/actions/runs", token, per_page=100,
              created=f">={since.date().isoformat()}").get("workflow_runs", [])
    done = [r for r in runs if r["status"] == "completed"]
    ok = [r for r in done if r["conclusion"] == "success"]
    durations = [(ts(r["updated_at"]) - ts(r["run_started_at"])).total_seconds() / 60
                 for r in done if r.get("run_started_at")]

    n = len(prs)
    report = {
        "repository": repo,
        "window_days": args.days,
        "prs_merged": n,
        "prs_per_week": round(n / (args.days / 7), 1),
        "pr_cycle_time_h_median": med(cycle_ai + cycle_other),
        "pr_cycle_time_h_ai": med(cycle_ai),
        "pr_cycle_time_h_non_ai": med(cycle_other),
        "ai_assisted_share": round(len(cycle_ai) / n, 2) if n else None,
        "time_to_first_review_h_median": med(first_review),
        "pr_size_lines_median": med([float(s) for s in sizes]),
        "ci_runs": len(done),
        "ci_success_rate": round(len(ok) / len(done), 3) if done else None,
        "ci_duration_min_median": med(durations),
    }

    if not args.markdown:
        print(json.dumps(report, indent=2))
        return
    print(f"## Engineering metrics — {repo} (last {args.days} days)\n")
    print("| Metric | Value |\n|---|---|")
    labels = {
        "prs_merged": "PRs merged", "prs_per_week": "PRs / week",
        "pr_cycle_time_h_median": "PR cycle time (h, median)",
        "pr_cycle_time_h_ai": "↳ AI-assisted PRs (h)", "pr_cycle_time_h_non_ai": "↳ other PRs (h)",
        "ai_assisted_share": "AI-assisted share",
        "time_to_first_review_h_median": "Time to first review (h)",
        "pr_size_lines_median": "PR size (lines, median)", "ci_runs": "CI runs",
        "ci_success_rate": "CI success rate", "ci_duration_min_median": "CI duration (min)",
    }
    for k, label in labels.items():
        print(f"| {label} | {report[k] if report[k] is not None else '–'} |")


if __name__ == "__main__":
    main()

"""Code Flow: pull request flow (cycle-time split, PR size, time to first review) and the
"faster, but breaking more?" check that sets AI adoption against stability.

In production each PullRequest row comes from GitHub (pull request, review and deployment
events). The history loader creates PRs for every production deploy so a fresh environment has
the same shape of data. The live GitHub view on the Code Flow screen reads a real repository.
"""

import random
from collections.abc import Sequence
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.insights.catalog import curve_at, level
from app.models import Deployment, PullRequest

STAGES = [
    ("coding", "Coding", "first commit -> PR opened"),
    ("pickup", "Waiting for review", "PR opened -> first review"),
    ("review", "In review", "first review -> merged"),
    ("deploy", "Merge to production", "merged -> deployed"),
]
BUCKETS = [("XS", 0, 50), ("S", 50, 200), ("M", 200, 400), ("L", 400, 1000), ("XL", 1000, None)]


# ------------------------------------------------------------------------------- history


def clear(db: Session) -> None:
    db.execute(delete(PullRequest).where(PullRequest.is_backfill.is_(True)))


class PRMaker:
    """Creates the PRs a history deploy shipped. Uses its own random stream so the rest of the
    history keeps its sequence."""

    def __init__(self, cfg: dict, rng: random.Random):
        self.cfg = cfg
        self.f = cfg["engineering"]["pr_flow"]
        self.end_share = cfg["engineering"]["ai"]["ai_assisted_items_end"]
        self.adopt_end = cfg["curves"]["ai_adoption"][-1] or 1
        self.rng = rng
        self.numbers: dict[str, int] = {}

    def make(
        self,
        db: Session,
        dep: Deployment,
        team: dict,
        p: float,
        pos: float,
        cfr: float,
    ) -> int:
        f, rng = self.f, self.rng
        adopt = curve_at(self.cfg["curves"]["ai_adoption"], pos) / self.adopt_end * self.end_share
        n = max(1, round(level(f["prs_per_deploy"], p) * rng.uniform(0.5, 1.5)))
        # The culprit of a failed deploy is AI-assisted in proportion to the AI fail factor;
        # the other PRs take the rest so the overall AI share stays on the adoption curve.
        f_fail = curve_at(f["ai_fail_factor"], pos)
        p_ai_fail = adopt * f_fail / (adopt * f_fail + (1 - adopt))
        c = min(cfr / n, 0.9)
        p_ai_ok = min(max((adopt - c * p_ai_fail) / (1 - c), 0.0), 1.0)
        first = dep.first_commit_at or dep.deployed_at
        dep_lead = (dep.deployed_at - first).total_seconds() / 3600
        shares = {k: level(f[f"{k}_share"], p) for k in ("coding", "pickup", "review")}
        shares["deploy"] = max(0.03, 1 - sum(shares.values()))
        made = 0
        for i in range(n):
            culprit = dep.caused_failure and i == 0
            ai = rng.random() < (p_ai_fail if culprit else p_ai_ok)
            rework = level(f["rework_rate"], p) * (
                curve_at(f["ai_rework_factor"], pos) if ai else 1
            )
            reworked = culprit or rng.random() < rework
            size = (
                level(f["median_pr_lines"], p)
                * (curve_at(f["ai_size_factor"], pos) if ai else 1)
                * (1.7 if culprit else 1.3 if reworked else 1)
                * rng.lognormvariate(0, 0.55)
            )
            total = dep_lead * (1 if i == 0 else rng.uniform(0.55, 1.0))
            w = {k: v * rng.lognormvariate(0, 0.3) for k, v in shares.items()}
            norm = sum(w.values())
            h = {k: total * v / norm for k, v in w.items()}
            if ai:
                h["coding"] *= level(f["ai_coding_time"], p)
            merged = dep.deployed_at - timedelta(hours=h["deploy"])
            first_review = merged - timedelta(hours=h["review"])
            opened = first_review - timedelta(hours=h["pickup"])
            first_commit = opened - timedelta(hours=h["coding"])
            num = self.numbers.get(team["id"], 2000) + 1
            self.numbers[team["id"]] = num
            lines = max(3, round(size))
            db.add(
                PullRequest(
                    number=num,
                    team=team["id"],
                    author=f"{team['id']}-eng-{rng.randint(1, team['engineers'])}",
                    jira_key=f"{team['jira']}-{rng.randint(1001, 1400)}",
                    ai_assisted=ai,
                    change_type=dep.change_type,
                    lines_changed=lines,
                    files_changed=max(1, round(lines / 35 * rng.lognormvariate(0, 0.3))),
                    first_commit_at=first_commit,
                    opened_at=opened,
                    first_review_at=first_review,
                    merged_at=merged,
                    deployed_at=dep.deployed_at,
                    deployment_id=dep.id,
                    caused_failure=culprit,
                    reworked=reworked,
                    is_backfill=True,
                )
            )
            made += 1
        return made


# ------------------------------------------------------------------------------- metrics


def load(db: Session, start: datetime, end: datetime, team: dict | None) -> list[PullRequest]:
    q = select(PullRequest).where(
        PullRequest.deployed_at.is_not(None),
        PullRequest.deployed_at >= start,
        PullRequest.deployed_at < end,
    )
    if team:
        q = q.where(PullRequest.team == team["id"])
    return list(db.scalars(q).all())


def _h(a: datetime | None, b: datetime | None) -> float | None:
    if a is None or b is None:
        return None
    return max((b - a).total_seconds() / 3600, 0.0)


def stage_hours(pr: PullRequest) -> dict[str, float | None]:
    review_start = pr.first_review_at or pr.merged_at
    return {
        "coding": _h(pr.first_commit_at, pr.opened_at),
        "pickup": _h(pr.opened_at, review_start),
        "review": _h(review_start, pr.merged_at),
        "deploy": _h(pr.merged_at, pr.deployed_at),
    }


def _med(xs: Sequence[float | None]) -> float | None:
    vals = [x for x in xs if x is not None]
    return round(median(vals), 1) if vals else None


def _pct(xs: Sequence[float | None], q: float) -> float | None:
    vals = sorted(x for x in xs if x is not None)
    if not vals:
        return None
    return round(vals[min(len(vals) - 1, int(q * len(vals)))], 1)


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 3) if d else None


def summary(prs: Sequence[PullRequest], days: float, budget: int, engineers: int) -> dict:
    """PR flow for a set of merged + deployed PRs."""
    stages = [stage_hours(p) for p in prs]
    cycle = [_h(p.first_commit_at, p.deployed_at) for p in prs]
    cyc = _med(cycle)
    shares: dict[str, float] = {}
    for k, *_ in STAGES:
        parts = [v / c for s, c in zip(stages, cycle, strict=True) if (v := s[k]) is not None and c]
        shares[k] = sum(parts) / len(parts) if parts else 0.0
    norm = sum(shares.values()) or 1
    weeks = max(days / 7, 1e-9)
    return {
        "prs": len(prs),
        "per_week": round(len(prs) / weeks, 1),
        "per_engineer_week": round(len(prs) / weeks / max(engineers, 1), 2),
        "ai_share": _rate(sum(p.ai_assisted for p in prs), len(prs)),
        "median_lines": _med([p.lines_changed for p in prs]),
        "over_budget_share": _rate(sum(p.lines_changed > budget for p in prs), len(prs)),
        "cycle_hours": cyc,
        "pickup_hours": _med([s["pickup"] for s in stages]),
        "pickup_p75_hours": _pct([s["pickup"] for s in stages], 0.75),
        "review_hours": _med([s["review"] for s in stages]),
        "deploy_hours": _med([s["deploy"] for s in stages]),
        "coding_hours": _med([s["coding"] for s in stages]),
        # stage split of a typical PR: mean share of each stage x median cycle time
        "split": [
            {
                "stage": k,
                "name": name,
                "detail": detail,
                "share": round(shares[k] / norm, 3),
                "hours": round(shares[k] / norm * cyc, 1) if cyc else None,
            }
            for k, name, detail in STAGES
        ],
        "fail_rate": _rate(sum(p.caused_failure for p in prs), len(prs)),
        "rework_rate": _rate(sum(p.reworked for p in prs), len(prs)),
    }


def by_ai(prs: Sequence[PullRequest], days: float, budget: int, engineers: int) -> dict:
    ai = [p for p in prs if p.ai_assisted]
    rest = [p for p in prs if not p.ai_assisted]
    return {
        "ai": summary(ai, days, budget, engineers),
        "human": summary(rest, days, budget, engineers),
    }


def buckets(prs: Sequence[PullRequest]) -> list[dict]:
    out = []
    for name, lo, hi in BUCKETS:
        mine = [p for p in prs if p.lines_changed >= lo and (hi is None or p.lines_changed < hi)]
        out.append(
            {
                "bucket": name,
                "range": f"{lo}+ lines" if hi is None else f"{lo}-{hi - 1} lines",
                "prs": len(mine),
                "share": _rate(len(mine), len(prs)),
                "fail_rate": _rate(sum(p.caused_failure for p in mine), len(mine)),
                "rework_rate": _rate(sum(p.reworked for p in mine), len(mine)),
                "pickup_hours": _med([stage_hours(p)["pickup"] for p in mine]),
                "ai_share": _rate(sum(p.ai_assisted for p in mine), len(mine)),
            }
        )
    return out


def _change(
    label: str, unit: str, before: float | None, after: float | None, good: str, area: str
) -> dict:
    better = None
    if before is not None and after is not None:
        better = after < before if good == "down" else after > before
        if abs(after - before) <= 0.02 * max(abs(before), 1e-9):
            better = None  # flat
    return {
        "label": label,
        "unit": unit,
        "before": before,
        "after": after,
        "good": good,
        "area": area,
        "better": better,
    }


def verdict(base: dict, cur: dict) -> dict[str, Any]:
    """Answers "are we faster, and are we breaking more?" from the DORA keys and PR rework.
    `base`/`cur` hold `dora` (from app.ops.dora.dora) and `flow` (summary())."""
    bd, cd, bf, cf = base["dora"], cur["dora"], base["flow"], cur["flow"]
    speed = [
        _change(
            "Deploys per week",
            "count",
            bd["deployment_frequency_per_week"],
            cd["deployment_frequency_per_week"],
            "up",
            "speed",
        ),
        _change(
            "Lead time for changes",
            "hours",
            bd["lead_time_hours"],
            cd["lead_time_hours"],
            "down",
            "speed",
        ),
        _change(
            "Time to first review", "hours", bf["pickup_hours"], cf["pickup_hours"], "down", "speed"
        ),
    ]
    stability = [
        _change(
            "Change fail rate",
            "pct",
            bd["change_fail_rate"],
            cd["change_fail_rate"],
            "down",
            "risk",
        ),
        _change("PR rework rate", "pct", bf["rework_rate"], cf["rework_rate"], "down", "risk"),
        _change("Median PR size", "lines", bf["median_lines"], cf["median_lines"], "down", "risk"),
    ]
    faster = sum(1 for c in speed if c["better"]) >= 2
    worse = [c for c in stability if c["better"] is False]
    breaking_more = any(c["label"] == "Change fail rate" for c in worse) or len(worse) >= 2
    if faster and not breaking_more:
        headline = "Faster, and not breaking more"
    elif faster:
        headline = "Faster, but breaking more"
    elif breaking_more:
        headline = "Not faster yet, and breaking more"
    else:
        headline = "Stable, not faster yet"
    return {
        "faster": faster,
        "breaking_more": breaking_more,
        "headline": headline,
        "changes": speed + stability,
    }

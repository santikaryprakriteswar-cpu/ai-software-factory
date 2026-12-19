"""DORA metrics + business outcome KPIs, with a before/after-AI comparison.

DORA five (2024 model):
  Throughput  - deployment frequency, change lead time, failed deployment recovery time
  Instability - change fail rate, deployment rework rate
Benchmarks: 2024 Accelerate State of DevOps report (https://dora.dev/research/2024/dora-report/).

Business outcomes come from work items (Jira-synced tasks):
  customer onboarding cycle time, feature lead time, bug turnaround, throughput, cost per item.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from statistics import median

from app.models import Deployment, Incident, Task

# --- 2024 DORA performance clusters -------------------------------------------------------
# Ordered best -> worst. Thresholds are upper bounds (lead/recovery in hours) or lower bounds
# (deploys per week). Change fail rate does not progress monotonically across tiers in 2024
# (medium 10% < high 20%), so we classify it against elite/low cut-offs only.
LEAD_TIME_TIERS = [("elite", 24), ("high", 24 * 7), ("medium", 24 * 30), ("low", float("inf"))]
RECOVERY_TIERS = [("elite", 1), ("high", 24), ("medium", 24), ("low", float("inf"))]
DEPLOY_FREQ_TIERS = [("elite", 7.0), ("high", 1.0), ("medium", 0.25), ("low", 0.0)]
BENCHMARKS = {
    "elite": {
        "lead_time": "< 1 day",
        "deploy_freq": "on demand (multiple/day)",
        "change_fail_rate": "5%",
        "recovery": "< 1 hour",
    },
    "high": {
        "lead_time": "1 day – 1 week",
        "deploy_freq": "daily – weekly",
        "change_fail_rate": "20%",
        "recovery": "< 1 day",
    },
    "medium": {
        "lead_time": "1 week – 1 month",
        "deploy_freq": "weekly – monthly",
        "change_fail_rate": "10%",
        "recovery": "< 1 day",
    },
    "low": {
        "lead_time": "1 – 6 months",
        "deploy_freq": "monthly – every 6 months",
        "change_fail_rate": "40%",
        "recovery": "1 week – 1 month",
    },
}


def _tier_upper(value: float | None, tiers: list[tuple[str, float]]) -> str | None:
    if value is None:
        return None
    return next(name for name, bound in tiers if value <= bound)


def _tier_lower(value: float | None, tiers: list[tuple[str, float]]) -> str | None:
    if value is None:
        return None
    return next(name for name, bound in tiers if value >= bound)


def _cfr_tier(rate: float | None) -> str | None:
    if rate is None:
        return None
    if rate <= 0.05:
        return "elite"
    if rate <= 0.20:
        return "high"
    if rate < 0.40:
        return "medium"
    return "low"


def _hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


def _med(xs: list[float]) -> float | None:
    return round(median(xs), 1) if xs else None


def dora(deploys: Sequence[Deployment], incidents: Sequence[Incident], days: float) -> dict:
    prod = [d for d in deploys if d.environment == "production"]
    weeks = max(days / 7, 1e-9)
    freq = round(len(prod) / weeks, 2) if prod else 0.0
    lead = _med([_hours(d.first_commit_at, d.deployed_at) for d in prod if d.first_commit_at])
    failed = [d for d in prod if d.caused_failure]
    cfr = round(len(failed) / len(prod), 3) if prod else None
    rework = round(sum(1 for d in prod if d.unplanned) / len(prod), 3) if prod else None
    recov = _med([_hours(i.opened_at, i.resolved_at) for i in incidents if i.resolved_at])
    tiers = {
        "deployment_frequency": _tier_lower(freq, DEPLOY_FREQ_TIERS) if prod else None,
        "lead_time": _tier_upper(lead, LEAD_TIME_TIERS),
        "change_fail_rate": _cfr_tier(cfr),
        "recovery_time": _tier_upper(recov, RECOVERY_TIERS),
    }
    rank = {"elite": 0, "high": 1, "medium": 2, "low": 3}
    known = [t for t in tiers.values() if t]
    overall = max(known, key=lambda t: rank[t]) if known else None  # weakest link
    return {
        "deployments": len(prod),
        "deployment_frequency_per_week": freq,
        "lead_time_hours": lead,
        "change_fail_rate": cfr,
        "deployment_rework_rate": rework,
        "recovery_time_hours": recov,
        "incidents": len(incidents),
        "tiers": tiers,
        "overall_tier": overall,
    }


def outcomes(
    tasks: Sequence[Task], days: float, engineers: int, hourly_rate: float, hours_per_week: float
) -> dict:
    done = [t for t in tasks if t.resolved_at]

    def cycle(kind: str) -> float | None:
        return _med(
            [_hours(t.created_at, t.resolved_at) for t in done if t.kind == kind and t.resolved_at]
        )

    weeks = max(days / 7, 1e-9)
    throughput = len(done) / weeks
    weekly_cost = engineers * hours_per_week * hourly_rate
    features = [t for t in done if t.kind in ("feature", "onboarding")]
    return {
        "items_delivered": len(done),
        "throughput_per_week": round(throughput, 1),
        "features_per_week": round(len(features) / weeks, 1),
        "onboarding_cycle_days": _days(cycle("onboarding")),
        "feature_lead_days": _days(cycle("feature")),
        "bug_turnaround_hours": cycle("bug"),
        "cost_per_item_usd": round(weekly_cost / throughput) if throughput else None,
        "ai_assisted_share": round(sum(1 for t in done if t.ai_assisted) / len(done), 2)
        if done
        else None,
    }


def _days(hours: float | None) -> float | None:
    return round(hours / 24, 1) if hours is not None else None


# KPI -> (label, higher_is_better, unit)
KPI_META = {
    "onboarding_cycle_days": ("Partner onboarding (go-live)", False, "days"),
    "feature_lead_days": ("Feature lead time (idea → done)", False, "days"),
    "bug_turnaround_hours": ("Bug turnaround", False, "hours"),
    "features_per_week": ("Features & integrations / week", True, "per week"),
    "cost_per_item_usd": ("Engineering cost per delivered item", False, "USD"),
    "deployment_frequency_per_week": ("Deployment frequency", True, "per week"),
    "lead_time_hours": ("Change lead time (commit → prod)", False, "hours"),
    "change_fail_rate": ("Change fail rate", False, "ratio"),
    "recovery_time_hours": ("Failed deployment recovery time", False, "hours"),
}


def compare(before: dict, after: dict) -> list[dict]:
    rows = []
    for key, (label, higher_better, unit) in KPI_META.items():
        b, a = before.get(key), after.get(key)
        change = None
        headline = None
        if b not in (None, 0) and a is not None:
            change = round((a - b) / b, 3)
            if higher_better:
                headline = f"{a / b:.1f}× higher" if a >= b else f"{1 - a / b:.0%} lower"
            else:
                headline = (
                    f"{1 - a / b:.0%} faster"
                    if unit in ("days", "hours")
                    else (f"{1 - a / b:.0%} lower" if a <= b else f"{a / b - 1:.0%} higher")
                )
            improved = (a > b) if higher_better else (a < b)
        else:
            improved = None
        rows.append(
            {
                "kpi": key,
                "label": label,
                "unit": unit,
                "before": b,
                "after": a,
                "change": change,
                "improved": improved,
                "headline": headline,
            }
        )
    return rows


def window(now: datetime, adoption: datetime, days: int) -> tuple[tuple, tuple]:
    """Equal-length windows immediately before and after AI adoption (capped at now)."""
    after_end = min(now, adoption + timedelta(days=days))
    span = after_end - adoption
    return (adoption - span, adoption), (adoption, after_end)

"""Investment mix: sustaining existing products vs building new products and features.

Both investment types get the same scorecard:
  * DORA keys     deployment frequency, change lead time, change fail rate, recovery time
                  (deploys carry change_type from CI; incidents link to the deploy that caused them)
  * Velocity      items per week, cycle time (Jira created -> done)
  * Cost          hands-on engineering hours (Jira time tracking, else the per-kind default in
                  config), cost at the loaded rate, cost per item, share of capacity
  * AI            share of items with an AI-assisted PR
Plus SAFe Program Increments: PI objectives with planned vs actual business value (PI
predictability) and cross-team dependencies.
"""

import random
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.insights import catalog
from app.insights.catalog import Timeline, curve_at, level
from app.models import Deployment, Incident, PIObjective, Task
from app.ops import dora as D

# ------------------------------------------------------------------ program increments


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def pi_shape(cfg: dict | None = None) -> dict:
    pc = (cfg or catalog.load())["engineering"]["pi"]
    dev = pc["iterations"] * pc["iteration_weeks"] * 7
    return {"dev_days": dev, "ip_days": pc["ip_weeks"] * 7, "days": dev + pc["ip_weeks"] * 7}


def pis(tl: Timeline, today: date | None = None, cfg: dict | None = None) -> list[dict]:
    """Back-to-back PIs (5 two-week iterations + IP = 12 weeks) from the start of measurement,
    up to the one in progress."""
    today = today or catalog.today()
    shape = pi_shape(cfg)
    year_end = _add_months(tl.start, tl.months)
    out = []
    start, n = tl.start, 1
    while start <= today and start < year_end:
        end = start + timedelta(days=shape["days"] - 1)
        out.append(
            {
                "id": f"PI {tl.start.year}.{n}",
                "index": n - 1,
                "from": start,
                "to": end,
                "ip_from": start + timedelta(days=shape["dev_days"]),
                "status": "done" if end < today else "current",
            }
        )
        start, n = end + timedelta(days=1), n + 1
    return out


def clear_pi(db: Session) -> None:
    db.execute(delete(PIObjective).where(PIObjective.is_backfill.is_(True)))


def load_pi_history(db: Session, cfg: dict, tl: Timeline, rng: random.Random) -> int:
    """PI objectives that follow the storyline (predictability and dependencies improve)."""
    eng = cfg["engineering"]
    pc = eng["pi"]
    titles = pc["objectives"]
    teams = [t["id"] for t in eng["teams"]]
    today = catalog.today()
    n = 0
    for pi in pis(tl, today, cfg):
        mid = pi["from"] + (pi["to"] - pi["from"]) / 2
        p = curve_at(cfg["curves"]["engineering_impact"], tl.position(min(mid, tl.end)))
        predict = level(pc["predictability"], p)
        on_time = level(pc["dependency_on_time"], p)
        sus_share = level(pc["sustaining_objective_share"], p)
        elapsed = min(1.0, (today - pi["from"]).days / max(1, (pi["to"] - pi["from"]).days))
        rows: list[PIObjective] = []
        for team in teams:
            pool = titles.get(team, {"new": ["New capability"], "sustaining": ["Upkeep"]})
            count = pc["committed_per_team"] + pc["stretch_per_team"]
            used: set[str] = set()
            for j in range(count):
                inv = "sustaining" if rng.random() < sus_share else "new"
                options = [t for t in pool[inv] if t not in used] or pool[inv]
                title = options[(pi["index"] * 2 + j) % len(options)]
                used.add(title)
                rows.append(
                    PIObjective(
                        pi=pi["id"],
                        team=team,
                        title=title,
                        investment=inv,
                        committed=j < pc["committed_per_team"],
                        planned_bv=rng.choice([3, 5, 5, 7, 8, 8, 10]),
                        is_backfill=True,
                    )
                )
        # Cross-team dependencies raised at PI planning.
        committed = [r for r in rows if r.committed]
        for r in rng.sample(committed, min(pc["dependencies_per_pi"], len(committed))):
            r.depends_on = rng.choice([t for t in teams if t != r.team])
            u = rng.random()
            r.dependency_status = (
                "on_time"
                if u < on_time
                else ("late" if u < on_time + (1 - on_time) * 0.7 else "missed")
            )
        # Business value achieved (PI system demo). Current PI: only objectives accepted so far.
        for r in rows:
            hit = min(1.1, max(0.0, rng.gauss(predict, 0.14)))
            if r.dependency_status == "missed":
                hit *= 0.4
            elif r.dependency_status == "late":
                hit *= 0.85
            if not r.committed:
                hit *= 0.6
            if pi["status"] == "current" and rng.random() > elapsed * 0.9:
                r.actual_bv = None
            else:
                r.actual_bv = max(0, min(10, round(r.planned_bv * hit)))
        db.add_all(rows)
        n += len(rows)
    return n


def pi_summary(objs: Sequence[PIObjective]) -> dict:
    """SAFe program predictability: business value actually achieved by ALL objectives
    (committed and stretch) / planned business value of the committed objectives. It can
    exceed 100%; 80-100% is the healthy band. For a PI in progress, only objectives already
    accepted count on both sides."""
    committed = [o for o in objs if o.committed]
    closed = [o for o in objs if o.actual_bv is not None]
    closed_committed = [o for o in closed if o.committed]
    planned = sum(o.planned_bv for o in committed)
    planned_closed = sum(o.planned_bv for o in closed_committed)
    actual_committed = sum(o.actual_bv or 0 for o in closed_committed)
    actual_stretch = sum(o.actual_bv or 0 for o in closed if not o.committed)
    actual = actual_committed + actual_stretch
    deps = [o for o in objs if o.depends_on]
    return {
        "objectives": len(objs),
        "committed": len(committed),
        "stretch": len(objs) - len(committed),
        "accepted": len(closed_committed),
        "stretch_accepted": sum(1 for o in closed if not o.committed and (o.actual_bv or 0) > 0),
        "planned_bv": planned,
        "actual_bv": actual,
        "actual_bv_stretch": actual_stretch,
        "predictability": round(actual / planned_closed, 3) if planned_closed else None,
        "objectives_met": sum(
            1 for o in closed_committed if (o.actual_bv or 0) >= 0.8 * o.planned_bv
        ),
        "dependencies": len(deps),
        "dependencies_on_time": sum(1 for o in deps if o.dependency_status == "on_time"),
        "dependencies_late": sum(1 for o in deps if o.dependency_status == "late"),
        "dependencies_missed": sum(1 for o in deps if o.dependency_status == "missed"),
        "sustaining_objectives": sum(1 for o in objs if o.investment == "sustaining"),
    }


# ------------------------------------------------------------------ investment scorecard


def _types(cfg: dict) -> tuple[list[dict], dict[str, str]]:
    types = cfg["engineering"]["investment"]["types"]
    kind_to = {k: t["id"] for t in types for k in t["kinds"]}
    return types, kind_to


def _effort(t: Task, cfg: dict, tl: Timeline) -> float:
    if t.effort_hours is not None:
        return float(t.effort_hours)
    eh = cfg["engineering"]["investment"]["effort_hours"]
    spec = eh.get(t.kind) or eh["feature"]
    when = (t.resolved_at or datetime.now(UTC).replace(tzinfo=None)).date()
    p = curve_at(cfg["curves"]["engineering_impact"], tl.position(when))
    return level(spec, p)


def _cycle_days(tasks: Sequence[Task]) -> float | None:
    xs = [D._hours(t.created_at, t.resolved_at) / 24 for t in tasks if t.resolved_at]
    return round(median(xs), 1) if xs else None


def scorecard(
    tasks: Sequence[Task],
    deploys: Sequence[Deployment],
    incidents: Sequence[Incident],
    days: float,
    cfg: dict,
    tl: Timeline,
) -> dict[str, Any]:
    types, kind_to = _types(cfg)
    rate = cfg["engineering"]["loaded_hourly_rate_usd"]
    weeks = max(days / 7, 1e-9)
    hours = {t.id: _effort(t, cfg, tl) for t in tasks}
    total_h = sum(hours.values()) or 1e-9
    dep_type = {d.id: d.change_type for d in deploys}
    out: dict[str, Any] = {}
    for ty in types:
        mine = [t for t in tasks if kind_to.get(t.kind, "new") == ty["id"]]
        h = sum(hours[t.id] for t in mine)
        deps = [d for d in deploys if d.change_type == ty["id"]]
        incs = [i for i in incidents if dep_type.get(i.deployment_id or -1) == ty["id"]]
        keys = D.dora(deps, incs, days)
        out[ty["id"]] = {
            "name": ty["name"],
            "items": len(mine),
            "items_per_week": round(len(mine) / weeks, 1),
            "cycle_days": _cycle_days(mine),
            "hours": round(h),
            "capacity_share": round(h / total_h, 3) if tasks else None,
            "cost_usd": round(h * rate),
            "cost_per_month_usd": round(h * rate / max(days / 30.4, 1e-9)),
            "cost_per_item_usd": round(h * rate / len(mine)) if mine else None,
            "hours_per_item": round(h / len(mine), 1) if mine else None,
            "ai_assisted_share": round(sum(1 for t in mine if t.ai_assisted) / len(mine), 2)
            if mine
            else None,
            "by_kind": {k: sum(1 for t in mine if t.kind == k) for k in ty["kinds"]},
            **keys,
        }
    return out


# KPI -> (label, higher is better, unit) for the baseline vs selected comparison
COMPARE = [
    ("capacity_share", "Share of capacity", None, "ratio"),
    ("cost_per_month_usd", "Engineering cost per month", None, "USD"),
    ("hours_per_item", "Hands-on hours per item", False, "hours"),
    ("items_per_week", "Items per week", True, "per week"),
    ("cycle_days", "Cycle time", False, "days"),
    ("cost_per_item_usd", "Cost per item", False, "USD"),
    ("deployment_frequency_per_week", "Deploys per week", True, "per week"),
    ("lead_time_hours", "Change lead time", False, "hours"),
    ("change_fail_rate", "Change fail rate", False, "ratio"),
    ("recovery_time_hours", "Recovery time", False, "hours"),
    ("ai_assisted_share", "AI-assisted share", True, "ratio"),
]


def compare(before: dict, after: dict) -> list[dict]:
    rows = []
    for key, label, higher, unit in COMPARE:
        b, a = before.get(key), after.get(key)
        change = None
        improved = None
        if b is not None and a is not None and b != 0:
            change = round((a - b) / b, 3)
            if higher is not None:
                improved = (a > b) if higher else (a < b)
        rows.append(
            {
                "kpi": key,
                "label": label,
                "unit": unit,
                "before": b,
                "after": a,
                "change": change,
                "improved": improved,
            }
        )
    return rows


def freed_capacity(
    cfg: dict, ts0: float, ts1: float, team: str | None, current: dict, days: int
) -> dict:
    """Engineer hours Claude Code saved on each investment type in the window, from the same
    skill-run events as the Business Value screen (so the two screens agree). Skills in shared
    categories (testing, review, planning, release) are split by capacity share."""
    from app.ops.value import EVENTS, _saved_min, baselines

    eng = cfg["engineering"]
    cats = eng["investment"]["ai_categories"]
    base = baselines()
    share = current["sustaining"]["capacity_share"] or 0.5
    saved = {"sustaining": 0.0, "new": 0.0}
    for e in EVENTS.all():
        if e.outcome != "completed" or not (ts0 <= e.ts < ts1) or (team and e.team != team):
            continue
        h = _saved_min(e, base) / 60
        cat = base.get(e.skill, ("Other", 0, 0))[0]
        if cat in cats["sustaining"]:
            saved["sustaining"] += h
        elif cat in cats["new"]:
            saved["new"] += h
        else:
            saved["sustaining"] += h * share
            saved["new"] += h * (1 - share)
    rate = eng["loaded_hourly_rate_usd"]
    months = max(days / 30.4, 1e-9)
    return {
        "hours": round(saved["sustaining"]),
        "usd": round(saved["sustaining"] * rate),
        "engineer_weeks_per_month": round(saved["sustaining"] / eng["hours_per_week"] / months, 1),
        "new_hours": round(saved["new"]),
        "new_usd": round(saved["new"] * rate),
    }


def objectives(db: Session, team: dict | None = None) -> list[PIObjective]:
    q = select(PIObjective)
    if team:
        q = q.where(PIObjective.team == team["id"])
    return list(db.scalars(q).all())

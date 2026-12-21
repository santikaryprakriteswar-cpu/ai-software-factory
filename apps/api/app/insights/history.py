"""Loads 12 months of engineering history (deploys, incidents, Jira items, Claude Code skill
runs) that follows the storyline in config/business_metrics.toml.

In production these rows arrive live: CI posts deploys, on-call tooling posts incidents, the
Jira webhook posts work items and the Claude Code hook posts skill runs. The history loader
gives a fresh environment the same shape of data. Rows are tagged so they can be replaced.
"""

import math
import random
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.insights import catalog, flow, investment
from app.insights.catalog import curve_at, level
from app.models import Deployment, Incident, Task
from app.ops.value import EVENTS, ValueEvent

DEPLOY_WEEKDAY = [1.2, 1.25, 1.2, 1.15, 0.9, 0.15, 0.15]
WORK_WEEKDAY = [1.15, 1.15, 1.1, 1.1, 1.0, 0.25, 0.25]


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    l_, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= l_:
            return k
        k += 1


def _norm(factors: list[float], d: date) -> float:
    return factors[d.weekday()] / (sum(factors) / 7)


def clear(db: Session) -> None:
    db.execute(delete(Incident).where(Incident.is_backfill.is_(True)))
    db.execute(delete(Deployment).where(Deployment.is_backfill.is_(True)))
    db.execute(delete(Task).where(Task.is_backfill.is_(True)))
    investment.clear_pi(db)
    flow.clear(db)
    db.commit()
    EVENTS.clear_backfill()


def load_history(db: Session, seed: int = 7) -> dict:
    clear(db)
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    eng = cfg["engineering"]
    dl = eng["delivery"]
    curves = cfg["curves"]
    teams = eng["teams"]
    head = sum(t["engineers"] for t in teams)
    rng = random.Random(seed)
    now = datetime.now(UTC).replace(tzinfo=None)
    adoption_end = curves["ai_adoption"][-1] or 1
    inv = eng["investment"]
    rng2 = random.Random(seed + 101)  # investment details; keeps the main sequence stable
    prs = flow.PRMaker(cfg, random.Random(seed + 202))  # own stream: PRs per deploy
    counters = {t["id"]: 1000 for t in teams}
    n_dep = n_inc = n_task = n_pr = 0
    # error diffusion per investment type: monthly change fail rates land close to the curve
    fail_acc = {"new": 0.37, "sustaining": 0.37}

    d = tl.start
    while d <= tl.end:
        pos = tl.position(d)
        p = curve_at(curves["engineering_impact"], pos)
        pb = curve_at(curves["business_impact"], pos)
        cfr = curve_at(curves["change_fail_rate"], pos)
        adopt = curve_at(curves["ai_adoption"], pos)
        sus = level(inv["sustaining_item_share"], p)
        f_sus = level(inv["sustaining_cfr_factor"], p)
        cfr_by = {"sustaining": cfr * f_sus, "new": cfr * max(0.2, (1 - sus * f_sus) / (1 - sus))}
        mix = [(k, sus * w) for k, w in inv["sustaining_mix"].items()] + [
            (k, (1 - sus) * w) for k, w in inv["new_mix"].items()
        ]
        for t in teams:
            share = t["engineers"] / head
            # --- deployments + incidents
            lam = level(dl["deploys_per_week"], p) / 7 * share * _norm(DEPLOY_WEEKDAY, d)
            for _ in range(_poisson(rng, lam)):
                at = datetime.combine(d, time(9)) + timedelta(minutes=rng.uniform(0, 600))
                if at > now:
                    continue
                lead = level(dl["lead_time_hours"], p) * rng.lognormvariate(0, 0.45)
                ctype = "sustaining" if rng2.random() < sus else "new"
                fail_acc[ctype] += cfr_by[ctype]
                fail = fail_acc[ctype] >= 1
                if fail:
                    fail_acc[ctype] -= 1
                dep = Deployment(
                    service=t["service"],
                    version=f"{d:%Y.%m.%d}-{rng.getrandbits(16):04x}",
                    commit_sha=f"{rng.getrandbits(40):010x}",
                    first_commit_at=at - timedelta(hours=lead),
                    deployed_at=at,
                    caused_failure=fail,
                    unplanned=fail and rng.random() < 0.6,
                    change_type=ctype,
                    is_backfill=True,
                )
                db.add(dep)
                n_dep += 1
                db.flush()
                n_pr += prs.make(db, dep, t, p, pos, cfr_by[ctype])
                if fail:
                    rec = level(dl["recovery_hours"], p) * rng.lognormvariate(0, 0.25)
                    detect = level(cfg["observability"]["detection_minutes"], p)
                    opened = at + timedelta(minutes=detect * rng.uniform(0.3, 1.7))
                    db.add(
                        Incident(
                            title=f"{t['service']}: regression after {dep.version}",
                            severity=rng.choice(["sev2", "sev3", "sev3"]),
                            deployment_id=dep.id,
                            opened_at=opened,
                            resolved_at=min(opened + timedelta(hours=rec), now),
                            is_backfill=True,
                        )
                    )
                    n_inc += 1
            # --- resolved Jira work items
            lam = level(dl["work_items_per_week"], p) / 7 * share * _norm(WORK_WEEKDAY, d)
            for _ in range(_poisson(rng, lam)):
                kind = rng.choices([k for k, _ in mix], [w for _, w in mix])[0]
                cycle_h = {
                    "feature": level(dl["feature_lead_days"], p) * 24,
                    "bug": level(dl["bug_turnaround_hours"], p),
                    "onboarding": level(cfg["b2b"]["partner_onboarding_days"], pb) * 24,
                    "upgrade": level(dl["bug_turnaround_hours"], p) * 2.2,
                    "ops": 30.0,
                }[kind] * rng.lognormvariate(0, 0.35)
                effort = level(inv["effort_hours"][kind], p) * rng2.lognormvariate(0, 0.3)
                done = datetime.combine(d, time(10)) + timedelta(minutes=rng.uniform(0, 480))
                if done > now:
                    continue
                counters[t["id"]] += 1
                db.add(
                    Task(
                        title=f"{kind.title()} work",
                        kind=kind,
                        effort_hours=round(effort, 1),
                        status="done",
                        jira_key=f"{t['jira']}-{counters[t['id']]}",
                        ai_assisted=rng.random()
                        < adopt / adoption_end * eng["ai"]["ai_assisted_items_end"],
                        is_backfill=True,
                        created_at=done - timedelta(hours=cycle_h),
                        resolved_at=done,
                    )
                )
                n_task += 1
        d += timedelta(days=1)
    n_obj = investment.load_pi_history(db, cfg, tl, rng2)
    db.commit()
    runs = _load_skill_runs(cfg, tl, rng, now)
    return {
        "deployments": n_dep,
        "incidents": n_inc,
        "work_items": n_task,
        "skill_runs": runs,
        "pi_objectives": n_obj,
        "pull_requests": n_pr,
        "from": tl.start.isoformat(),
        "to": tl.end.isoformat(),
    }


def _roster(cfg: dict) -> list[tuple[dict, str]]:
    """Engineers in adoption order, interleaved across teams (pilots come from every team)."""
    teams = cfg["engineering"]["teams"]
    out = []
    for i in range(max(t["engineers"] for t in teams)):
        for t in teams:
            if i < t["engineers"]:
                out.append((t, f"{t['id']}-eng-{i + 1}"))
    return out


def _load_skill_runs(cfg: dict, tl: catalog.Timeline, rng: random.Random, now: datetime) -> int:
    curves = cfg["curves"]
    ai = cfg["engineering"]["ai"]
    skills = ai["skills"]
    weights = [s["weight"] for s in skills]
    events: list[ValueEvent] = []
    for mi, m0 in enumerate(tl.month_starts):
        m1 = tl.month_starts[mi + 1] if mi + 1 < tl.months else catalog._add_month(m0)
        start = datetime.combine(m0, time())
        end = min(datetime.combine(m1, time()), now)
        if end <= start:
            continue
        frac = (end - start) / (datetime.combine(m1, time()) - start)
        roster = _roster(cfg)
        active = round(curves["ai_adoption"][mi] * len(roster))
        # Stable early adopters: the first `active` engineers in the roster use Claude Code.
        for t, engineer in roster[:active]:
            runs = ai["skill_runs_per_active_engineer_month"] * frac * rng.uniform(0.75, 1.25)
            for _ in range(max(round(runs), 1)):
                ts = start + (end - start) * rng.random()
                impact = curve_at(curves["engineering_impact"], tl.position(ts.date()))
                s = rng.choices(skills, weights)[0]
                realized = 0.15 + 0.85 * impact  # pilots save a little; the dip costs time
                events.append(
                    ValueEvent(
                        ts=ts.replace(tzinfo=UTC).timestamp(),
                        skill=s["skill"],
                        engineer=engineer,
                        jira_key=f"{t['jira']}-{rng.randint(1001, 1400)}",
                        outcome="completed" if rng.random() > 0.05 else "abandoned",
                        team=t["id"],
                        minutes_saved=(s["manual_min"] - s["assisted_min"]) * realized,
                        backfill=True,
                    )
                )
    EVENTS.extend(events)
    return len(events)

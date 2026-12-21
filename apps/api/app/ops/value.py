"""AI value model, following the DX AI Measurement Framework: utilization -> impact -> cost.

* Utilization: Claude Code skill runs, captured by the UserPromptSubmit hook
  (.claude/hooks/record_usage.py -> POST /ops/value/events). Active engineers per month.
* Impact: engineer-hours saved per run = manual baseline - assisted time, per skill
  (baselines in config/business_metrics.toml, timed on a sample of real tickets).
* Cost: AI spend per active engineer + training time (milestones in the config).

Net value = hours saved x loaded rate - AI spend - training cost. Plotted cumulatively per
month, it gives the J-curve: an early dip while people learn, then compounding returns.

Skill runs are written to the skill_runs table and cached in memory (EVENTS). The cache is
reloaded from the table when the API starts, so a restart never empties the value screens.
"""

import logging
import threading
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any

from app.insights import catalog

log = logging.getLogger("devpulse.value")


def baselines() -> dict[str, tuple[str, int, int]]:
    """skill -> (category, manual minutes, assisted minutes), from the config file."""
    cfg = catalog.load()
    return {
        s["skill"]: (s["category"], int(s["manual_min"]), int(s["assisted_min"]))
        for s in cfg["engineering"]["ai"]["skills"]
    }


def teams() -> list[dict]:
    return list(catalog.load()["engineering"]["teams"])


def team_for(jira_key: str | None) -> str | None:
    if not jira_key:
        return None
    prefix = jira_key.split("-")[0]
    return next((t["id"] for t in teams() if t["jira"] == prefix), None)


@dataclass
class ValueEvent:
    ts: float
    skill: str
    engineer: str
    jira_key: str | None
    outcome: str  # "completed" | "abandoned"
    team: str | None = None
    # Measured minutes saved for this run; None = use the skill's baseline delta.
    minutes_saved: float | None = None
    backfill: bool = False


class EventStore:
    """In-memory cache of skill runs, written through to the skill_runs table."""

    def __init__(self) -> None:
        self._events: list[ValueEvent] = []
        self._lock = threading.Lock()

    @staticmethod
    def _session():  # resolved at call time so tests can swap the database
        from app import db

        return db.SessionLocal()

    def _persist(self, events: list[ValueEvent]) -> None:
        from app.models import SkillRun

        if not events:
            return
        try:
            with self._session() as s:
                s.bulk_insert_mappings(
                    SkillRun,  # type: ignore[arg-type]
                    [
                        {
                            "ts": e.ts,
                            "skill": e.skill,
                            "engineer": e.engineer,
                            "jira_key": e.jira_key,
                            "outcome": e.outcome,
                            "team": e.team,
                            "minutes_saved": e.minutes_saved,
                            "is_backfill": e.backfill,
                        }
                        for e in events
                    ],
                )
                s.commit()
        except Exception as e:  # noqa: BLE001 - the in-memory copy still serves this process
            log.warning("skill runs not saved to the database: %s", e)

    def add(self, e: ValueEvent) -> None:
        with self._lock:
            self._events.append(e)
        self._persist([e])

    def extend(self, events: list[ValueEvent]) -> None:
        with self._lock:
            self._events.extend(events)
        self._persist(events)

    def all(self) -> list[ValueEvent]:
        with self._lock:
            return list(self._events)

    def since(self, seconds: float) -> list[ValueEvent]:
        cutoff = time.time() - seconds
        with self._lock:
            return [e for e in self._events if e.ts >= cutoff]

    def clear_backfill(self) -> None:
        from sqlalchemy import delete

        from app.models import SkillRun

        with self._lock:
            self._events = [e for e in self._events if not e.backfill]
        try:
            with self._session() as s:
                s.execute(delete(SkillRun).where(SkillRun.is_backfill.is_(True)))
                s.commit()
        except Exception as e:  # noqa: BLE001
            log.warning("old skill runs not removed from the database: %s", e)

    def hydrate(self) -> int:
        """Reload the cache from the database (called at API start-up)."""
        from sqlalchemy import select

        from app.models import SkillRun

        with self._session() as s:
            rows = s.scalars(select(SkillRun).order_by(SkillRun.ts)).all()
            events = [
                ValueEvent(
                    ts=r.ts,
                    skill=r.skill,
                    engineer=r.engineer,
                    jira_key=r.jira_key,
                    outcome=r.outcome,
                    team=r.team,
                    minutes_saved=r.minutes_saved,
                    backfill=r.is_backfill,
                )
                for r in rows
            ]
        with self._lock:
            self._events = events
        return len(events)


EVENTS = EventStore()


def _saved_min(e: ValueEvent, base: dict[str, tuple[str, int, int]]) -> float:
    if e.minutes_saved is not None:
        return e.minutes_saved
    _, manual, assisted = base.get(e.skill, ("Other", 60, 30))
    return manual - assisted


def _is_partial(m: date) -> bool:
    today = datetime.now(UTC).date()
    return m.year == today.year and m.month == today.month


def _month_key(ts: float) -> str:
    d = datetime.fromtimestamp(ts, UTC)
    return f"{d.year}-{d.month:02d}"


def report(
    events: list[ValueEvent],
    *,
    hourly_rate: float,
    spend_per_active_engineer: float,
    months: list[date],
    range_start: date,
    team: str | None = None,
    business_uplift: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Monthly J-curve over the whole measured period + totals for the selected range."""
    cfg = catalog.load()
    base = baselines()
    team_list = teams()
    if team:
        events = [e for e in events if e.team == team]
    engineers_total = sum(t["engineers"] for t in team_list if not team or t["id"] == team)
    done = [e for e in events if e.outcome == "completed"]
    training = {m["month"]: float(m.get("training_hours", 0)) for m in cfg["curves"]["milestones"]}

    by_month: dict[str, list[ValueEvent]] = defaultdict(list)
    for e in done:
        by_month[_month_key(e.ts)].append(e)

    first_in_range = date(range_start.year, range_start.month, 1)
    series: list[dict[str, Any]] = []
    cumulative, payback = 0.0, None
    for m in months:
        key = f"{m.year}-{m.month:02d}"
        evs = by_month.get(key, [])
        active = len({e.engineer for e in evs})
        hours = sum(_saved_min(e, base) for e in evs) / 60
        gross = hours * hourly_rate
        spend = active * spend_per_active_engineer
        train = training.get(key, 0.0) * engineers_total * hourly_rate
        uplift = (business_uplift or {}).get(key, 0.0)
        net = gross + uplift - spend - train
        prev = cumulative
        cumulative += net
        if payback is None and prev < 0 <= cumulative:
            payback = key
        series.append(
            {
                "month": key,
                "label": m.strftime("%b"),
                "runs": len(evs),
                "active_engineers": active,
                "adoption": round(active / engineers_total, 3) if engineers_total else 0,
                "hours_saved": round(hours, 1),
                "gross_value": round(gross),
                "business_uplift": round(uplift),
                "ai_spend": round(spend),
                "training_cost": round(train),
                "net_value": round(net),
                "cumulative_net": round(cumulative),
                "in_range": m >= first_in_range,
                "partial": _is_partial(m),
            }
        )
    trough = min(series, key=lambda s: s["cumulative_net"]) if series else None

    in_range = [e for e in done if datetime.fromtimestamp(e.ts, UTC).date() >= range_start]
    rng = [s for s in series if s["in_range"]]
    by_cat: dict[str, list[float]] = defaultdict(lambda: [0, 0.0])
    by_team: dict[str, list[float]] = defaultdict(lambda: [0, 0.0])
    for e in in_range:
        saved = _saved_min(e, base) / 60
        for bucket, k in (
            (by_cat, base.get(e.skill, ("Other", 0, 0))[0]),
            (by_team, e.team or "unassigned"),
        ):
            bucket[k][0] += 1
            bucket[k][1] += saved

    gross = sum(s["gross_value"] for s in rng)
    uplift = sum(s["business_uplift"] for s in rng)
    spend = sum(s["ai_spend"] for s in rng)
    train = sum(s["training_cost"] for s in rng)
    hours = sum(s["hours_saved"] for s in rng)
    n_months = max(len(rng), 1)
    full = [s for s in series if not s["partial"]]
    latest = full[-1] if full else (series[-1] if series else None)
    team_names = {t["id"]: t["name"] for t in team_list}
    invest = spend + train
    eng_cost = engineers_total * 160 * hourly_rate * n_months  # loaded payroll for the range
    net_total = gross + uplift - spend - train

    def rows(d: dict[str, list[float]], names: dict[str, str] | None = None) -> list[dict]:
        return [
            {
                "name": (names or {}).get(k, k),
                "runs": int(v[0]),
                "hours_saved": round(v[1], 1),
                "value_usd": round(v[1] * hourly_rate),
            }
            for k, v in sorted(d.items(), key=lambda kv: -kv[1][1])
        ]

    return {
        "engineers": engineers_total,
        "hourly_rate_usd": hourly_rate,
        "months": series,
        "payback_month": payback,
        "payback_months": next(
            (i + 1 for i, s_ in enumerate(series) if s_["month"] == payback), None
        ),
        "trough": {"month": trough["month"], "cumulative_net": trough["cumulative_net"]}
        if trough
        else None,
        "totals": {
            "runs": len(in_range),
            "hours_saved": round(hours, 1),
            "hours_per_engineer_week": round(hours / engineers_total / (n_months * 4.345), 2)
            if engineers_total
            else 0,
            "fte_equivalent": round(hours / n_months / 160, 2),
            "gross_value_usd": round(gross),
            "business_uplift_usd": round(uplift),
            "ai_spend_usd": round(spend),
            "training_cost_usd": round(train),
            "net_value_usd": round(net_total),
            "ai_investment_usd": round(invest),
            "cost_per_engineer_month_usd": round(invest / engineers_total / n_months)
            if engineers_total
            else 0,
            "engineering_cost_usd": round(eng_cost),
            "net_value_pct_of_engineering_cost": round(net_total / eng_cost, 4) if eng_cost else 0,
            "roi_multiple": round((gross + uplift) / (spend + train), 1) if spend + train else None,
            "adoption_latest": latest["adoption"] if latest else 0,
            "run_rate_net_annual_usd": round(latest["net_value"] * 12) if latest else 0,
            "run_rate_month": latest["month"] if latest else None,
            "run_rate_roi": round(latest["gross_value"] / latest["ai_spend"], 1)
            if latest and latest["ai_spend"]
            else None,
        },
        "categories": rows(by_cat),
        "teams": rows(by_team, team_names),
        "top_engineers": [
            {"engineer": k, "runs": v}
            for k, v in Counter(e.engineer for e in in_range).most_common(5)
        ],
        "recent": [asdict(e) for e in sorted(in_range, key=lambda e: -e.ts)[:10]],
    }

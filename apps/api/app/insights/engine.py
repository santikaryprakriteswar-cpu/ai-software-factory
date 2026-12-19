"""Turns the monthly storyline in business_metrics.toml into daily rows, then rolls them up for
any time range and filter combination. Deterministic: the same inputs give the same numbers."""

import calendar
import hashlib
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import Any

from app.insights.catalog import Timeline

RANGES: dict[str, tuple[str, int | None]] = {
    "30d": ("Last 30 days", 30),
    "90d": ("Last quarter", 91),
    "180d": ("Last 6 months", 182),
    "12m": ("Last 12 months", None),
}
DEFAULT_RANGE = "12m"

Row = dict[str, float]
# field -> "sum" | name of the weight field for a weighted mean
Spec = dict[str, str]


def unit_hash(*parts: object) -> float:
    """Stable pseudo-random number in [0, 1) for any key."""
    h = hashlib.blake2b("|".join(map(str, parts)).encode(), digest_size=8).digest()
    return int.from_bytes(h, "big") / 2**64


def noise(amp: float, *parts: object) -> float:
    """Multiplicative noise around 1.0, +/- amp."""
    return 1 + (unit_hash(*parts) * 2 - 1) * amp


def offset(amp: float, *parts: object) -> float:
    """Additive offset in [-amp, +amp] for a filter value (0 when the filter is 'all')."""
    if not any(p for p in parts[1:]):
        return 0.0
    return (unit_hash(*parts) * 2 - 1) * amp


def range_bounds(key: str, tl: Timeline) -> tuple[date, date]:
    _, days = RANGES.get(key, RANGES[DEFAULT_RANGE])
    end = tl.end
    start = tl.start if days is None else max(tl.start, end - timedelta(days=days - 1))
    return start, end


def baseline_bounds(tl: Timeline) -> tuple[date, date]:
    first = tl.month_starts[0]
    return first, date(first.year, first.month, calendar.monthrange(first.year, first.month)[1])


def days(start: date, end: date) -> Iterable[date]:
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def bucket_key(d: date, weekly: bool) -> tuple[str, str]:
    if weekly:
        monday = d - timedelta(days=d.weekday())
        return monday.isoformat(), monday.strftime("%b %d")
    return f"{d.year}-{d.month:02d}", d.strftime("%b")


def aggregate(rows: list[Row], spec: Spec) -> dict[str, float]:
    out: dict[str, float] = {}
    for field, how in spec.items():
        if how == "sum":
            out[field] = sum(r[field] for r in rows)
        else:
            w = sum(r[how] for r in rows)
            out[field] = sum(r[field] * r[how] for r in rows) / w if w else 0.0
    return out


def series(
    start: date, end: date, make_row: Callable[[date], Row], spec: Spec
) -> tuple[dict[str, float], list[dict[str, Any]], int]:
    """Totals for the range, plus a trend (weekly for <= ~3 months, otherwise monthly)."""
    weekly = (end - start).days <= 100
    rows: list[Row] = []
    groups: dict[str, tuple[str, list[Row]]] = {}
    for d in days(start, end):
        r = make_row(d)
        rows.append(r)
        k, label = bucket_key(d, weekly)
        groups.setdefault(k, (label, []))[1].append(r)
    trend = [
        {"period": k, "label": label, "days": len(rs), **_round(aggregate(rs, spec))}
        for k, (label, rs) in groups.items()
    ]
    return aggregate(rows, spec), trend, len(rows)


def _round(d: dict[str, float]) -> dict[str, float]:
    return {k: round(v, 4) for k, v in d.items()}


def per_month(total: float, n_days: int) -> float:
    return total / max(n_days, 1) * 30.44


def kpi(
    kid: str,
    label: str,
    unit: str,
    value: float,
    baseline: float,
    better: str,
    spark: list[float],
    hint: str = "",
) -> dict[str, Any]:
    """One KPI tile. better = 'up' | 'down'."""
    change = (value - baseline) / baseline if baseline else None
    improved = None if change is None else (change > 0) == (better == "up")
    return {
        "id": kid,
        "label": label,
        "unit": unit,
        "value": round(value, 4),
        "baseline": round(baseline, 4),
        "change": None if change is None else round(change, 4),
        "better": better,
        "improved": improved,
        "spark": [round(s, 4) for s in spark],
        "hint": hint,
    }

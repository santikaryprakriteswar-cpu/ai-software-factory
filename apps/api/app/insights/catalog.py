"""Loads config/business_metrics.toml: the single source for every business and productivity
number in EngineeringPulse. Reloaded automatically when the file changes."""

import calendar
import tomllib
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import get_settings

_cache: dict[str, Any] = {"mtime": None, "path": None, "data": None}


def load() -> dict[str, Any]:
    path = Path(get_settings().business_metrics_file)
    mtime = path.stat().st_mtime
    if _cache["data"] is None or _cache["mtime"] != mtime or _cache["path"] != path:
        with path.open("rb") as f:
            _cache.update(data=tomllib.load(f), mtime=mtime, path=path)
    return _cache["data"]


def today() -> date:
    return datetime.now(UTC).date()


@dataclass(frozen=True)
class Timeline:
    start: date  # first day of the first measured month
    months: int

    @property
    def month_starts(self) -> list[date]:
        out, d = [], self.start
        for _ in range(self.months):
            out.append(d)
            d = _add_month(d)
        return out

    @property
    def end(self) -> date:
        """Last day with data: the end of the last month, or today if earlier."""
        last = _add_month(self.month_starts[-1]) - timedelta(days=1)
        return min(last, today())

    def position(self, d: date) -> float:
        """Continuous month position: 0.0 = middle of the first month."""
        m = (d.year - self.start.year) * 12 + d.month - self.start.month
        dim = calendar.monthrange(d.year, d.month)[1]
        return m + (d.day - 0.5) / dim - 0.5

    def month_index(self, d: date) -> int:
        return (d.year - self.start.year) * 12 + d.month - self.start.month


def _add_month(d: date) -> date:
    return date(d.year + (d.month // 12), d.month % 12 + 1, 1)


def timeline(cfg: dict | None = None) -> Timeline:
    org = (cfg or load())["organization"]
    s = date.fromisoformat(str(org["measurement_start"]))
    return Timeline(start=date(s.year, s.month, 1), months=int(org.get("months", 12)))


def curve_at(values: list[float], pos: float) -> float:
    """Linear interpolation of a monthly curve at a continuous month position."""
    if pos <= 0:
        return float(values[0])
    if pos >= len(values) - 1:
        return float(values[-1])
    i = int(pos)
    f = pos - i
    return float(values[i]) * (1 - f) + float(values[i + 1]) * f


def level(metric: dict, progress: float) -> float:
    """Value of a {start, end} metric at a given progress (0 = start, 1 = end; may dip < 0)."""
    return float(metric["start"]) + (float(metric["end"]) - float(metric["start"])) * progress

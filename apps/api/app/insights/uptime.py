"""Uptime: availability per service against its SLO, error budget, incidents, MTTD / MTTR /
MTBF, and live synthetic probes.

Availability comes from the incidents table: user-impact minutes = how long each incident was
open x the share of users its severity affects ([uptime] impact). In production incidents
arrive from PagerDuty / Opsgenie; the probes check real health URLs when the screen loads.
"""

import asyncio
import time
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.insights import catalog
from app.insights import engine as E
from app.models import Deployment, Incident

router = APIRouter(prefix="/uptime", tags=["uptime"])


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _dt(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def _client() -> httpx.AsyncClient:  # test hook
    return httpx.AsyncClient(timeout=3.0, follow_redirects=False)


async def probe(probes: list[dict]) -> list[dict[str, Any]]:
    async with _client() as c:

        async def one(p: dict) -> dict[str, Any]:
            t0 = time.perf_counter()
            try:
                r = await c.get(p["url"])
                ok = r.status_code < 400
                code: int | None = r.status_code
                err = ""
            except httpx.HTTPError as e:
                ok, code, err = False, None, type(e).__name__
            return {
                "name": p["name"],
                "url": p["url"],
                "up": ok,
                "status_code": code,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error": err,
                "checked_at": _now().isoformat() + "Z",
            }

        return list(await asyncio.gather(*(one(p) for p in probes)))


def _incidents(
    db: Session, start: datetime, end: datetime
) -> list[tuple[Incident, Deployment | None]]:
    q = (
        select(Incident, Deployment)
        .join(Deployment, Incident.deployment_id == Deployment.id, isouter=True)
        .where(Incident.opened_at >= start, Incident.opened_at < end)
    )
    return [(i, d) for i, d in db.execute(q).all()]


def _impact_minutes(i: Incident, impact: dict, now: datetime, clip_end: datetime) -> float:
    end = min(i.resolved_at or now, clip_end)
    mins = max((end - i.opened_at).total_seconds() / 60, 0)
    return mins * float(impact.get(i.severity, 0.1))


def service_stats(
    rows: list[tuple[Incident, Deployment | None]],
    service: str,
    slo: float,
    start: datetime,
    end: datetime,
    impact: dict,
) -> dict[str, Any]:
    now = _now()
    mine = [(i, d) for i, d in rows if (d.service if d else "other") == service]
    total_min = max((end - start).total_seconds() / 60, 1)
    down = sum(_impact_minutes(i, impact, now, end) for i, _ in mine)
    budget = total_min * (1 - slo)
    ttr = [(i.resolved_at - i.opened_at).total_seconds() / 3600 for i, _ in mine if i.resolved_at]
    ttd = [(i.opened_at - d.deployed_at).total_seconds() / 60 for i, d in mine if d is not None]
    sev: dict[str, int] = defaultdict(int)
    for i, _ in mine:
        sev[i.severity] += 1
    avail = 1 - down / total_min
    return {
        "service": service,
        "slo": slo,
        "availability": round(avail, 5),
        "meets_slo": avail >= slo,
        "impact_minutes": round(down, 1),
        "budget_minutes": round(budget, 1),
        "budget_used": round(down / budget, 3) if budget else None,
        "incidents": len(mine),
        "by_severity": dict(sev),
        "mttr_hours": round(median(ttr), 2) if ttr else None,
        "mttd_minutes": round(median(ttd), 1) if ttd else None,
        "mtbf_days": round(total_min / 1440 / len(mine), 1) if mine else None,
    }


@router.get("")
async def uptime(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    up = cfg["uptime"]
    impact = up["impact"]
    internal = set(up.get("internal_services", []))
    teams = cfg["engineering"]["teams"]
    now = _now()

    def slo_for(svc: str) -> float:
        return float(up["slo_internal"] if svc in internal else up["slo"])

    start_d, end_d = E.range_bounds(range, tl)
    start, end = _dt(start_d), min(_dt(end_d) + timedelta(days=1), now)
    rows = _incidents(db, start, end)
    services = [
        {
            **service_stats(rows, t["service"], slo_for(t["service"]), start, end, impact),
            "team": t["name"],
            "customer_facing": t["service"] not in internal,
        }
        for t in teams
    ]

    months = []
    for i, m in enumerate(tl.month_starts):
        m0 = _dt(m)
        if m0 >= now:
            break
        m1 = min(_dt(tl.month_starts[i + 1]) if i + 1 < tl.months else now, now)
        mrows = _incidents(db, m0, m1)
        per = {
            t["service"]: service_stats(mrows, t["service"], slo_for(t["service"]), m0, m1, impact)
            for t in teams
        }
        facing = [v for k, v in per.items() if k not in internal]
        ttd = [v["mttd_minutes"] for v in per.values() if v["mttd_minutes"] is not None]
        months.append(
            {
                "month": f"{m.year}-{m.month:02d}",
                "label": m.strftime("%b"),
                "in_range": m >= date(start_d.year, start_d.month, 1),
                "availability": round(sum(v["availability"] for v in facing) / len(facing), 5)
                if facing
                else None,
                "services_meeting_slo": sum(1 for v in per.values() if v["meets_slo"]),
                "incidents": sum(v["incidents"] for v in per.values()),
                "mttd_minutes": round(median(ttd), 1) if ttd else None,
                "by_service": {k: v["availability"] for k, v in per.items()},
            }
        )

    recent = sorted(rows, key=lambda r: r[0].opened_at, reverse=True)[:10]
    facing = [s for s in services if s["customer_facing"]]
    return {
        "range": {"key": range, "from": start_d.isoformat(), "to": end_d.isoformat()},
        "slo": up["slo"],
        "slo_internal": up["slo_internal"],
        "source": up.get("source", ""),
        "availability": round(sum(s["availability"] for s in facing) / len(facing), 5)
        if facing
        else None,
        "services": services,
        "months": months,
        "probes": await probe(up.get("probes", [])),
        "recent": [
            {
                "id": i.id,
                "title": i.title,
                "service": d.service if d else "other",
                "severity": i.severity,
                "opened_at": i.opened_at.isoformat() + "Z",
                "resolved_at": i.resolved_at.isoformat() + "Z" if i.resolved_at else None,
                "hours_open": round(
                    ((i.resolved_at or now) - i.opened_at).total_seconds() / 3600, 2
                ),
                "impact_minutes": round(_impact_minutes(i, impact, now, now), 1),
                "deploy": d.version if d else None,
            }
            for i, d in recent
        ],
    }

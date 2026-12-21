"""Executive, B2B (Marketplace), B2C (HelixVM) and provider-network dashboards."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.insights import business, catalog
from app.insights import engine as E
from app.insights import flow as FL
from app.insights import investment as INV
from app.insights import tooling as TL
from app.ops import dora as D
from app.ops.dora_router import _dt, _load, _team, delivery
from app.ops.router import value_report

router = APIRouter(prefix="/insights", tags=["insights"])


def _opts(items: list[dict]) -> list[dict[str, str]]:
    return [{"id": i["id"], "name": i["name"]} for i in items]


@router.get("/meta")
def meta() -> dict[str, Any]:
    """Organization, filter options and the storyline milestones."""
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    org = cfg["organization"]
    return {
        "organization": {
            k: org[k]
            for k in (
                "company",
                "b2c_brand",
                "environment",
                "cloud_region",
                "headquarters",
                "states_covered",
            )
        },
        "measurement": {
            "from": tl.start.isoformat(),
            "to": tl.end.isoformat(),
            "months": tl.months,
        },
        "ranges": [{"id": k, "name": v[0]} for k, v in E.RANGES.items()],
        "default_range": E.DEFAULT_RANGE,
        "regions": _opts(org["regions"]),
        "segments": _opts(cfg["b2b"]["segments"]),
        "visit_types": _opts(cfg["b2c"]["visit_types"]),
        "payers": _opts(cfg["b2c"]["payers"]),
        "conditions": _opts(cfg["b2c"]["conditions"]),
        "channels": _opts(cfg["b2c"]["channels"]),
        "teams": _opts(cfg["engineering"]["teams"]),
        "milestones": cfg["curves"]["milestones"],
    }


@router.get("/b2b")
def b2b(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    segment: str | None = None,
    region: str | None = None,
):
    return business.b2b(range, segment, region)


@router.get("/b2c")
def b2c(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    region: str | None = None,
    visit_type: str | None = None,
    payer: str | None = None,
    condition: str | None = None,
    channel: str | None = None,
):
    return business.b2c(range, region, visit_type, payer, condition, channel)


@router.get("/providers")
def providers(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    region: str | None = None,
):
    return business.providers(range, region)


@router.get("/overview")
def overview(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    region: str | None = None,
    db: Session = Depends(get_db),
):
    """One page for the executive team: business outcomes, delivery and AI value together."""
    bb = business.b2b(range, None, region)
    bc = business.b2c(range, region)
    pv = business.providers(range, region)
    dv = delivery(range=range, team=None, db=db)
    val = value_report(range=range, team=None, lens="engineering")
    pick = {k["id"]: k for k in bb["kpis"]}
    pick_c = {k["id"]: k for k in bc["kpis"]}
    pick_p = {k["id"]: k for k in pv["kpis"]}
    revenue = E.kpi(
        "revenue",
        "Platform + visit revenue / month",
        "usd",
        pick["revenue"]["value"] + pick_c["revenue"]["value"],
        pick["revenue"]["baseline"] + pick_c["revenue"]["baseline"],
        "up",
        [a + b for a, b in zip(pick["revenue"]["spark"], pick_c["revenue"]["spark"], strict=False)],
        "B2B order fees + HelixVM visits",
    )
    dk = {k["kpi"]: k for k in dv["kpis"]}
    return {
        "range": bb["range"],
        "business": [
            revenue,
            pick["orders"],
            pick_c["visits"],
            pick["onboarding"],
            pick_c["ttt"],
            pick_p["throughput"],
        ],
        "delivery": {
            "kpis": [
                dk[k]
                for k in (
                    "deployment_frequency_per_week",
                    "lead_time_hours",
                    "change_fail_rate",
                    "recovery_time_hours",
                )
            ],
            "tier_before": dv["baseline"]["overall_tier"],
            "tier_now": dv["current"]["overall_tier"],
        },
        "ai": {
            "totals": val["totals"],
            "payback_month": val["payback_month"],
            "trough": val["trough"],
            "months": val["months"],
        },
        "milestones": val["milestones"],
        "partners_live": bb["partners_live"],
        "physicians": pv["physicians"],
    }


@router.get("/investment")
def investment(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    team: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Sustaining vs new products & features: DORA keys, velocity, cost and AI share for each,
    by month and by SAFe Program Increment."""
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    t = _team(team)
    eng = cfg["engineering"]
    inv = eng["investment"]
    now = datetime.now(UTC).replace(tzinfo=None)

    def period(start: datetime, end: datetime) -> dict:
        end = min(end, now)
        deploys, incidents, tasks = _load(db, start, end, t)
        span = max((end - start).total_seconds() / 86400, 1)
        return INV.scorecard(tasks, deploys, incidents, span, cfg, tl)

    start, end = E.range_bounds(range, tl)
    # Baseline = the first Program Increment (12 weeks). A single month holds too few
    # deploys per investment type to give a fair change fail or recovery rate.
    first_pi = INV.pis(tl, cfg=cfg)[0]
    b0, b1 = first_pi["from"], first_pi["to"]
    current = period(_dt(start), _dt(end) + timedelta(days=1))
    baseline = period(_dt(b0), _dt(b1) + timedelta(days=1))

    months = []
    for i, m in enumerate(tl.month_starts):
        if _dt(m) >= now:
            break
        nxt = tl.month_starts[i + 1] if i + 1 < len(tl.month_starts) else None
        sc = period(_dt(m), _dt(nxt) if nxt else now)
        row: dict[str, Any] = {
            "month": f"{m.year}-{m.month:02d}",
            "label": m.strftime("%b"),
            "in_range": m >= date(start.year, start.month, 1),
        }
        for ty, v in sc.items():
            for k in (
                "capacity_share",
                "hours",
                "cost_usd",
                "items",
                "change_fail_rate",
                "lead_time_hours",
                "cycle_days",
                "hours_per_item",
            ):
                row[f"{ty}_{k}"] = v[k]
        months.append(row)

    rng_end = min(_dt(end) + timedelta(days=1), now)
    rng_days = max((rng_end - _dt(start)).days, 1)
    freed = INV.freed_capacity(
        cfg,
        _dt(start).replace(tzinfo=UTC).timestamp(),
        rng_end.replace(tzinfo=UTC).timestamp(),
        t["id"] if t else None,
        current,
        rng_days,
    )
    freed["new_share_before"] = baseline["new"]["capacity_share"]
    freed["new_share_after"] = current["new"]["capacity_share"]

    objs = INV.objectives(db, t)
    team_names = {x["id"]: x["name"] for x in eng["teams"]}
    pi_rows = []
    for pi in INV.pis(tl, None, cfg):
        mine = [o for o in objs if o.pi == pi["id"]]
        sc = period(_dt(pi["from"]), _dt(pi["to"]) + timedelta(days=1))
        pi_rows.append(
            {
                "id": pi["id"],
                "from": pi["from"].isoformat(),
                "to": pi["to"].isoformat(),
                "status": pi["status"],
                **INV.pi_summary(mine),
                "sustaining_capacity_share": sc["sustaining"]["capacity_share"],
                "new_capacity_share": sc["new"]["capacity_share"],
                "deploys": sc["new"]["deployments"] + sc["sustaining"]["deployments"],
                "new_change_fail_rate": sc["new"]["change_fail_rate"],
                "sustaining_change_fail_rate": sc["sustaining"]["change_fail_rate"],
                "objective_list": [
                    {
                        "team": team_names.get(o.team, o.team),
                        "title": o.title,
                        "investment": o.investment,
                        "committed": o.committed,
                        "planned_bv": o.planned_bv,
                        "actual_bv": o.actual_bv,
                        "depends_on": team_names.get(o.depends_on, o.depends_on),
                        "dependency_status": o.dependency_status,
                    }
                    for o in sorted(mine, key=lambda o: (o.team, not o.committed, -o.planned_bv))
                ],
            }
        )

    return {
        "range": {"key": range, "from": start.isoformat(), "to": end.isoformat()},
        "team": t["name"] if t else None,
        "types": [{"id": x["id"], "name": x["name"], "kinds": x["kinds"]} for x in inv["types"]],
        "target_sustaining_capacity": inv.get("target_sustaining_capacity"),
        "baseline": baseline,
        "current": current,
        "compare": {ty: INV.compare(baseline[ty], current[ty]) for ty in current},
        "freed": freed,
        "months": months,
        "pis": pi_rows,
        "pi_target": [0.8, 1.0],
    }


@router.get("/code-flow")
def code_flow(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    team: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Pull request flow and the "faster, but breaking more?" check: AI adoption against change
    fail rate, rework and PR size, month by month and AI-assisted vs not."""
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    t = _team(team)
    eng = cfg["engineering"]
    fcfg = eng["pr_flow"]
    budget = int(fcfg["pr_size_budget"])
    engineers = t["engineers"] if t else sum(x["engineers"] for x in eng["teams"])
    now = datetime.now(UTC).replace(tzinfo=None)

    def period(s: datetime, e: datetime) -> dict:
        e = min(e, now)
        span = max((e - s).total_seconds() / 86400, 1)
        deploys, incidents, _ = _load(db, s, e, t)
        prs = FL.load(db, s, e, t)
        return {
            "prs": prs,
            "span": span,
            "dora": D.dora(deploys, incidents, span),
            "flow": FL.summary(prs, span, budget, engineers),
        }

    start, end = E.range_bounds(range, tl)
    b0, b1 = E.baseline_bounds(tl)
    cur = period(_dt(start), _dt(end) + timedelta(days=1))
    base = period(_dt(b0), _dt(b1) + timedelta(days=1))

    months = []
    peak: dict[str, Any] | None = None
    for i, m in enumerate(tl.month_starts):
        if _dt(m) >= now:
            break
        nxt = tl.month_starts[i + 1] if i + 1 < len(tl.month_starts) else None
        pm = period(_dt(m), _dt(nxt) if nxt else now)
        split = FL.by_ai(pm["prs"], pm["span"], budget, engineers)
        row = {
            "month": f"{m.year}-{m.month:02d}",
            "label": m.strftime("%b"),
            "in_range": m >= date(start.year, start.month, 1),
            "ai_share": pm["flow"]["ai_share"],
            "change_fail_rate": pm["dora"]["change_fail_rate"],
            "lead_time_hours": pm["dora"]["lead_time_hours"],
            "deploys_per_week": pm["dora"]["deployment_frequency_per_week"],
            "rework_rate": pm["flow"]["rework_rate"],
            "median_lines": pm["flow"]["median_lines"],
            "pickup_hours": pm["flow"]["pickup_hours"],
            "cycle_hours": pm["flow"]["cycle_hours"],
            "ai_median_lines": split["ai"]["median_lines"],
            "human_median_lines": split["human"]["median_lines"],
            "ai_rework_rate": split["ai"]["rework_rate"],
            "human_rework_rate": split["human"]["rework_rate"],
        }
        if row["change_fail_rate"] is not None and (
            peak is None or row["change_fail_rate"] > peak["change_fail_rate"]
        ):
            peak = row
        months.append(row)

    recent = sorted(cur["prs"], key=lambda p: p.deployed_at or now, reverse=True)[:12]
    team_names = {x["id"]: x["name"] for x in eng["teams"]}
    return {
        "range": {"key": range, "from": start.isoformat(), "to": end.isoformat()},
        "team": t["name"] if t else None,
        "budget_lines": budget,
        "rework_days": fcfg["rework_days"],
        "stages": [{"id": k, "name": n, "detail": d} for k, n, d in FL.STAGES],
        "verdict": FL.verdict(base, cur),
        "peak": {
            "month": peak["month"],
            "label": peak["label"],
            "change_fail_rate": peak["change_fail_rate"],
        }
        if peak
        else None,
        "baseline": {
            "dora": base["dora"],
            "flow": base["flow"],
            **FL.by_ai(base["prs"], base["span"], budget, engineers),
        },
        "current": {
            "dora": cur["dora"],
            "flow": cur["flow"],
            **FL.by_ai(cur["prs"], cur["span"], budget, engineers),
        },
        "months": months,
        "buckets": FL.buckets(cur["prs"]),
        "guardrails": fcfg.get("guardrails", []),
        "recent": [
            {
                "number": p.number,
                "team": team_names.get(p.team, p.team),
                "author": p.author,
                "jira_key": p.jira_key,
                "ai_assisted": p.ai_assisted,
                "lines": p.lines_changed,
                "files": p.files_changed,
                **{f"{k}_hours": v for k, v in FL.stage_hours(p).items()},
                "cycle_hours": FL._h(p.first_commit_at, p.deployed_at),
                "deployed_at": p.deployed_at.isoformat() if p.deployed_at else None,
                "caused_failure": p.caused_failure,
                "reworked": p.reworked,
            }
            for p in recent
        ],
    }


@router.get("/tooling")
def tooling(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """AI tooling strategy: each tool's status, adoption, cost by month and return."""
    tl = catalog.timeline()
    start, end = E.range_bounds(range, tl)
    val = value_report(range=range, team=None, lens="engineering")
    return {
        "range": {"key": range, "from": start.isoformat(), "to": end.isoformat()},
        **TL.build(db, val, start),
    }

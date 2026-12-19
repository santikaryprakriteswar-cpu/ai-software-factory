"""Executive, B2B (Marketplace), B2C (HelixVM) and provider-network dashboards."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.insights import business, catalog
from app.insights import engine as E
from app.ops.dora_router import delivery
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

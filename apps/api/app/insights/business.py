"""B2B (Cirventis Marketplace), B2C (HelixVM) and provider-network (Cirventis Doctor) metrics."""

import calendar
from datetime import date
from typing import Any

from app.insights import engine as E
from app.insights.catalog import Timeline, curve_at, level, load, timeline

B2B_WEEKDAY = [1.18, 1.15, 1.12, 1.10, 1.05, 0.30, 0.20]  # business partners: weekday-heavy
B2C_WEEKDAY = [1.10, 1.04, 1.00, 1.00, 0.98, 0.92, 0.96]  # patients: 24/7, softer weekends


def _wd(factors: list[float], d: date) -> float:
    return factors[d.weekday()] / (sum(factors) / 7)


def _dim(d: date) -> int:
    return calendar.monthrange(d.year, d.month)[1]


def _pick(items: list[dict], key: str | None) -> dict | None:
    if not key or key == "all":
        return None
    for it in items:
        if it["id"] == key:
            return it
    return None


def _share(item: dict | None) -> float:
    return float(item["share"]) if item else 1.0


def _id(item: dict | None) -> str:
    return item["id"] if item else ""


def _ctx(range_key: str) -> tuple[dict, Timeline, date, date]:
    cfg = load()
    tl = timeline(cfg)
    start, end = E.range_bounds(range_key, tl)
    return cfg, tl, start, end


def _progress(cfg: dict, tl: Timeline, d: date, curve: str = "business_impact") -> float:
    return curve_at(cfg["curves"][curve], tl.position(d))


# ------------------------------------------------------------------------------------- B2B
B2B_SPEC = {
    "referrals": "sum",
    "orders": "sum",
    "revenue": "sum",
    "conversion": "referrals",
    "first_pass": "orders",
    "rework": "orders",
    "turnaround_h": "orders",
    "onboarding_days": "one",
    "new_partners": "sum",
    "progress": "referrals",
    "one": "sum",
}


def _b2b_row(cfg: dict, tl: Timeline, seg: dict | None, reg: dict | None):
    b = cfg["b2b"]
    sid, rid = _id(seg), _id(reg)
    mult = _share(seg) * _share(reg)

    def row(d: date) -> E.Row:
        p = _progress(cfg, tl, d)
        referrals = (
            level(b["referrals_per_month"], p)
            * mult
            / _dim(d)
            * _wd(B2B_WEEKDAY, d)
            * E.noise(0.08, "b2b", sid, rid, d)
        )
        conv = level(b["funnel"][-1], p) + E.offset(0.03, "conv", sid, rid)
        orders = referrals * conv
        return {
            "referrals": referrals,
            "orders": orders,
            "revenue": orders * float(b["revenue_per_order_usd"]),
            "conversion": conv,
            "first_pass": min(
                0.995, level(b["first_pass_approval"], p) + E.offset(0.025, "fp", sid, rid)
            ),
            "rework": max(
                0.005, level(b["documentation_rework"], p) + E.offset(0.015, "rw", sid, rid)
            ),
            "turnaround_h": level(b["referral_to_order_hours"], p)
            * (1 + E.offset(0.18, "ta", sid, rid))
            * E.noise(0.06, "ta", sid, rid, d),
            "onboarding_days": level(b["partner_onboarding_days"], p)
            * (1 + E.offset(0.2, "on", sid)),
            "new_partners": level(b["new_partners_per_month"], p) * _share(seg) / _dim(d),
            "progress": p,
            "one": 1.0,
        }

    return row


def b2b(
    range_key: str = E.DEFAULT_RANGE, segment: str | None = None, region: str | None = None
) -> dict[str, Any]:
    cfg, tl, start, end = _ctx(range_key)
    b = cfg["b2b"]
    seg = _pick(b["segments"], segment)
    reg = _pick(cfg["organization"]["regions"], region)
    row = _b2b_row(cfg, tl, seg, reg)
    tot, trend, n = E.series(start, end, row, B2B_SPEC)
    b0, b1 = E.baseline_bounds(tl)
    base, _, bn = E.series(b0, b1, row, B2B_SPEC)

    total_partners = sum(s["partners"] for s in b["segments"])
    partners_now = round((seg["partners"] if seg else total_partners) * (_share(reg) if reg else 1))
    partners_now = max(partners_now, 1)

    def spark(f: str, per_month_scale: bool = False) -> list[float]:
        return [E.per_month(t[f], t["days"]) if per_month_scale else t[f] for t in trend]

    kpis = [
        E.kpi(
            "orders",
            "Claim-ready orders / month",
            "count",
            E.per_month(tot["orders"], n),
            E.per_month(base["orders"], bn),
            "up",
            spark("orders", True),
        ),
        E.kpi(
            "first_pass",
            "First-pass payer approval",
            "pct",
            tot["first_pass"],
            base["first_pass"],
            "up",
            spark("first_pass"),
        ),
        E.kpi(
            "turnaround",
            "Referral → signed order",
            "hours",
            tot["turnaround_h"],
            base["turnaround_h"],
            "down",
            spark("turnaround_h"),
            "median",
        ),
        E.kpi(
            "onboarding",
            "Partner go-live time",
            "days",
            tot["onboarding_days"],
            base["onboarding_days"],
            "down",
            spark("onboarding_days"),
            "contract → first order",
        ),
        E.kpi(
            "rework",
            "Documentation rework",
            "pct",
            tot["rework"],
            base["rework"],
            "down",
            spark("rework"),
        ),
        E.kpi(
            "revenue",
            "Platform revenue / month",
            "usd",
            E.per_month(tot["revenue"], n),
            E.per_month(base["revenue"], bn),
            "up",
            spark("revenue", True),
        ),
    ]

    avg_p = tot["progress"]
    funnel = []
    for i, st in enumerate(b["funnel"]):
        off = (
            0 if i == 0 else E.offset(0.03, "conv", _id(seg), _id(reg)) * i / (len(b["funnel"]) - 1)
        )
        funnel.append(
            {
                "stage": st["stage"],
                "baseline": round(level(st, base["progress"]) + off, 4),
                "current": round(level(st, avg_p) + off, 4),
            }
        )

    segments = []
    for s in b["segments"]:
        st, _, sn = E.series(start, end, _b2b_row(cfg, tl, s, reg), B2B_SPEC)
        segments.append(
            {
                "id": s["id"],
                "name": s["name"],
                "partners": max(1, round(s["partners"] * (_share(reg) if reg else 1))),
                "orders_per_month": round(E.per_month(st["orders"], sn)),
                "first_pass": round(st["first_pass"], 4),
                "turnaround_h": round(st["turnaround_h"], 1),
                "onboarding_days": round(st["onboarding_days"], 1),
                "revenue": round(st["revenue"]),
            }
        )
    regions = []
    for r in cfg["organization"]["regions"]:
        rt, _, rn = E.series(start, end, _b2b_row(cfg, tl, seg, r), {"orders": "sum"})
        regions.append(
            {
                "id": r["id"],
                "name": r["name"],
                "orders_per_month": round(E.per_month(rt["orders"], rn)),
            }
        )

    return {
        "range": {"key": range_key, "from": start.isoformat(), "to": end.isoformat()},
        "partners_live": partners_now,
        "new_partners": round(tot["new_partners"], 1),
        "kpis": kpis,
        "trend": [
            {
                k: t[k]
                for k in (
                    "period",
                    "label",
                    "days",
                    "orders",
                    "referrals",
                    "first_pass",
                    "turnaround_h",
                    "revenue",
                )
            }
            for t in trend
        ],
        "funnel": funnel,
        "segments": segments,
        "regions": regions,
    }


# ------------------------------------------------------------------------------------- B2C
B2C_SPEC = {
    "checkins": "sum",
    "visits": "sum",
    "revenue": "sum",
    "completion": "checkins",
    "ttt_min": "visits",
    "csat": "visits",
    "repeat": "visits",
    "progress": "checkins",
}


def _b2c_row(cfg: dict, tl: Timeline, f: dict[str, dict | None]):
    c = cfg["b2c"]
    keys = tuple(_id(v) for v in f.values())
    mult = 1.0
    for v in f.values():
        mult *= _share(v)
    vt = _id(f.get("visit_type"))
    ttt_factor = {"fasttrack": 1.12, "video": 0.78}.get(vt, 1.0)

    def row(d: date) -> E.Row:
        p = _progress(cfg, tl, d)
        checkins = (
            level(c["checkins_per_month"], p)
            * mult
            / _dim(d)
            * _wd(B2C_WEEKDAY, d)
            * E.noise(0.07, "b2c", *keys, d)
        )
        comp = level(c["funnel"][-1], p) + E.offset(0.03, "comp", *keys)
        visits = checkins * comp
        return {
            "checkins": checkins,
            "visits": visits,
            "revenue": visits * float(c["revenue_per_visit_usd"]),
            "completion": comp,
            "ttt_min": level(c["time_to_treatment_min"], p)
            * ttt_factor
            * (1 + E.offset(0.15, "ttt", *keys))
            * E.noise(0.08, "ttt", *keys, d),
            "csat": min(4.95, level(c["csat"], p) + E.offset(0.08, "csat", *keys)),
            "repeat": level(c["repeat_patient_rate"], p) + E.offset(0.04, "rep", *keys),
            "progress": p,
        }

    return row


def b2c(
    range_key: str = E.DEFAULT_RANGE,
    region: str | None = None,
    visit_type: str | None = None,
    payer: str | None = None,
    condition: str | None = None,
    channel: str | None = None,
) -> dict[str, Any]:
    cfg, tl, start, end = _ctx(range_key)
    c = cfg["b2c"]
    f = {
        "region": _pick(cfg["organization"]["regions"], region),
        "visit_type": _pick(c["visit_types"], visit_type),
        "payer": _pick(c["payers"], payer),
        "condition": _pick(c["conditions"], condition),
        "channel": _pick(c["channels"], channel),
    }
    row = _b2c_row(cfg, tl, f)
    tot, trend, n = E.series(start, end, row, B2C_SPEC)
    b0, b1 = E.baseline_bounds(tl)
    base, _, bn = E.series(b0, b1, row, B2C_SPEC)

    def spark(fld: str, pm: bool = False) -> list[float]:
        return [E.per_month(t[fld], t["days"]) if pm else t[fld] for t in trend]

    kpis = [
        E.kpi(
            "visits",
            "Completed visits / month",
            "count",
            E.per_month(tot["visits"], n),
            E.per_month(base["visits"], bn),
            "up",
            spark("visits", True),
        ),
        E.kpi(
            "ttt",
            "Check-in → treatment",
            "minutes",
            tot["ttt_min"],
            base["ttt_min"],
            "down",
            spark("ttt_min"),
            "median",
        ),
        E.kpi(
            "completion",
            "Check-in completion",
            "pct",
            tot["completion"],
            base["completion"],
            "up",
            spark("completion"),
            "started → Rx / care plan",
        ),
        E.kpi(
            "csat",
            "Patient satisfaction",
            "rating",
            tot["csat"],
            base["csat"],
            "up",
            spark("csat"),
            "out of 5",
        ),
        E.kpi(
            "repeat",
            "90-day repeat patients",
            "pct",
            tot["repeat"],
            base["repeat"],
            "up",
            spark("repeat"),
        ),
        E.kpi(
            "revenue",
            "Visit revenue / month",
            "usd",
            E.per_month(tot["revenue"], n),
            E.per_month(base["revenue"], bn),
            "up",
            spark("revenue", True),
        ),
    ]
    funnel = []
    for i, st in enumerate(c["funnel"]):
        off = (
            0
            if i == 0
            else E.offset(0.03, "comp", *(_id(v) for v in f.values())) * i / (len(c["funnel"]) - 1)
        )
        funnel.append(
            {
                "stage": st["stage"],
                "baseline": round(level(st, base["progress"]) + off, 4),
                "current": round(level(st, tot["progress"]) + off, 4),
            }
        )

    def mix(items: list[dict], key: str) -> list[dict]:
        out = []
        for it in items:
            sel = f[key]
            if sel and sel["id"] != it["id"]:
                continue
            g = dict(f)
            g[key] = it
            t, _, tn = E.series(
                start, end, _b2c_row(cfg, tl, g), {"visits": "sum", "ttt_min": "visits"}
            )
            out.append(
                {
                    "id": it["id"],
                    "name": it["name"],
                    "visits_per_month": round(E.per_month(t["visits"], tn)),
                    "ttt_min": round(t["ttt_min"], 1),
                }
            )
        return out

    return {
        "range": {"key": range_key, "from": start.isoformat(), "to": end.isoformat()},
        "kpis": kpis,
        "trend": [
            {
                k: t[k]
                for k in (
                    "period",
                    "label",
                    "days",
                    "visits",
                    "checkins",
                    "ttt_min",
                    "csat",
                    "revenue",
                )
            }
            for t in trend
        ],
        "funnel": funnel,
        "conditions": mix(c["conditions"], "condition"),
        "channels": mix(c["channels"], "channel"),
        "visit_types": mix(c["visit_types"], "visit_type"),
        "payers": mix(c["payers"], "payer"),
    }


# ------------------------------------------------------------------------------- Providers
PROV_SPEC = {
    "encounters": "sum",
    "physicians": "one",
    "throughput": "encounters",
    "admin_per_1k": "encounters",
    "chart_prep": "encounters",
    "soap_ready": "encounters",
    "after_hours": "encounters",
    "one": "sum",
}


def providers(range_key: str = E.DEFAULT_RANGE, region: str | None = None) -> dict[str, Any]:
    cfg, tl, start, end = _ctx(range_key)
    pv = cfg["providers"]
    reg = _pick(cfg["organization"]["regions"], region)
    rid = _id(reg)
    b2b_row = _b2b_row(cfg, tl, None, reg)
    b2c_row = _b2c_row(cfg, tl, {"region": reg})

    def row(d: date) -> E.Row:
        p = _progress(cfg, tl, d)
        return {
            "encounters": b2b_row(d)["orders"] + b2c_row(d)["visits"],
            "physicians": level(pv["active_physicians"], p) * _share(reg),
            "throughput": level(pv["encounters_per_physician_hour"], p)
            * (1 + E.offset(0.06, "tp", rid)),
            "admin_per_1k": level(pv["admin_staff_per_1k_encounters"], p)
            * (1 + E.offset(0.08, "ad", rid)),
            "chart_prep": level(pv["chart_prep_minutes"], p) * (1 + E.offset(0.1, "cp", rid)),
            "soap_ready": min(
                0.995, level(pv["soap_note_ready_rate"], p) + E.offset(0.02, "sr", rid)
            ),
            "after_hours": level(pv["after_hours_share"], p) + E.offset(0.03, "ah", rid),
            "one": 1.0,
        }

    tot, trend, n = E.series(start, end, row, PROV_SPEC)
    b0, b1 = E.baseline_bounds(tl)
    base, _, bn = E.series(b0, b1, row, PROV_SPEC)

    def spark(fld: str, pm: bool = False) -> list[float]:
        return [E.per_month(t[fld], t["days"]) if pm else t[fld] for t in trend]

    kpis = [
        E.kpi(
            "encounters",
            "Encounters / month",
            "count",
            E.per_month(tot["encounters"], n),
            E.per_month(base["encounters"], bn),
            "up",
            spark("encounters", True),
            "B2B orders + HelixVM visits",
        ),
        E.kpi(
            "throughput",
            "Encounters per physician-hour",
            "number",
            tot["throughput"],
            base["throughput"],
            "up",
            spark("throughput"),
        ),
        E.kpi(
            "chart_prep",
            "Chart prep per encounter",
            "minutes",
            tot["chart_prep"],
            base["chart_prep"],
            "down",
            spark("chart_prep"),
            "pre-drafted SOAP note",
        ),
        E.kpi(
            "admin",
            "Admin staff per 1k encounters",
            "number",
            tot["admin_per_1k"],
            base["admin_per_1k"],
            "down",
            spark("admin_per_1k"),
        ),
        E.kpi(
            "soap",
            "SOAP note ready before visit",
            "pct",
            tot["soap_ready"],
            base["soap_ready"],
            "up",
            spark("soap_ready"),
        ),
        E.kpi(
            "after_hours",
            "After-hours encounters",
            "pct",
            tot["after_hours"],
            base["after_hours"],
            "up",
            spark("after_hours"),
            "outside 8am–6pm",
        ),
    ]
    return {
        "range": {"key": range_key, "from": start.isoformat(), "to": end.isoformat()},
        "physicians": round(tot["physicians"]),
        "states_covered": cfg["organization"].get("states_covered", 50) if not reg else None,
        "kpis": kpis,
        "trend": [
            {k: t[k] for k in ("period", "label", "days", "encounters", "throughput", "chart_prep")}
            for t in trend
        ],
    }

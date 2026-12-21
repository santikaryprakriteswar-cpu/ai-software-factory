"""AI tooling strategy: the portfolio of AI engineering tools, their status, adoption and cost
by month, and what each one returned.

Claude Code is priced like the Business Value screen (active engineers x
engineering.ai_spend_per_active_engineer_month_usd) and credited with the hours its skill runs
saved, so the two screens agree. Agent spend on each provider comes from real agent and eval runs.
"""

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.insights import catalog
from app.models import AgentRun, EvalRun

PROVIDER_TOOL = {
    "anthropic": "claude-code",
    "bedrock": "bedrock",
    "openai": "codex",
    "ollama": "ollama",
}


def _curve(cfg: dict, name: str) -> list[float]:
    if name == "ai_adoption":
        return [float(x) for x in cfg["curves"]["ai_adoption"]]
    return [float(x) for x in cfg["tooling"].get(name, [])]


def build(db: Session, value: dict[str, Any], range_start: date) -> dict[str, Any]:
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    eng = cfg["engineering"]
    engineers = sum(t["engineers"] for t in eng["teams"])
    per_active = float(eng["ai_spend_per_active_engineer_month_usd"])
    vmonths = {m["month"]: m for m in value.get("months", [])}

    measured: dict[str, dict[str, float]] = defaultdict(lambda: {"runs": 0, "cost_usd": 0.0})
    for prov, cost in db.execute(select(AgentRun.provider, AgentRun.cost_usd)).all():
        t = PROVIDER_TOOL.get(prov, prov)
        measured[t]["runs"] += 1
        measured[t]["cost_usd"] += cost or 0.0
    for prov, cost in db.execute(select(EvalRun.provider, EvalRun.cost_usd)).all():
        t = PROVIDER_TOOL.get(prov, prov)
        measured[t]["runs"] += 1
        measured[t]["cost_usd"] += cost or 0.0

    months: list[dict[str, Any]] = []
    tools = cfg["tooling"]["tools"]
    for i, m in enumerate(tl.month_starts):
        if m > catalog.today():
            break
        key = f"{m.year}-{m.month:02d}"
        row: dict[str, Any] = {
            "month": key,
            "label": m.strftime("%b"),
            "in_range": m >= date(range_start.year, range_start.month, 1),
        }
        total = 0.0
        for t in tools:
            curve = _curve(cfg, t["adoption"])
            share = curve[i] if i < len(curve) else 0.0
            peak = max(curve) or 1.0
            if t["id"] == "claude-code":
                active = vmonths.get(key, {}).get("active_engineers", round(share * engineers))
                cost = active * per_active
                share = active / engineers
            else:
                seats = round(share * engineers) if t["seat_usd_month"] else 0
                api = float(t["api_usd_month"]["start"]) + (
                    float(t["api_usd_month"]["end"]) - float(t["api_usd_month"]["start"])
                ) * (share / peak)
                cost = seats * float(t["seat_usd_month"]) + api
            row[f"{t['id']}_share"] = round(share, 3)
            row[f"{t['id']}_cost"] = round(cost)
            total += cost
        row["total_cost"] = round(total)
        row["hours_saved"] = vmonths.get(key, {}).get("hours_saved")
        months.append(row)

    last = months[-1] if months else {}
    first = months[0] if months else {}
    in_range = [m for m in months if m["in_range"]]
    hours = value.get("totals", {}).get("hours_saved") or 0
    out_tools = []
    for t in tools:
        cost_range = sum(m[f"{t['id']}_cost"] for m in in_range)
        out_tools.append(
            {
                "id": t["id"],
                "name": t["name"],
                "vendor": t["vendor"],
                "category": t["category"],
                "status": t["status"],
                "why": t["why"],
                "retired": t.get("retired"),
                "share_now": last.get(f"{t['id']}_share"),
                "share_jan": first.get(f"{t['id']}_share"),
                "cost_month_now": last.get(f"{t['id']}_cost"),
                "cost_range": round(cost_range),
                "hours_saved": round(hours) if t["id"] == "claude-code" else None,
                "cost_per_hour_saved": round(cost_range / hours, 2)
                if t["id"] == "claude-code" and hours
                else None,
                "measured_runs": int(measured[t["id"]]["runs"]),
                "measured_cost_usd": round(measured[t["id"]]["cost_usd"], 4),
            }
        )
    total_range = sum(m["total_cost"] for m in in_range)
    return {
        "engineers": engineers,
        "tools": out_tools,
        "months": months,
        "principles": cfg["tooling"].get("principles", []),
        "totals": {
            "cost_month_now": last.get("total_cost"),
            "cost_month_jan": first.get("total_cost"),
            "cost_range": round(total_range),
            "cost_per_engineer_month": round((last.get("total_cost") or 0) / engineers),
            "hours_saved": round(hours),
            "value_per_dollar": round(hours * float(eng["loaded_hourly_rate_usd"]) / total_range, 1)
            if total_range
            else None,
        },
    }

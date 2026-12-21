"""Release Flow: two operating modes on one delivery platform, plus validation evidence.

  * Sustaining runs as a Kanban flow: continuous delivery behind feature flags, managed by
    throughput, cycle-time percentiles (a service level expectation) and WIP.
  * Cross-product releases ride the PI release train (12-week PIs: five two-week iterations plus
    an Innovation & Planning iteration). Teams merge to main daily; the release candidate is
    code complete at the end of the last development iteration and is released on demand as
    soon as its gates pass. Stabilisation work spilling into the IP iteration is SAFe's
    "hardening" failure pattern, measured here so it can be driven to zero.
  * One build is promoted through every stage. Each gate's result is kept, so the validation
    evidence pack (GxP / computerized system validation) assembles itself: requirement ->
    stories -> reviewed PRs -> tests -> approvals.

Production sources: Jira (stories, fix versions, PI objectives), GitHub (PRs, reviews), CI
(gate results), the e-signature system (approvals). The history loader stands in for them;
releases and evidence are derived deterministically from the stored PI objectives and work
items so the same release always shows the same evidence.
"""

import hashlib
import math
import random
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from statistics import mean
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.governance import record
from app.insights import catalog
from app.insights import engine as E
from app.insights import investment as INV
from app.insights.catalog import Timeline, curve_at, level
from app.models import Incident, PIObjective, Task
from app.ops.dora_router import _dt, _load, _team

router = APIRouter(prefix="/release", tags=["release"])

CLINICAL_TEAMS = {"doctor", "helixvm"}  # GxP impact: patient-facing clinical workflows


def _rng(*parts: object) -> random.Random:
    return random.Random(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest())


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


# ------------------------------------------------------------------ Kanban (sustaining)


def kanban(tasks: Sequence[Task], start: datetime, end: datetime, cfg: dict) -> dict:
    _, kind_to = INV._types(cfg)
    sus = [t for t in tasks if kind_to.get(t.kind) == "sustaining" and t.resolved_at]
    cycle = [(t.resolved_at - t.created_at).total_seconds() / 86400 for t in sus if t.resolved_at]
    days = max((end - start).total_seconds() / 86400, 1)
    weeks: dict[date, dict[str, int]] = {}
    w = (start - timedelta(days=start.weekday())).date()
    while w <= end.date():
        weeks[w] = {"done": 0, "arrived": 0}
        w += timedelta(days=7)

    def wk(d: datetime) -> date:
        return (d - timedelta(days=d.weekday())).date()

    for t in sus:
        if t.resolved_at and wk(t.resolved_at) in weeks:
            weeks[wk(t.resolved_at)]["done"] += 1
        if wk(t.created_at) in weeks:
            weeks[wk(t.created_at)]["arrived"] += 1
    per_day = len(sus) / days
    q = cfg["release"]["kanban_sle_percentile"] / 100
    return {
        "items": len(sus),
        "throughput_per_week": round(per_day * 7, 1),
        "cycle_p50_days": _pct(cycle, 0.5),
        "cycle_p85_days": _pct(cycle, 0.85),
        "cycle_p95_days": _pct(cycle, 0.95),
        "sle_percentile": int(q * 100),
        "sle_days": _pct(cycle, q),
        # Little's law: average WIP = throughput x average cycle time
        "wip": round(per_day * mean(cycle), 1) if cycle else None,
        "by_kind": {k: sum(1 for t in sus if t.kind == k) for k in ("bug", "upgrade", "ops")},
        "weeks": [
            {"week": k.isoformat(), "label": k.strftime("%b %d"), **v} for k, v in weeks.items()
        ],
    }


# ------------------------------------------------------------------ PI release train


def _version(pi_id: str) -> str:
    year, q = pi_id.removeprefix("PI ").split(".")
    return f"{year[2:]}.{q}.0"


def _pi_progress(cfg: dict, tl: Timeline, d: date) -> float:
    return curve_at(cfg["curves"]["engineering_impact"], tl.position(min(d, tl.end)))


def releases(db: Session, cfg: dict, tl: Timeline) -> list[dict]:
    rc = cfg["release"]
    today = catalog.today()
    objs = list(db.scalars(select(PIObjective)).all())
    out = []
    for pi in INV.pis(tl, today, cfg):
        mine = [o for o in objs if o.pi == pi["id"]]
        summary = INV.pi_summary(mine)
        # Code complete at the end of the last development iteration; the release candidate is
        # promoted through the gates and released on demand once they pass.
        cut = pi["ip_from"]
        p = _pi_progress(cfg, tl, cut)
        rng = _rng("release", pi["id"])
        first_pass = level(rc["first_pass_gates"], p)
        stabilise = max(0.0, level(rc["ip_stabilization_days"], p) * rng.uniform(0.8, 1.2))
        hours = {
            st["id"]: level(rc["stage_hours"][st["id"]], p) * rng.lognormvariate(0, 0.2)
            for st in rc["stages"]
        }
        release_day = cut + timedelta(days=math.ceil(stabilise + sum(hours.values()) / 24))
        if release_day < today:
            status = "released"
        elif cut <= today:
            status = "validating"
        else:
            status = "building"
        stages = []
        for st in rc["stages"]:
            reached = status == "released" or (status == "validating" and st["id"] != "production")
            if status == "building":
                reached = st["id"] == "build"
            gates = []
            for g in st["gates"]:
                attempts = 1 if rng.random() < first_pass else 2
                gates.append(
                    {"name": g, "status": "passed" if reached else "pending", "attempts": attempts}
                )
            stages.append(
                {
                    "id": st["id"],
                    "name": st["name"],
                    "status": "passed" if reached else "pending",
                    "hours": round(hours[st["id"]], 1) if reached else None,
                    "gates": gates,
                }
            )
        auto = level(rc["evidence_automated"], p)
        manual_h = rc["validation_doc_hours_by_hand"] * (1 - auto)
        out.append(
            {
                "version": _version(pi["id"]),
                "train": rc["train"],
                "pi": pi["id"],
                "status": status,
                "cut_date": cut.isoformat(),
                "release_date": release_day.isoformat(),
                "pi_end": pi["to"].isoformat(),
                "within_pi": release_day <= pi["to"],
                "days_cut_to_release": (release_day - cut).days,
                "ip_stabilization_days": round(stabilise, 1),
                "objectives_accepted": summary["accepted"],
                "stretch_accepted": summary["stretch_accepted"],
                "objectives_committed": summary["committed"],
                "predictability": summary["predictability"],
                "dependencies_open": summary["dependencies_late"] + summary["dependencies_missed"],
                "escaped_defects": (
                    max(0, round(level(rc["escaped_defects"], p) + rng.gauss(0, 1)))
                    if status == "released"
                    else None
                ),
                "first_pass_gate_rate": round(
                    sum(g["attempts"] == 1 for s in stages for g in s["gates"])
                    / sum(len(s["gates"]) for s in stages),
                    2,
                ),
                "lead_hours_build_to_prod": round(sum(s["hours"] or 0 for s in stages), 1),
                "evidence_automated_share": round(auto, 2),
                "validation_doc_hours": round(manual_h),
                "validation_doc_hours_manual": rc["validation_doc_hours_by_hand"],
                "stages": stages,
            }
        )
    return out


def _release(db: Session, cfg: dict, tl: Timeline, version: str) -> dict:
    rel = next((r for r in releases(db, cfg, tl) if r["version"] == version), None)
    if rel is None:
        raise HTTPException(404, f"unknown release {version}")
    return rel


# ------------------------------------------------------------------ validation evidence


def _pr_id(task_id: int) -> str:
    return f"PR-{int(hashlib.sha256(str(task_id).encode()).hexdigest(), 16) % 9000 + 1000}"


def evidence(db: Session, cfg: dict, tl: Timeline, rel: dict) -> dict:
    """Traceability matrix for one release: requirement -> stories -> PRs -> tests -> approval."""
    teams = {t["id"]: t for t in cfg["engineering"]["teams"]}
    _, kind_to = INV._types(cfg)
    pi = next(p for p in INV.pis(tl, None, cfg) if p["id"] == rel["pi"])
    objs = db.scalars(
        select(PIObjective).where(PIObjective.pi == rel["pi"], PIObjective.committed.is_(True))
    ).all()
    start, end = _dt(pi["from"]), min(_dt(pi["to"]) + timedelta(days=1), _now())
    tasks = db.scalars(
        select(Task)
        .where(Task.resolved_at.is_not(None), Task.resolved_at >= start)
        .where(Task.resolved_at < end)
        .order_by(Task.id)
    ).all()
    released = rel["status"] == "released"
    auto = rel["evidence_automated_share"]
    approve_at = datetime.combine(date.fromisoformat(rel["release_date"]), time(16)) - timedelta(
        days=1
    )
    rows = []
    deviations: list[dict] = []
    used: set[int] = set()
    for n, o in enumerate(sorted(objs, key=lambda o: (o.team, o.id)), start=1):
        t = teams.get(o.team, {"jira": o.team.upper()[:3], "engineers": 2, "name": o.team})
        rng = _rng("evidence", rel["version"], o.id)
        pool = [
            x
            for x in tasks
            if x.id not in used
            and (x.jira_key or "").startswith(f"{t['jira']}-")
            and kind_to.get(x.kind) == o.investment
        ]
        stories = pool[: rng.randint(2, 4)]
        used.update(x.id for x in stories)
        closed = o.actual_bv is not None
        n_tests = rng.randint(6, 18)
        failed_first = rng.random() > rel["first_pass_gate_rate"]
        complete = closed and (released or rng.random() < 0.9)
        req = f"REQ-{rel['version'][:4]}-{n:03d}"
        if failed_first and closed:
            deviations.append(
                {
                    "id": f"DEV-{rel['version'][:4]}-{len(deviations) + 1:02d}",
                    "requirement": req,
                    "summary": f"OQ test failed on first execution for '{o.title[:60]}'",
                    "resolution": "Defect fixed, test re-executed and passed",
                    "status": "closed" if released else "open",
                }
            )
        rows.append(
            {
                "requirement": req,
                "title": o.title,
                "team": t["name"],
                "investment": o.investment,
                "gxp_impact": "high" if o.team in CLINICAL_TEAMS else "medium",
                "stories": [x.jira_key for x in stories],
                "pull_requests": [
                    {
                        "id": _pr_id(x.id),
                        "author": f"{o.team}-eng-{(x.id % t['engineers']) + 1}",
                        "reviewer": f"{o.team}-eng-{((x.id + 1) % t['engineers']) + 1}",
                        "ai_review": bool(x.ai_assisted),
                    }
                    for x in stories
                ],
                "tests": {
                    "unit": n_tests * 3,
                    "oq": n_tests,
                    "pq": 2 if o.team in CLINICAL_TEAMS else 1,
                    "passed": closed,
                    "first_run_failures": 1 if failed_first and closed else 0,
                },
                "approval": (
                    {
                        "by": "qa-lead",
                        "meaning": "Approved: verified against requirement",
                        "at": approve_at.isoformat(timespec="minutes"),
                        "e_signature": True,
                    }
                    if complete and released
                    else None
                ),
                "trace": "complete" if complete else ("in progress" if not released else "gap"),
                "assembled_by": "manual",
            }
        )
    # The pipeline assembles the configured share of the evidence for this release.
    k = round(auto * len(rows))
    for r in _rng("assembled", rel["version"]).sample(rows, k):
        r["assembled_by"] = "pipeline"
    traced = sum(1 for r in rows if r["trace"] == "complete")
    return {
        "release": rel["version"],
        "train": rel["train"],
        "pi": rel["pi"],
        "status": rel["status"],
        "generated_at": _now().isoformat(timespec="seconds"),
        "summary": {
            "requirements": len(rows),
            "traced_complete": traced,
            "trace_coverage": round(traced / len(rows), 3) if rows else None,
            "stories": sum(len(r["stories"]) for r in rows),
            "pull_requests": sum(len(r["pull_requests"]) for r in rows),
            "reviewed_share": 1.0 if rows else None,
            "tests_executed": sum(
                r["tests"]["unit"] + r["tests"]["oq"] + r["tests"]["pq"]
                for r in rows
                if r["tests"]["passed"]
            ),
            "high_impact_requirements": sum(1 for r in rows if r["gxp_impact"] == "high"),
            "approvals_signed": sum(1 for r in rows if r["approval"]),
            "deviations": len(deviations),
            "deviations_open": sum(1 for d in deviations if d["status"] == "open"),
            "assembled_by_pipeline": round(
                sum(1 for r in rows if r["assembled_by"] == "pipeline") / len(rows), 2
            )
            if rows
            else None,
            "doc_hours": rel["validation_doc_hours"],
            "doc_hours_manual": rel["validation_doc_hours_manual"],
        },
        "matrix": rows,
        "deviations": deviations,
    }


def evidence_markdown(ev: dict) -> str:
    s = ev["summary"]
    lines = [
        f"# Validation Summary Report: {ev['train']} {ev['release']}",
        "",
        f"Program Increment: {ev['pi']} · Release status: {ev['status']} · "
        f"Generated {ev['generated_at']} UTC by EngineeringPulse from Jira, GitHub, CI and "
        "e-signature records.",
        "",
        "## 1. Scope",
        "Committed PI objectives in this release, the user stories that implement them, the "
        "reviewed pull requests, the automated tests (unit, OQ, PQ) and the QA approvals.",
        "",
        "## 2. Summary",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Requirements (committed PI objectives) | {s['requirements']} |",
        f"| Fully traced (story, PR, review, tests, approval) | {s['traced_complete']} "
        f"({(s['trace_coverage'] or 0):.0%}) |",
        f"| High GxP-impact requirements | {s['high_impact_requirements']} |",
        f"| User stories / pull requests | {s['stories']} / {s['pull_requests']} |",
        f"| Pull requests with independent review | {(s['reviewed_share'] or 0):.0%} |",
        f"| Tests executed and passed | {s['tests_executed']} |",
        f"| QA approvals (Part 11 e-signature) | {s['approvals_signed']} |",
        f"| Deviations (open) | {s['deviations']} ({s['deviations_open']}) |",
        f"| Evidence assembled by the pipeline | {(s['assembled_by_pipeline'] or 0):.0%} |",
        f"| Hands-on hours to assemble this pack | {s['doc_hours']} "
        f"(by hand: {s['doc_hours_manual']}) |",
        "",
        "## 3. Traceability matrix",
        "",
        "| Requirement | Title | GxP impact | Stories | Pull requests (author → reviewer) "
        "| Tests (unit/OQ/PQ) | Approval | Trace |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in ev["matrix"]:
        prs = ", ".join(f"{p['id']} ({p['author']} → {p['reviewer']})" for p in r["pull_requests"])
        t = r["tests"]
        appr = f"{r['approval']['by']} {r['approval']['at']}" if r["approval"] else "pending"
        lines.append(
            f"| {r['requirement']} | {r['title']} | {r['gxp_impact']} | "
            f"{', '.join(r['stories']) or '–'} | {prs or '–'} | {t['unit']}/{t['oq']}/{t['pq']} "
            f"{'passed' if t['passed'] else 'not run'} | {appr} | {r['trace']} |"
        )
    lines += ["", "## 4. Deviations", ""]
    if ev["deviations"]:
        lines += ["| ID | Requirement | Summary | Resolution | Status |", "|---|---|---|---|---|"]
        lines += [
            f"| {d['id']} | {d['requirement']} | {d['summary']} | {d['resolution']} "
            f"| {d['status']} |"
            for d in ev["deviations"]
        ]
    else:
        lines.append("None.")
    lines += [
        "",
        "## 5. Conclusion",
        (
            "All requirements are traced to reviewed code, passing tests and a signed approval; "
            "the release is fit for its intended use."
            if s["trace_coverage"] == 1 and not s["deviations_open"]
            else "Open items above must be closed and approved before release."
        ),
        "",
    ]
    return "\n".join(lines)


# ------------------------------------------------------------------ readiness (current PI)


def readiness(db: Session, rel: dict, ev: dict, cfg: dict, tl: Timeline) -> dict:
    pi = next(p for p in INV.pis(tl, None, cfg) if p["id"] == rel["pi"])
    open_incidents = db.scalars(
        select(Incident).where(
            Incident.resolved_at.is_(None),
            Incident.severity.in_(["sev1", "sev2"]),
            Incident.opened_at >= _dt(pi["from"]),
        )
    ).all()
    s = ev["summary"]
    passed_stages = sum(st["status"] == "passed" for st in rel["stages"])
    items = [
        {
            "check": "Committed PI objectives accepted",
            "value": f"{rel['objectives_accepted']}/{rel['objectives_committed']}",
            "status": "ok" if rel["objectives_accepted"] >= rel["objectives_committed"] else "warn",
        },
        {
            "check": "Cross-team dependencies late or missed",
            "value": str(rel["dependencies_open"]),
            "status": "ok" if rel["dependencies_open"] == 0 else "warn",
        },
        {
            "check": "Requirements fully traced",
            "value": f"{(s['trace_coverage'] or 0):.0%}",
            "status": "ok" if (s["trace_coverage"] or 0) >= 1 else "warn",
        },
        {
            "check": "Open deviations",
            "value": str(s["deviations_open"]),
            "status": "ok" if s["deviations_open"] == 0 else "blocked",
        },
        {
            "check": "Open Sev1/Sev2 incidents",
            "value": str(len(open_incidents)),
            "status": "ok" if not open_incidents else "blocked",
        },
        {
            "check": "Pipeline gates passed",
            "value": f"{passed_stages}/{len(rel['stages'])} stages",
            "status": "ok" if all(st["status"] == "passed" for st in rel["stages"]) else "warn",
        },
        {
            "check": "QA approval (Part 11 e-signature)",
            "value": f"{s['approvals_signed']}/{s['requirements']}",
            "status": "ok" if s["approvals_signed"] == s["requirements"] else "warn",
        },
    ]
    ok = sum(i["status"] == "ok" for i in items)
    blocked = any(i["status"] == "blocked" for i in items)
    return {
        "release": rel["version"],
        "release_date": rel["release_date"],
        "score": round(ok / len(items), 2),
        "decision": "blocked" if blocked else ("ready" if ok == len(items) else "on track"),
        "items": items,
    }


# ------------------------------------------------------------------ API


@router.get("/flow")
def flow(
    range: str = Query(default=E.DEFAULT_RANGE),  # noqa: A002
    team: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Kanban flow for sustaining, the PI release train, and readiness of the next release."""
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    t = _team(team)
    start, end = E.range_bounds(range, tl)
    s_dt, e_dt = _dt(start), min(_dt(end) + timedelta(days=1), _now())
    _, _, tasks = _load(db, s_dt, e_dt, t)
    b0, b1 = E.baseline_bounds(tl)
    _, _, base_tasks = _load(db, _dt(b0), _dt(b1) + timedelta(days=1), t)
    rels = releases(db, cfg, tl)
    upcoming = next((r for r in rels if r["status"] != "released"), None)
    ready = None
    if upcoming:
        ready = readiness(db, upcoming, evidence(db, cfg, tl, upcoming), cfg, tl)
    return {
        "range": {"key": range, "from": start.isoformat(), "to": end.isoformat()},
        "team": t["name"] if t else None,
        "kanban": kanban(tasks, s_dt, e_dt, cfg),
        "kanban_baseline": kanban(base_tasks, _dt(b0), _dt(b1) + timedelta(days=1), cfg),
        "train": cfg["release"]["train"],
        "stages": [{"id": s["id"], "name": s["name"]} for s in cfg["release"]["stages"]],
        "releases": rels,
        "readiness": ready,
    }


@router.get("/{version}/evidence")
def release_evidence(version: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    return evidence(db, cfg, tl, _release(db, cfg, tl, version))


@router.get("/{version}/evidence.md", response_class=PlainTextResponse)
def release_evidence_md(version: str, db: Session = Depends(get_db)) -> PlainTextResponse:
    cfg = catalog.load()
    tl = catalog.timeline(cfg)
    ev = evidence(db, cfg, tl, _release(db, cfg, tl, version))
    name = f"validation-summary-{ev['train'].lower().replace(' ', '-')}-{version}.md"
    record(db, "validation report downloaded", f"release {version}", name, actor="release flow")
    return PlainTextResponse(
        evidence_markdown(ev),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )

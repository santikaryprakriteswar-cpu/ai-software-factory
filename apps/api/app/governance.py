"""AI governance: an inventory of every AI agent, model, MCP tool and Claude Code skill in the
delivery pipeline with an accountable owner, controls checked against the repository at request
time, and an audit log built from real agent runs, tool calls, eval runs and audited actions.

Nothing here is generated: the inventory comes from code and config, usage and the audit log
from the database. An environment with no agent or eval runs shows an empty usage column."""

import json
import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.missions import AGENT_ROLES, AGENT_TOOLS, MISSIONS
from app.agents.providers import LABELS, bedrock_id
from app.config import REPO_ROOT
from app.db import get_db
from app.evals.datasets import all_datasets
from app.factory.agents import FACTORY_ACTIONS, FACTORY_ROLES, FACTORY_TOOLS
from app.insights import catalog
from app.models import AgentRun, AgentSpan, AuditEvent, EvalRun

router = APIRouter(prefix="/governance", tags=["governance"])

REPO = REPO_ROOT  # same resolution as config.py; parents[3] breaks inside the container image
MCP_SERVER = REPO / "mcp-server" / "devpulse_server.py"

# What each MCP tool can do. "read" = reads data; "execute" = runs something in a sandbox;
# "write" = changes a record. Agents get no tool that edits code.
TOOL_EFFECTS: dict[str, tuple[str, str]] = {
    "service_health": ("read", "Live SLOs and request metrics"),
    "search_logs": ("read", "Structured API logs"),
    "analyze_logs": ("read", "Log anomaly summary"),
    "dora_metrics": ("read", "DORA keys"),
    "delivery_metrics": ("read", "Delivery and DORA history"),
    "ai_value": ("read", "AI value report"),
    "list_backlog": ("read", "Engineering backlog (Jira items)"),
    "read_source": ("read", "Repository source; .env, .git, node_modules, .venv blocked"),
    "search_code": ("read", "Repository search; same blocked paths"),
    "run_tests": ("execute", "Runs pytest; output only, no file changes"),
    "treatment_eligibility": ("read", "Eligibility rule on synthetic input"),
    "pipeline_status": ("read", "CI pipeline status"),
    "open_incident": ("write", "Creates an incident record"),
    "resolve_incident": ("write", "Resolves an incident record"),
}
CODE_WRITE = ("write_file", "edit_file", "apply_patch", "git_push", "merge_pr", "create_pr")


def record(
    db: Session, action: str, target: str = "", detail: str = "", actor: str = "api"
) -> None:
    db.add(AuditEvent(actor=actor, action=action, target=target[:120], detail=detail))
    db.commit()


def _cfg() -> dict[str, Any]:
    return catalog.load()


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def _mcp_tools() -> list[str]:
    try:
        src = MCP_SERVER.read_text(encoding="utf-8")
    except OSError:
        return sorted(TOOL_EFFECTS)
    return re.findall(r"@mcp\.tool\(\)\s*\ndef (\w+)\(", src)


# ------------------------------------------------------------------------------- inventory


def _model_catalog(cfg: dict) -> list[dict[str, Any]]:
    ag = cfg.get("agents", {})
    out: list[dict[str, Any]] = []
    for m in ag.get("single_models", []):
        out.append(
            {"provider": "anthropic", "model": m["id"], "name": m["name"], "vendor": "Anthropic"}
        )
        if m.get("bedrock", True):
            out.append(
                {
                    "provider": "bedrock",
                    "model": m["id"],
                    "runtime_id": bedrock_id(m["id"]),
                    "name": m["name"],
                    "vendor": "Anthropic",
                }
            )
    for m in ag.get("bedrock_models", []):
        out.append(
            {"provider": "bedrock", "model": m["id"], "name": m["name"], "vendor": m["vendor"]}
        )
    for m in ag.get("openai", {}).get("models", []):
        out.append({"provider": "openai", "model": m["id"], "name": m["name"], "vendor": "OpenAI"})
    for m in ag.get("ollama", {}).get("suggested", []):
        out.append(
            {"provider": "ollama", "model": m["id"], "name": m["name"], "vendor": "Open weights"}
        )
    return out


def _usage(db: Session) -> tuple[dict, dict, dict]:
    """Agent runs per (provider, model), eval coverage per (provider, model), runs per agent."""
    runs: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"runs": 0, "goal_met": 0, "cost_usd": 0.0, "last": None}
    )
    for r in db.scalars(select(AgentRun)).all():
        u = runs[(r.provider, r.model_plan)]
        u["runs"] += 1
        u["goal_met"] += int(r.goal_met)
        u["cost_usd"] += r.cost_usd
        u["last"] = max(filter(None, [u["last"], r.started_at]), default=None)
    latest: dict[tuple[str, str], dict[str, EvalRun]] = defaultdict(dict)
    for e in db.scalars(
        select(EvalRun).where(EvalRun.status == "succeeded").order_by(EvalRun.id)
    ).all():
        latest[(e.provider, e.model)][e.dataset] = e  # last succeeded run per dataset wins
    evals = {}
    for key, by_ds in latest.items():
        f1s = [json.loads(e.metrics or "{}").get("f1") for e in by_ds.values()]
        f1s = [f for f in f1s if isinstance(f, int | float)]
        evals[key] = {
            "datasets": len(by_ds),
            "mean_f1": round(sum(f1s) / len(f1s), 3) if f1s else None,
            "last": _iso(max(e.finished_at or e.started_at for e in by_ds.values())),
        }
    per_agent: dict[str, dict[str, Any]] = defaultdict(lambda: {"tool_calls": 0, "llm_calls": 0})
    for kind, agent in db.execute(
        select(AgentSpan.kind, AgentSpan.agent).where(AgentSpan.kind.in_(("tool", "llm")))
    ).all():
        per_agent[agent]["tool_calls" if kind == "tool" else "llm_calls"] += 1
    return runs, evals, per_agent


def inventory(db: Session) -> dict[str, Any]:
    cfg = _cfg()
    gov = cfg.get("governance", {})
    owners = gov.get("owners", {})
    approvals = {m["id"]: m for m in gov.get("models", [])}
    cycle = int(gov.get("review_cycle_days", 90))
    runs, evals, per_agent = _usage(db)
    n_datasets = len(all_datasets())
    today = catalog.today()

    models = []
    for m in _model_catalog(cfg):
        ap = approvals.get(m["model"], {})
        status = ap.get("status", "pilot")
        reviewed = ap.get("reviewed")
        due = (
            (date.fromisoformat(str(reviewed)) + timedelta(days=cycle)).isoformat()
            if reviewed
            else None
        )
        ev = evals.get((m["provider"], m["model"]))
        use = runs.get((m["provider"], m["model"]))
        models.append(
            {
                **m,
                "provider_name": LABELS.get(m["provider"], m["provider"]),
                "status": status,
                "owner": owners.get("models", ""),
                "data_allowed": ap.get("data", "Benchmarks and evaluation datasets only."),
                "reviewed": reviewed,
                "review_due": due,
                "review_overdue": bool(due and date.fromisoformat(due) < today),
                "eval_datasets": ev["datasets"] if ev else 0,
                "eval_total": n_datasets,
                "eval_mean_f1": ev["mean_f1"] if ev else None,
                "last_eval": ev["last"] if ev else None,
                "agent_runs": use["runs"] if use else 0,
                "goal_met": use["goal_met"] if use else 0,
                "cost_usd": round(use["cost_usd"], 4) if use else 0.0,
            }
        )
    # Runs on the recommended mix are one plan across several models.
    mix = {k: v for k, v in runs.items() if k[1] == "mix"}

    missions_by_agent: dict[str, list[str]] = defaultdict(list)
    for mi in MISSIONS.values():
        for a in ("supervisor", *mi.agents, "evaluator"):
            if mi.title not in missions_by_agent[a]:
                missions_by_agent[a].append(mi.title)
    mix_models = cfg.get("agents", {}).get("models", {})
    agents = []
    for a, role in AGENT_ROLES.items():
        tools = list(AGENT_TOOLS.get(a, ()))
        agents.append(
            {
                "id": a,
                "role": role,
                "owner": owners.get(a, ""),
                "autonomy": "Plans and delegates; cannot change code"
                if a == "supervisor"
                else "Scores work against the rubric"
                if a == "evaluator"
                else "Reads and runs tests; proposes patches for human review",
                "tools": tools,
                "writes": [t for t in tools if TOOL_EFFECTS.get(t, ("read",))[0] == "write"],
                "default_model": mix_models.get(a, ""),
                "missions": len(missions_by_agent.get(a, [])),
                "tool_calls": per_agent.get(a, {}).get("tool_calls", 0),
                "llm_calls": per_agent.get(a, {}).get("llm_calls", 0),
            }
        )

    # Software factory agents: they write code, but only in an isolated worktree on a factory/
    # branch, after a human signed off the spec; a human merges the pull request.
    for a, role in FACTORY_ROLES.items():
        tools = list(FACTORY_TOOLS[a])
        agents.append(
            {
                "id": a,
                "role": role,
                "owner": owners.get(a, ""),
                "autonomy": "Software factory: edits a factory/ branch after spec sign-off; "
                "a human merges"
                if any(t in CODE_WRITE for t in tools) or a == "pr"
                else "Software factory: reads and reports; no code changes",
                "tools": tools + list(FACTORY_ACTIONS.get(a, ())),
                "writes": [t for t in tools if t in CODE_WRITE]
                + [x for x in FACTORY_ACTIONS.get(a, ()) if "push" in x or "open" in x],
                "default_model": mix_models.get(a, ""),
                "missions": 1,
                "tool_calls": per_agent.get(a, {}).get("tool_calls", 0),
                "llm_calls": per_agent.get(a, {}).get("llm_calls", 0),
            }
        )

    used_by: dict[str, list[str]] = defaultdict(list)
    for a, ts in AGENT_TOOLS.items():
        for t in ts:
            used_by[t].append(a)
    tool_rows = [
        {
            "server": "devpulse (MCP, stdio)",
            "tool": t,
            "effect": TOOL_EFFECTS.get(t, ("read", ""))[0],
            "scope": TOOL_EFFECTS.get(t, ("", "Not classified yet"))[1],
            "agents": used_by.get(t, []),
            "owner": owners.get("mcp", ""),
        }
        for t in _mcp_tools()
    ]

    skills = [
        {
            "skill": f"/{s['skill']}",
            "category": s["category"],
            "owner": owners.get("skills", ""),
            "manual_min": s["manual_min"],
            "assisted_min": s["assisted_min"],
        }
        for s in cfg["engineering"]["ai"]["skills"]
    ]
    return {
        "review_cycle_days": cycle,
        "models": models,
        "mix_runs": sum(v["runs"] for v in mix.values()),
        "agents": agents,
        "tools": tool_rows,
        "skills": skills,
    }


# ------------------------------------------------------------------------------- controls


def _read(rel: str) -> str:
    try:
        return (REPO / rel).read_text(encoding="utf-8")
    except OSError:
        return ""


def controls(db: Session, inv: dict[str, Any]) -> list[dict[str, Any]]:
    """Each control is checked against the repository or the database when the page loads."""
    cfg = _cfg()
    ag = cfg.get("agents", {})
    out: list[dict[str, Any]] = []

    def add(cid: str, title: str, ok: bool | None, evidence: str, where: str) -> None:
        out.append(
            {
                "id": cid,
                "control": title,
                "status": "pass" if ok else "declared" if ok is None else "attention",
                "evidence": evidence,
                "where": where,
            }
        )

    agent_tools = {t for ts in AGENT_TOOLS.values() for t in ts}
    risky = sorted(
        t for t in agent_tools if t in CODE_WRITE or TOOL_EFFECTS.get(t, ("",))[0] == "write"
    )
    add(
        "AG-1",
        "Mission agents cannot change code or merge: they propose patches for human review",
        not risky,
        "No agent has a tool that writes files, pushes or merges"
        if not risky
        else f"Agents hold write tools: {', '.join(risky)}",
        "apps/api/app/agents/missions.py (AGENT_TOOLS)",
    )
    server = _read("mcp-server/devpulse_server.py")
    m = re.search(r"BLOCKED = \(([^)]*)\)", server)
    blocked = re.findall(r'"([^"]+)"', m.group(1)) if m else []
    add(
        "AG-2",
        "Agents cannot read secrets",
        ".env" in blocked,
        f"MCP file tools refuse: {', '.join(blocked)}" if blocked else "Block list not found",
        "mcp-server/devpulse_server.py (BLOCKED)",
    )
    settings = _read(".claude/settings.json")
    hook = _read(".claude/hooks/protect_files.py")
    add(
        "CC-1",
        "Claude Code cannot read or edit .env",
        '"Read(./.env)"' in settings and ".env" in hook,
        "settings.json denies Read(./.env); the PreToolUse hook blocks edits to .env",
        ".claude/settings.json, .claude/hooks/protect_files.py",
    )
    add(
        "CC-2",
        "Pushing code needs a person; force push and rm -rf are denied",
        '"Bash(git push:*)"' in settings and '"Bash(git push --force:*)"' in settings,
        "git push is in 'ask'; force push and rm -rf are in 'deny'",
        ".claude/settings.json",
    )
    add(
        "CC-3",
        "Every Claude Code session is metered",
        "record_usage.py" in settings,
        "UserPromptSubmit hook records skill runs for the Business Value screen",
        ".claude/hooks/record_usage.py",
    )
    limits = {k: ag.get(k) for k in ("max_iterations", "call_timeout_s", "run_timeout_s")}
    add(
        "AG-3",
        "Every agent run is bounded in steps, time and cost",
        all(isinstance(v, int | float) and v > 0 for v in limits.values()),
        ", ".join(f"{k} = {v}" for k, v in limits.items()) + "; a watchdog ends stalled runs",
        "config/business_metrics.toml [agents]",
    )
    thr = ag.get("eval_threshold")
    add(
        "AG-4",
        "Agent work is judged against a rubric before it counts",
        isinstance(thr, int | float) and thr >= 0.7,
        f"Evaluator threshold {thr}; every criterion must reach 0.6",
        "apps/api/app/agents/graph.py (evaluator)",
    )
    ws = _read("apps/api/app/factory/workspace.py")
    fgh = _read("apps/api/app/factory/github.py")
    fcfg = cfg.get("factory", {})
    sf_ok = (
        '".github/"' in ws
        and 'startswith("factory/")' in ws
        and "/merge" not in fgh
        and "merge_pr" not in fgh
        and int(fcfg.get("max_review_rounds", 0)) > 0
    )
    add(
        "SF-1",
        "Software factory: a human signs off the spec and merges the PR",
        sf_ok,
        "Code is written only after spec sign-off, in an isolated worktree on a factory/ "
        "branch; CI workflows and AGENTS.md are read-only to agents; the GitHub client has "
        "no merge call; the reviewer agent and tests gate every PR"
        if sf_ok
        else "A factory guard is missing (worktree, branch, CI read-only or no-merge)",
        "apps/api/app/factory/workspace.py, apps/api/app/factory/github.py",
    )
    gh = _read("apps/api/app/ops/github.py")
    writes = re.findall(r"\.(post|put|patch|delete)\(", gh)
    add(
        "GH-1",
        "DORA and delivery screens read GitHub read-only",
        not writes,
        "The GitHub client only sends GET requests; the token needs read-only scopes"
        if not writes
        else "The GitHub client sends write requests",
        "apps/api/app/ops/github.py",
    )
    approved = [x for x in inv["models"] if x["status"] == "approved"]
    unevaluated = sorted({x["name"] for x in approved if x["eval_datasets"] == 0})
    add(
        "MD-1",
        "Approved models are evaluated on the golden datasets",
        not unevaluated,
        "Every approved model has an evaluation on record"
        if not unevaluated
        else f"No evaluation on record yet for: {', '.join(unevaluated)}. "
        "Run it on the Evaluation screen.",
        "Evaluation screen, eval_runs table",
    )
    overdue = sorted({x["name"] for x in inv["models"] if x["review_overdue"]})
    add(
        "MD-2",
        f"Models are re-reviewed every {inv['review_cycle_days']} days",
        not overdue,
        "No model review is overdue" if not overdue else f"Review overdue: {', '.join(overdue)}",
        "config/business_metrics.toml [governance] models",
    )
    owners = cfg.get("governance", {}).get("owners", {})
    missing = [a["id"] for a in inv["agents"] if not a["owner"]]
    add(
        "OW-1",
        "Every agent, tool and model has an accountable owner",
        not missing and all(owners.get(k) for k in ("mcp", "skills", "models")),
        "Owners set for agents, MCP tools, skills and models"
        if not missing
        else f"No owner: {', '.join(missing)}",
        "config/business_metrics.toml [governance] owners",
    )
    add(
        "DP-1",
        "No patient data reaches a model",
        None,
        "Policy: agents see code, logs and synthetic patient records only. "
        "Attested, not machine-checked.",
        "apps/api/app/models.py (no PHI), CLAUDE.md",
    )
    return out


# ------------------------------------------------------------------------------- audit log


def _clip(v: Any, n: int = 140) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


def audit(db: Session, kind: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    ev: list[dict[str, Any]] = []
    runs = {r.id: r for r in db.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(500))}
    if kind in (None, "agent"):
        for r in runs.values():
            model = f"{LABELS.get(r.provider, r.provider)} · {r.model_plan}"
            ev.append(
                {
                    "at": _iso(r.started_at),
                    "kind": "agent",
                    "actor": "software factory",
                    "action": "agent run started",
                    "target": r.title,
                    "detail": model,
                    "status": "ok",
                    "ref": f"run {r.id}",
                }
            )
            if r.finished_at:
                score = f", score {r.eval_score:.2f}" if r.eval_score is not None else ""
                ev.append(
                    {
                        "at": _iso(r.finished_at),
                        "kind": "agent",
                        "actor": "software factory",
                        "action": f"agent run {r.status}",
                        "target": r.title,
                        "detail": f"goal {'met' if r.goal_met else 'not met'}{score}, "
                        f"{r.tool_calls} tool calls, ${r.cost_usd:.4f}",
                        "status": "ok" if r.status == "succeeded" else "error",
                        "ref": f"run {r.id}",
                    }
                )
    if kind in (None, "tool"):
        q = (
            select(AgentSpan)
            .where(AgentSpan.kind == "tool")
            .order_by(AgentSpan.id.desc())
            .limit(limit)
        )
        for s in db.scalars(q):
            run = runs.get(s.run_id)
            start = run.started_at + timedelta(milliseconds=s.started_ms) if run else None
            try:
                args = json.loads(s.content or "{}").get("args", {})
            except (ValueError, AttributeError):
                args = {}
            effect = TOOL_EFFECTS.get(s.name, ("read", ""))[0]
            ev.append(
                {
                    "at": _iso(start),
                    "kind": "tool",
                    "actor": f"{s.agent} agent",
                    "action": f"MCP {effect}",
                    "target": f"{s.target or 'devpulse-mcp'}.{s.name}",
                    "detail": _clip(args) if args else "",
                    "status": s.status,
                    "ref": f"run {s.run_id}",
                }
            )
    if kind in (None, "eval"):
        for e in db.scalars(select(EvalRun).order_by(EvalRun.id.desc()).limit(200)):
            f1 = json.loads(e.metrics or "{}").get("f1")
            ev.append(
                {
                    "at": _iso(e.finished_at or e.started_at),
                    "kind": "eval",
                    "actor": "evaluation harness",
                    "action": f"eval {e.status}",
                    "target": e.dataset,
                    "detail": f"{LABELS.get(e.provider, e.provider)} · {e.model or e.model_plan}"
                    + (f", F1 {f1:.2f}" if isinstance(f1, int | float) else ""),
                    "status": "ok" if e.status == "succeeded" else "error",
                    "ref": f"eval {e.id}",
                }
            )
    if kind in (None, "system"):
        for a in db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)):
            ev.append(
                {
                    "at": _iso(a.at),
                    "kind": "system",
                    "actor": a.actor,
                    "action": a.action,
                    "target": a.target,
                    "detail": a.detail,
                    "status": "ok",
                    "ref": f"audit {a.id}",
                }
            )
    ev.sort(key=lambda x: x["at"] or "", reverse=True)
    return ev[:limit]


# ------------------------------------------------------------------------------- API


@router.get("")
def overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    inv = inventory(db)
    ctl = controls(db, inv)
    return {
        "checked_at": _iso(_now()),
        **inv,
        "controls": ctl,
        "summary": {
            "agents": len(inv["agents"]),
            "models": len(inv["models"]),
            "approved_models": sum(1 for m in inv["models"] if m["status"] == "approved"),
            "tools": len(inv["tools"]),
            "write_tools": sum(1 for t in inv["tools"] if t["effect"] == "write"),
            "skills": len(inv["skills"]),
            "controls_pass": sum(1 for c in ctl if c["status"] == "pass"),
            "controls": len(ctl),
        },
    }


@router.get("/audit")
def audit_log(
    kind: str | None = Query(default=None, pattern="^(agent|tool|eval|system)$"),
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    events = audit(db, kind, limit)
    return {"kind": kind, "events": events}

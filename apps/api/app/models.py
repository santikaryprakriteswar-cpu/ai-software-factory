"""ORM models. Never store real PHI in this repository's databases or fixtures."""

from datetime import UTC, date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# ---------- Telehealth ----------
class Provider(Base):
    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    specialty: Mapped[str] = mapped_column(String(80))
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="provider")


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    date_of_birth: Mapped[date] = mapped_column(Date)


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("providers.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    start_time: Mapped[datetime] = mapped_column(DateTime)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    provider: Mapped[Provider] = relationship(back_populates="appointments")


# ---------- Task tracker ----------
class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="todo")
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    assignee: Mapped[str | None] = mapped_column(String(120), nullable=True)
    jira_key: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    # feature | onboarding (new products & features) | bug | upgrade | ops (sustaining)
    kind: Mapped[str] = mapped_column(String(20), default="feature")
    # Hands-on engineering hours (Jira time tracking). None = use the per-kind default in config.
    effort_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_assisted: Mapped[bool] = mapped_column(Boolean, default=False)
    # Rows loaded from history (seed script). Column keeps its original name for old databases.
    is_backfill: Mapped[bool] = mapped_column("is_sample", Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


# ---------- Delivery (DORA) ----------
class Deployment(Base):
    __tablename__ = "deployments"

    id: Mapped[int] = mapped_column(primary_key=True)
    service: Mapped[str] = mapped_column(String(60), default="devpulse")
    environment: Mapped[str] = mapped_column(String(20), default="production")
    version: Mapped[str] = mapped_column(String(60))
    commit_sha: Mapped[str] = mapped_column(String(64), default="")
    first_commit_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deployed_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    caused_failure: Mapped[bool] = mapped_column(Boolean, default=False)
    unplanned: Mapped[bool] = mapped_column(Boolean, default=False)  # hotfix/rollback = rework
    # "new" (new products & features) | "sustaining" | "" (unknown) - investment mix screen
    change_type: Mapped[str] = mapped_column(String(20), default="")
    # Rows loaded from history (seed script). Column keeps its original name for old databases.
    is_backfill: Mapped[bool] = mapped_column("is_sample", Boolean, default=False)


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(10), default="sev3")
    deployment_id: Mapped[int | None] = mapped_column(ForeignKey("deployments.id"), nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Rows loaded from history (seed script). Column keeps its original name for old databases.
    is_backfill: Mapped[bool] = mapped_column("is_sample", Boolean, default=False)


class PIObjective(Base):
    """A SAFe PI objective for one team (Jira Align / Jira Plans in production)."""

    __tablename__ = "pi_objectives"

    id: Mapped[int] = mapped_column(primary_key=True)
    pi: Mapped[str] = mapped_column(String(20), index=True)  # "PI 2026.1"
    team: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    investment: Mapped[str] = mapped_column(String(20), default="new")  # new | sustaining
    committed: Mapped[bool] = mapped_column(Boolean, default=True)  # False = stretch
    planned_bv: Mapped[int] = mapped_column(Integer, default=5)  # business value 1-10
    actual_bv: Mapped[int | None] = mapped_column(Integer, nullable=True)  # set at PI end
    depends_on: Mapped[str] = mapped_column(String(40), default="")  # team id, "" = none
    dependency_status: Mapped[str] = mapped_column(String(20), default="")  # on_time|late|missed
    is_backfill: Mapped[bool] = mapped_column(Boolean, default=False)


class PullRequest(Base):
    """A merged pull request and its flow timestamps (GitHub pull request + review events in
    production). One production deploy ships one or more PRs."""

    __tablename__ = "pull_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer)
    team: Mapped[str] = mapped_column(String(40), index=True)
    author: Mapped[str] = mapped_column(String(60), default="")
    jira_key: Mapped[str] = mapped_column(String(40), default="")
    ai_assisted: Mapped[bool] = mapped_column(Boolean, default=False)
    change_type: Mapped[str] = mapped_column(String(20), default="")  # new | sustaining
    lines_changed: Mapped[int] = mapped_column(Integer, default=0)  # additions + deletions
    files_changed: Mapped[int] = mapped_column(Integer, default=0)
    first_commit_at: Mapped[datetime] = mapped_column(DateTime)
    opened_at: Mapped[datetime] = mapped_column(DateTime)
    first_review_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    merged_at: Mapped[datetime] = mapped_column(DateTime)
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    deployment_id: Mapped[int | None] = mapped_column(ForeignKey("deployments.id"), nullable=True)
    caused_failure: Mapped[bool] = mapped_column(Boolean, default=False)
    reworked: Mapped[bool] = mapped_column(Boolean, default=False)  # fixed again within N days
    is_backfill: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditEvent(Base):
    """Governance audit trail for actions that are not agent or eval runs (those have their own
    tables and are merged into the audit log when it is read)."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    actor: Mapped[str] = mapped_column(String(60), default="api")
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120), default="")
    detail: Mapped[str] = mapped_column(Text, default="")


class SkillRun(Base):
    """One Claude Code skill run (posted by the usage hook, or loaded with the history).
    Kept in the database so Business Value survives API restarts."""

    __tablename__ = "skill_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    skill: Mapped[str] = mapped_column(String(60))
    engineer: Mapped[str] = mapped_column(String(120))
    jira_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="completed")
    team: Mapped[str | None] = mapped_column(String(40), nullable=True)
    minutes_saved: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_backfill: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


# ---------- Software factory (LangGraph agents) ----------
class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    mission: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    goal: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(20), default="queued"
    )  # queued|running|succeeded|failed|timed_out|cancelled
    provider: Mapped[str] = mapped_column(String(20), default="anthropic")
    model_plan: Mapped[str] = mapped_column(String(60), default="mix")
    iterations: Mapped[int] = mapped_column(Integer, default=0)
    eval_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    goal_met: Mapped[bool] = mapped_column(Boolean, default=False)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    current_step: Mapped[str] = mapped_column(String(200), default="")  # live "now: ..." line
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AgentSpan(Base):
    __tablename__ = "agent_spans"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    iteration: Mapped[int] = mapped_column(Integer, default=0)
    # node | llm | tool | message | eval
    kind: Mapped[str] = mapped_column(String(12))
    agent: Mapped[str] = mapped_column(String(30))
    target: Mapped[str] = mapped_column(String(60), default="")  # receiving agent / MCP server
    name: Mapped[str] = mapped_column(String(120), default="")  # model id or tool name
    status: Mapped[str] = mapped_column(String(12), default="ok")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    started_ms: Mapped[int] = mapped_column(Integer, default=0)  # offset from run start
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[str] = mapped_column(Text, default="")  # JSON payload


# ---------- Software factory: Jira story -> pull request ----------
class FactoryRun(Base):
    """One Jira story taken through the factory stages. The agent spans of the run live in
    agent_runs / agent_spans (agent_run_id), so Agent Trace and the audit log show them too."""

    __tablename__ = "factory_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_run_id: Mapped[int] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    issue_key: Mapped[str] = mapped_column(String(40))
    issue_summary: Mapped[str] = mapped_column(String(300), default="")
    issue_url: Mapped[str] = mapped_column(String(300), default="")
    # intake | requirements | approval | architecture | development | testing | review | pr | ci
    # | jira | done
    stage: Mapped[str] = mapped_column(String(20), default="intake")
    # queued | running | awaiting_approval | succeeded | failed | cancelled | rejected
    status: Mapped[str] = mapped_column(String(20), default="queued")
    push: Mapped[bool] = mapped_column(Boolean, default=True)  # False = local rehearsal
    provider: Mapped[str] = mapped_column(String(20), default="anthropic")
    model_plan: Mapped[str] = mapped_column(String(60), default="mix")
    branch: Mapped[str] = mapped_column(String(120), default="")
    worktree: Mapped[str] = mapped_column(String(400), default="")
    head_sha: Mapped[str] = mapped_column(String(64), default="")
    pr_url: Mapped[str] = mapped_column(String(300), default="")
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ci_status: Mapped[str] = mapped_column(String(20), default="")  # pending|success|failure|...
    review_rounds: Mapped[int] = mapped_column(Integer, default=0)
    ci_fixes: Mapped[int] = mapped_column(Integer, default=0)
    approved_by: Mapped[str] = mapped_column(String(80), default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    artifacts: Mapped[str] = mapped_column(Text, default="{}")  # JSON: stage -> artefact
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


# ---------- Evaluation (golden datasets) ----------
class EvalRun(Base):
    """One model graded against one golden dataset version."""

    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset: Mapped[str] = mapped_column(String(60), index=True)
    dataset_version: Mapped[str] = mapped_column(String(80))  # version + content hash
    provider: Mapped[str] = mapped_column(String(20))
    model_plan: Mapped[str] = mapped_column(String(80))
    model: Mapped[str] = mapped_column(String(120), default="")  # model id actually called
    status: Mapped[str] = mapped_column(
        String(20), default="queued"
    )  # queued|running|succeeded|failed
    cases_total: Mapped[int] = mapped_column(Integer, default=0)
    cases_done: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[str] = mapped_column(Text, default="{}")  # JSON
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EvalCase(Base):
    """The trace of one golden case: prompt, answer, expected, and how it was scored."""

    __tablename__ = "eval_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("eval_runs.id"), index=True)
    case_id: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="ok")  # ok | error
    prompt: Mapped[str] = mapped_column(Text, default="")  # JSON list of messages sent
    answer: Mapped[str] = mapped_column(Text, default="{}")  # JSON parsed model answer
    raw: Mapped[str] = mapped_column(Text, default="")  # raw model text
    expected: Mapped[str] = mapped_column(Text, default="{}")  # JSON
    scoring: Mapped[str] = mapped_column(Text, default="{}")  # JSON: outcome per field + why
    correct: Mapped[bool] = mapped_column(Boolean, default=False)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")

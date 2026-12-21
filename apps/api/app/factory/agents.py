"""The factory's agents: who they are, what they may touch, and what they hand over."""

from typing import Literal

from pydantic import BaseModel, Field

# Stage order shown on screen. "approval" is the human sign-off on the spec.
STAGES = (
    "intake",
    "requirements",
    "approval",
    "architecture",
    "reproduce",  # Bugs only: the regression test must fail on the current code first
    "development",
    "testing",
    "review",
    "pr",
    "ci",
    "jira",
)

FACTORY_ROLES: dict[str, str] = {
    "requirements": "Requirements agent: turns the Jira story into testable acceptance scenarios.",
    "architect": "Architecture agent: impact analysis, files to change, API contract, test plan.",
    "coder": "Coding agent: implements the design on the factory branch.",
    "tester": (
        "Test agent: writes one test per scenario (for a bug, before the fix), runs pytest, "
        "ruff and mypy."
    ),
    "reviewer": (
        "Reviewer agent: reviews the diff against the spec and AGENTS.md; can send it back."
    ),
    "pr": "PR agent: writes the pull request with full traceability and opens it.",
    "ci": "CI agent: watches GitHub Actions and sends a red build back for one fix.",
}

FACTORY_NAMES: dict[str, str] = {
    "requirements": "Requirements agent",
    "architect": "Architecture agent",
    "coder": "Coding agent",
    "tester": "Test agent",
    "reviewer": "Reviewer agent",
    "pr": "PR agent",
    "ci": "CI agent",
}

# Least privilege: which worktree tools each factory agent may call. Nobody can merge.
FACTORY_TOOLS: dict[str, tuple[str, ...]] = {
    "requirements": (),
    "architect": ("list_files", "read_file", "search_code"),
    "coder": (
        "list_files",
        "read_file",
        "search_code",
        "write_file",
        "edit_file",
        "run_tests",
        "run_lint",
    ),
    "tester": (
        "list_files",
        "read_file",
        "search_code",
        "write_file",
        "edit_file",
        "run_tests",
        "run_lint",
    ),
    "reviewer": ("list_files", "read_file", "search_code"),
    "pr": (),
    "ci": (),
}
# Actions the factory takes outside the worktree, by agent (for AI Governance).
FACTORY_ACTIONS: dict[str, tuple[str, ...]] = {
    "requirements": ("jira: read story",),
    "pr": ("git: commit + push factory/ branch", "github: open pull request"),
    "ci": ("github: read Actions runs and job logs", "jira: comment + move to In Review"),
}


# ------------------------------------------------------------------ hand-over documents
class Scenario(BaseModel):
    id: str = Field(description="AC-1, AC-2, ... in order")
    title: str
    given: str
    when: str
    then: str


class Spec(BaseModel):
    user_story: str = Field(description="As a <role> I want <capability> so that <benefit>")
    scenarios: list[Scenario] = Field(description="2 to 8 testable acceptance scenarios")
    out_of_scope: list[str] = Field(description="What this change will not do")
    open_questions: list[str] = Field(description="Questions for the product owner; may be empty")
    risk: Literal["low", "medium", "high"]
    risk_reason: str = Field(description="Patient safety, data integrity or regulatory impact")


class FileChange(BaseModel):
    path: str
    change: str = Field(description="What changes in this file and why")


class TestPlanItem(BaseModel):
    scenario_id: str
    test_name: str
    file: str


class Design(BaseModel):
    summary: str = Field(description="The approach in 2 to 4 sentences")
    files: list[FileChange]
    api_contract: str = Field(description="Endpoints, request and response shapes, status codes")
    data_changes: str = Field(description="Schema or data changes, or 'None'")
    test_plan: list[TestPlanItem]
    risks: list[str]


class Finding(BaseModel):
    severity: Literal["blocker", "major", "minor", "nit"]
    file: str
    comment: str


class Review(BaseModel):
    verdict: Literal["approve", "request_changes"]
    summary: str
    findings: list[Finding]


class PrText(BaseModel):
    title: str = Field(description="Imperative, under 70 characters, without the Jira key")
    summary: str = Field(description="3 to 6 Markdown bullets: what changed and why")

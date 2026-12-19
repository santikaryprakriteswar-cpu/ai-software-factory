"""Missions the software factory can run. Each one has a goal and a rubric for the evaluator."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Mission:
    id: str
    title: str
    area: str  # Engineering productivity | DevOps | QA automation
    goal: str
    agents: tuple[str, ...]
    rubric: tuple[str, ...]
    tags: tuple[str, ...] = field(default_factory=tuple)


MISSIONS: dict[str, Mission] = {
    m.id: m
    for m in [
        Mission(
            id="fix-scheduling-bug",
            title="Fix: back-to-back HelixVM visits rejected",
            area="Engineering productivity",
            goal=(
                "Physicians report that booking a visit that starts exactly when the previous one "
                "ends (09:00-09:30 then 09:30-10:00) is rejected as a conflict. Find the root "
                "cause in the code, propose a minimal patch as a unified diff, and propose a "
                "regression test. Confirm the current test suite status. Do not claim the fix is "
                "applied: a human reviews and merges it."
            ),
            agents=("developer", "qa"),
            rubric=(
                "Root cause names the exact file, function and comparison operator",
                "Patch is a minimal unified diff that fixes touching intervals and keeps real overlaps rejected",
                "Regression test covers back-to-back visits and a true overlap",
                "Current test suite result is reported from an actual run_tests call",
                "No claim that code was changed or merged",
            ),
            tags=("bug", "HVM"),
        ),
        Mission(
            id="release-readiness",
            title="Release readiness: go / no-go for HelixVM web",
            area="DevOps",
            goal=(
                "Decide whether the next HelixVM release can ship today. Check live service health "
                "and SLOs, the last 30 days of delivery metrics for the helixvm team, the open "
                "backlog for critical bugs, and the test suite. Give a go / no-go with evidence and "
                "the conditions to ship."
            ),
            agents=("devops", "qa"),
            rubric=(
                "Uses live SLO data (availability, p95) with numbers",
                "Uses DORA metrics for the helixvm team with numbers and tiers",
                "Lists open critical or high-priority bugs from the backlog",
                "Reports an actual test run result",
                "Ends with a clear go or no-go and explicit conditions",
            ),
            tags=("release", "DORA"),
        ),
        Mission(
            id="incident-triage",
            title="Incident triage: API error rate and latency",
            area="DevOps",
            goal=(
                "On-call alert: the API error budget may be burning. Determine whether there is an "
                "active incident, which routes are affected, the most likely cause, customer impact "
                "for Marketplace partners and HelixVM patients, and the next three actions from the "
                "runbook. If there is no incident, say so with evidence."
            ),
            agents=("devops",),
            rubric=(
                "States clearly whether an incident is active, backed by SLO numbers",
                "Names affected routes with error counts or latency",
                "Gives a root-cause hypothesis tied to log evidence (request ids or clusters)",
                "Describes customer impact in business terms",
                "Lists three concrete next actions",
            ),
            tags=("SRE",),
        ),
        Mission(
            id="qa-coverage",
            title="QA automation: close test gaps in business rules",
            area="QA automation",
            goal=(
                "Review the business rules in apps/api/app/services (scheduling and treatment "
                "eligibility) and their tests. Run the suite, identify untested edge cases (for "
                "example birthdays, touching intervals, cancelled visits), flag any rule that "
                "looks wrong, and write the missing pytest tests as code."
            ),
            agents=("qa", "developer"),
            rubric=(
                "Reports an actual test run result",
                "Identifies at least three specific untested edge cases with file references",
                "Flags the age calculation defect in eligibility (birthday not yet reached)",
                "Provides runnable pytest code using the existing client fixture",
                "Separates confirmed findings from suggestions",
            ),
            tags=("tests", "quality"),
        ),
        Mission(
            id="ai-value-brief",
            title="Engineering productivity brief for the CDO",
            area="Engineering productivity",
            goal=(
                "Write a one-page brief for the Chief Digital Officer on what AI-assisted "
                "engineering delivered over the last 12 months: adoption, hours saved, net value "
                "and payback, DORA movement, and the business outcomes it moved (partner onboarding, "
                "time to treatment). Every number must come from a tool result."
            ),
            agents=("devops", "developer"),
            rubric=(
                "Every number is traceable to a tool result in this run",
                "Covers adoption, hours saved, net value, payback and ROI",
                "Covers DORA tier movement with at least two keys",
                "Links engineering speed to at least one business outcome",
                "Fits on one page and ends with a recommendation",
            ),
            tags=("exec", "ROI"),
        ),
    ]
}

# Which MCP tools each specialist may call (least privilege).
AGENT_TOOLS: dict[str, tuple[str, ...]] = {
    "developer": (
        "list_backlog",
        "read_source",
        "search_code",
        "run_tests",
        "ai_value",
        "delivery_metrics",
    ),
    "qa": ("run_tests", "read_source", "search_code", "list_backlog", "treatment_eligibility"),
    "devops": (
        "service_health",
        "search_logs",
        "analyze_logs",
        "dora_metrics",
        "delivery_metrics",
        "pipeline_status",
        "list_backlog",
        "ai_value",
        "run_tests",
    ),
}

AGENT_ROLES: dict[str, str] = {
    "supervisor": "Engineering manager agent: plans, delegates, decides when the goal is met.",
    "developer": "Software engineer agent: reads code, finds root causes, proposes patches.",
    "qa": "QA automation agent: runs tests, finds gaps, writes test code.",
    "devops": "DevOps/SRE agent: health, logs, pipelines, DORA, release decisions.",
    "evaluator": "Evaluator agent: scores the work against the mission rubric (LLM-as-judge).",
}

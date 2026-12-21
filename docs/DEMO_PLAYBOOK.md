# Demo playbook: 12 engineering use cases with Claude Code

Each use case lists **the exact prompt**, **what to show**, and **the business metric it
moves**. Times are typical for this repo; rehearse once. Jira keys below are placeholders:
use the keys printed by `make jira-seed`.

**Before the demo:** API · web · `python scripts/demo/seed_demo.py` · traffic (keep it running)
· `ANTHROPIC_API_KEY` in `.env` and one agent run done as a warm-up
· VS Code open on the repo with the Claude panel · `/mcp` shows devpulse + atlassian connected
· browser tabs: EngineeringPulse UI, Jira board, GitHub repo.

**Suggested 30-minute run for an executive audience:** 0 → 0b → 1 → 3 → 7 → 0 (close).
Keep the rest as backup or for an engineering deep-dive.

---

## 0. The storyline: one year of AI-assisted engineering at Cirventis (5 min)
**Screen:** Business Value (home), range *Last 12 months*.
**Say:** "We started measuring in January, before anyone was trained. Here is what happened."
**Walk the J-curve left to right:**
1. **January, baseline + Wave 1.** We measured first, then trained everyone (half a day),
   starting with three champions. DORA *medium*.
2. **February, the learning dip.** Throughput dips while people learn, change fail rate
   climbs (DORA 2025 found the same: AI raises speed and instability together). Cumulative
   net goes negative, but only by about $7k: we kept training short and targeted.
3. **March, payback in month 3.** Guardrails land (CLAUDE.md rules, test-first fixes, Claude
   PR review in CI), change fail rate drops below baseline, two in three engineers use it
   weekly, and the curve crosses zero. Open the *Investor view* row: return on AI investment,
   cost per engineer per month, net value against engineering payroll, capacity freed.
4. **May, Wave 2: skills, hooks, MCP.** Time saved per engineer climbs toward the DX benchmark.
5. **July, partner-onboarding kit.** Value compounds: about $50k cumulative by July.
6. **September onward.** Agents in the pipeline on Bedrock; run-rate about $333k a year at
   roughly 12× return on AI spend.
**For a PE audience:** lead with "paid back in month 3, 4.3× return on tools plus training
in year one". Investors don't wait two quarters for a J-curve to turn.
**Then:** switch *Value lens* to *+ attributed business growth* ("Finance agreed a 15% share")
and show the curve steepen. Switch *Team* to show it per team. Open **Executive Overview** for
the chain adoption → engineering speed → partner onboarding and time to treatment.
**If asked how it's measured:** utilization / impact / cost from the DX framework, DORA from
CI and incidents, business KPIs from the order DB and HelixVM analytics. All inputs live in
one file; [METRICS_CONFIG.md](METRICS_CONFIG.md) has the method for each.
**Bridge to Cytel:** "Same playbook: baseline first, train in waves with guardrails, expect a
dip, measure payback in months, then put agents in the pipeline."

## 0b. The agent factory, live (6 min) · *Lead time, recovery time, change fail rate*
**Screen:** Agent Trace. **Before:** Reliability → start a drill (800 ms / 0.2).
**Do:** run *Incident triage* (DevOps agent) or *Fix: back-to-back HelixVM visits rejected*
(Developer + QA).
**Point at, while it runs:** the supervisor's plan and the handoffs in the graph; MCP calls
(`service_health`, `analyze_logs`, `read_source`, `run_tests`) in the trace with arguments
and results; the model on every step, tokens and cost; the evaluator's rubric scores and the
dashed *reason again* loop when a cycle falls short. **Close:** the final answer, the cost of
the run (cents), and "agents propose, humans merge".
**Then Bedrock:** switch *Provider* to *Amazon Bedrock* and run the same mission. "Same graph,
same MCP tools, now inside our AWS account: IAM, CloudTrail, Guardrails, billing on the AWS
invoice."
**Then the bake-off:** scroll to *Model evaluation*, pick the mission, click *Benchmark on N
providers* (Claude on the Anthropic API and Bedrock, GPT on OpenAI, an open model on Ollama).
"We don't pick models by brand. Every model runs the same mission against the same rubric, and
we compare judge score, tool-call success, latency and cost per goal met. Haiku-class models do
the routine work for cents; we pay for Opus or Astra only where the score says it's worth it."
Details: [AGENT_FACTORY.md](AGENT_FACTORY.md).

## 0b2. Sustaining vs new, on SAFe cadence (4 min) · *Cost, predictability*
**Screen:** Investment Mix.
1. Capacity chart: "In January 70% of engineering went to keeping existing products running.
   Today it's under our 40% target, and the difference went into new products."
2. Scorecard: same DORA keys, velocity and cost for both. "Legacy changes used to fail twice
   as often. AI-written regression tests closed that gap."
3. Hours AI gave back on sustaining: ties to the Business Value screen, same events.
4. Program Increments: predictability from about 67% into the SAFe 80–100% band (stretch
   objectives count, as SAFe defines it); click a PI to
   see objectives, business value and cross-team dependencies.
"For Cytel: legacy products that must be sustained and validated, new products, releases on
the PI cadence. This is the view I'd run the portfolio on from day one."
Details: [INVESTMENT_MIX.md](INVESTMENT_MIX.md).

## 0b2b. Faster, but breaking more? (3 min) · *Stability, trust in AI code*
**Screen:** Code Flow.
1. Verdict: "Faster, and not breaking more". Then say the honest part: change fail rate got
   worse first (peak in February) as AI-written PRs nearly doubled in size.
2. Guardrails that turned it around: CLAUDE.md rules, Claude PR review in CI, a 400-line PR
   budget, a first-review SLO.
3. Where a PR's time goes: waiting for review was the biggest stage (about 2 days). AI did not
   fix that; the review SLO did. Now about half a day.
4. PR size vs quality: big PRs fail and get reworked several times more often.
"DORA says AI raises throughput and instability together. We measured it, saw it, and fixed it."
Details: [CODE_FLOW.md](CODE_FLOW.md).

## 0b2c. Who is accountable for the AI? (3 min) · *Risk, auditability*
**Screen:** AI Governance. **Before:** run at least one agent mission and one evaluation so
the audit log and the model registry have real rows.
1. Controls: each one is checked against the repository when the page loads (agents hold no
   write tools, secrets are unreadable, pushes need a person, GitHub is read-only).
2. Model registry: Claude models approved for delivery, others pilot only, with evaluation
   coverage on the golden datasets and a 90-day review date.
3. Audit log: filter to MCP tool calls and show exactly what an agent read.
"In a GxP shop the question is not whether AI is allowed. It's whether you can show who
owns it, what it touched, and how you know it was right."
Details: [GOVERNANCE.md](GOVERNANCE.md).

## 0b2d. Tooling, uptime and observability (4 min) · *Platform maturity*
**Screens:** AI Tooling, Uptime, Observability.
1. AI Tooling: one standard (Claude Code), agents on Bedrock, Codex in pilot, Copilot retired.
   6× value per dollar.
2. Uptime: customer-facing availability back above the 99.9% SLO; time to detect 49 → 5 min.
3. Observability: click the `agent.run` trace (after Step 15's run): model and tool spans.
   "Same code exports to Application Insights on Azure."
Details: [OBSERVABILITY.md](OBSERVABILITY.md).

## 0b3. Kanban for sustaining, release train for products, evidence for free (5 min) · *Validation cost*
**Screen:** Release Flow.
1. Left: sustaining on Kanban (85% of items done within ~4 days). Right: the PI release train.
2. Releases table: code complete → released 17 → 3 days (26.1 shipped after its PI ended), IP
   days spent stabilising 8 → under 1 (SAFe's "hardening" failure pattern), evidence automated
   12% → 91%, validation hours 280 → 27.
3. Promotion pipeline: one build, four stages, OQ/PQ and e-signature gates.
4. Evidence pack: traceability matrix, then **Download validation summary report**.
"In a validated environment the documentation is the bottleneck. Here it is a by-product."
Details: [RELEASE_FLOW.md](RELEASE_FLOW.md).

## 0c. How we know the agents are right (4 min) · *Change fail rate, trust*
**Screen:** Evaluation. **Before:** run "Evaluate on all 6 datasets" once on Haiku 5.5 and once
on another provider so the leaderboard has rows.
1. Open **Release go / no-go**: show the written release policy and a golden case with its rationale.
2. Open the latest run: precision, recall, F1, specificity, the confusion matrix. "A false
   alarm costs us a delayed release; a miss costs us an incident. We watch both."
3. Open a wrong case: prompt, answer, expected, why. "Every grade is traceable."
4. **Judge calibration**: "The judge that decides when an agent is done is itself graded against
   human grades. If kappa drops, we stop trusting the loop."
5. Leaderboard: same golden set across Anthropic, Bedrock, OpenAI and Ollama.
Details and what to confirm first: [EVALUATION.md](EVALUATION.md).

## 1. Bug fix, test-first: compliance bug (5 min) · *Bug turnaround*
**Jira:** "Weight-loss eligibility accepts a patient the day before their 18th birthday" (Highest, HVM-1418).
**Prompt:** `/fix-bug HVM-1418`
**Watch Claude:** read the ticket via Atlassian MCP → write a failing test in
`tests/test_eligibility.py` → find `services/eligibility.age_on` (year subtraction ignores the
birthday) → fix → edge-case tests (birthday today, Feb 29) → lint and tests green → commit →
comment root cause on Jira → move to In Review.
**Point at:** the red→green test, the Jira comment, the PR. "A consent-compliance risk closed
in minutes, with a regression test so it can't come back."

## 2. Bug fix: scheduling (3 min) · *Bug turnaround*
**Prompt:** `/fix-bug back-to-back telehealth appointments return 409`
Claude finds `overlaps()` uses `<=` (closed intervals) and switches to half-open `[start, end)`.
Shows that the existing overlap test still passes and adds a back-to-back test.

## 3. Feature from a Jira story to a PR (8 min) · *Feature lead time, features/week*
**Jira:** "Reschedule an appointment".
**Prompt:** `/implement-ticket DP-3`
**Watch:** plan shown first (approve it) → tests per acceptance criterion → endpoint in
`routers/telehealth.py` reusing `find_conflict` (excluding itself) → `schemas.py` + `api.ts`
updated together → PR via `gh` with template → Jira moved to In Review with `ai-assisted` label.
**Then in GitHub:** the **Claude PR Review** workflow posts inline review comments
automatically. Reply `@claude address the review comments` to show the loop closing.

## 4. Test coverage on demand (3 min) · *Change fail rate*
**Prompt:** `/write-tests apps/api/app/services`
Claude measures coverage, lists untested behaviors, writes them, re-measures. If it finds the
eligibility age bug, it **stops and reports it** instead of encoding it. Then `/fix-bug` it.
(The *QA automation* agent mission does the same thing autonomously.)

## 5. Code review with a subagent (3 min) · *Change fail rate, review wait time*
**Prompt:** `/review-pr` (on the branch from #3)
Delegates to the **code-reviewer** subagent (read-only tools). Output: verdict plus
`severity · file:line · issue · fix`, max 10 findings, no lint nits.

## 6. SRE: live incident drill (6 min) · *Recovery time (MTTR)*
**Screen:** Operations → set 800 ms / 0.2 → **Start drill**. Availability turns red, burn rate
climbs. Log Analyzer → **Analyze with AI** shows clustered 503s and the hypothesis.
**Prompt in VS Code:** `/incident-triage API error rate spiking on /tasks`
**Watch:** Claude uses the **devpulse MCP** (`service_health`, `analyze_logs`,
`search_logs`), declares severity against the SLO, opens an incident, identifies the chaos
drill, proposes mitigation, **asks before** disabling it, verifies recovery, resolves the
incident (recovery time recorded for DORA).
**Follow-up:** `/postmortem` writes a blameless postmortem in `docs/sre/postmortems/` and offers
to file action items in Jira.

## 7. Customer onboarding accelerator (6 min) · *Onboarding time*
**Jira:** "Inbound EHR appointment webhook for new clinic customer" (label `onboarding`).
**Prompt:** `/new-integration ehr-appointments inbound` (paste a sample JSON payload)
**Watch:** scaffolded adapter modeled on the Jira webhook: HMAC verification, pure mapping
function, idempotent upsert, env config, tests with recorded payloads, customer-facing setup
doc. "Integration work is usually what holds up a new customer's go-live. This is the
work that compresses onboarding from weeks to days."

## 8. DevOps: CI failure triage (4 min) · *Lead time, pipeline success rate*
Break CI on purpose (e.g. change an expected status code in a test), push a PR.
The **Claude CI Failure Triage** workflow reads the failed log and comments **Cause · Evidence ·
Fix · Prevention** on the PR. Locally: `/ci-triage`.

## 9. Sustaining: dependency upgrade (4 min) · *Engineering cost, security exposure*
**Prompt:** `/dependency-upgrade all-patch`
Claude inventories outdated packages, reads changelogs for minors, upgrades, runs tests and
the container build, and drafts a PR per risk group. Mention the **weekly sustaining sweep**
workflow that files a prioritized issue every Monday with no one asking.

## 10. Log analysis in plain English (2 min) · *MTTR*
**Prompt:** `/log-analyze 1h` or just *"What's going on with the API in the last hour?"*
The MCP tools make the logs queryable conversationally; answers cite request ids and p95.

## 11. Backlog grooming (3 min) · *Planning time, predictability*
**Prompt:** `/jira-groom project = DP AND status = "To Do"`
Claude rewrites stories, adds Given/When/Then criteria grounded in the actual code, estimates,
flags splits/duplicates, and **asks before** writing back to Jira.

## 12. Release notes (2 min) · *Lead time*
**Prompt:** `/release-notes v0.1.0..HEAD`: customer-facing and internal notes from merged PRs
and Jira summaries.

---

## How usage turns into the ROI numbers
Every skill run is captured by the `UserPromptSubmit` hook (`.claude/hooks/record_usage.py`)
→ `POST /ops/value/events` → the Business Value J-curve. Baselines (manual vs assisted minutes
per skill), hourly rate and AI spend are in `config/business_metrics.toml`. Time them on a
sample of real tickets and replace the `[est]` values (see METRICS_CONFIG.md).

## Planted bugs (for rehearsal)
| Area | Location | Symptom |
|---|---|---|
| HelixVM visits | `services/scheduling.py::overlaps` | back-to-back bookings return 409 (HVM-1412) |
| HelixVM eligibility | `services/eligibility.py::age_on` | age off by one before the birthday (HVM-1418) |

Reset between rehearsals: `git stash` / `git checkout .` and restart the API.

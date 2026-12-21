# Executive brief: AI-assisted engineering as a value-creation lever

*Audience: operating partners, portfolio CEOs/CTOs. Pair with the live EngineeringPulse demo.*

## The thesis
Engineering is often the largest controllable cost line in a software or tech-enabled
business, and it is often the bottleneck on revenue: new customers wait on integrations, and
roadmap commitments slip. AI coding agents act on both sides:

| Lever | Mechanism | KPI that proves it |
|---|---|---|
| **Revenue velocity** | Integrations and onboarding work compressed | Customer onboarding time (days) |
| **Throughput** | Ticket → tested PR faster; review and CI triage automated | Features delivered / week, change lead time |
| **Unit cost** | Same team, more output; sustaining work automated | Engineering cost per delivered item |
| **Quality & resilience** | Test-first fixes, automated review, AI incident triage | Bug turnaround, change fail rate, recovery time |
| **Key-person risk** | Knowledge encoded in CLAUDE.md, skills, runbooks | Onboarding time for new engineers |

## How we measure (no vanity metrics)
1. **DORA five keys**, the industry standard from Google's DevOps Research & Assessment
   program, benchmarked against the 2024 Elite/High/Medium/Low clusters: deployment frequency,
   change lead time, change fail rate, failed-deployment recovery time, and deployment rework
   rate (added in 2024).
2. **Business outcomes from the system of record**: Jira created→resolved timestamps for
   onboarding (label `onboarding`), features and bugs, and team cost ÷ throughput for cost
   per item.
3. **Baseline month vs every month after**, on the same teams, with the training waves marked
   so improvements line up with what caused them.
4. **Attribution**: hooks record which AI workflow touched which ticket. PRs carry an
   "AI assistance" checkbox, so AI-assisted and non-assisted cycle times can be compared
   (`make metrics`).

## The 12-month story (Cirventis / HelixVM, as configured in EngineeringPulse)
| | January (baseline) | December | Change |
|---|---|---|---|
| Engineers using Claude Code weekly | 12% | 93% | adoption in three training waves |
| DORA overall tier | Medium | High | change fail rate rose first, then fell below baseline |
| Change lead time | ~8 days | under a day | |
| Bug turnaround | ~70 h | ~19 h | |
| Partner onboarding (contract → go-live) | 36 days | 12 days | B2B revenue arrives sooner |
| HelixVM time to treatment | 78 min | 29 min | |
| Cumulative AI net value | −$7k trough (Feb) | about +$155k | payback in March (month 3), run-rate ≈ $333k/yr at ≈ 12× |

*These figures are the planning values in `config/business_metrics.toml`. Replace the `[est]`
values with Cirventis actuals before quoting them as measured; the checklist and the method
for each number are in [METRICS_CONFIG.md](METRICS_CONFIG.md).*

**Why a J-curve:** adoption costs money and attention before it pays. Training hours, seats
and a learning dip (throughput down, instability up, exactly what DORA 2025 reports) come
first; the return compounds once guardrails and team workflows are in place. Showing the dip
is what makes the payback credible.

## From assistants to agents
The next step is agents in the pipeline. EngineeringPulse runs a LangGraph software factory: a
supervisor plans, developer / QA / DevOps agents act through MCP tools with least privilege,
and an evaluator scores the result against a rubric and sends it back until the goal is met.
Every model call, tool call, token and dollar is traced, so agent work is governed and
costed like any other engineering spend ([AGENT_FACTORY.md](AGENT_FACTORY.md)).

## What to ask a portfolio company
- What are your four DORA keys today, and who owns them?
- What's the median time from signed contract to customer go-live, and how much of it is engineering?
- What share of engineering capacity goes to sustaining work (upgrades, bugs, incidents)?
- Is engineering knowledge written down (runbooks, standards) or in people's heads?

## 30/60/90-day rollout
| Phase | Actions | Exit criteria |
|---|---|---|
| **0–30: Instrument** | Baseline DORA + Jira cycle times; CLAUDE.md + 5 core skills; pilot squad of 4–8 | Baseline report signed off; ≥70% weekly active use in pilot |
| **31–60: Scale workflows** | PR review, CI triage, incident triage, sustaining sweep in CI; Jira sync | Lead time and bug turnaround trending down; no rise in change fail rate |
| **61–90: Prove & expand** | Before/after review with finance; extend to all squads; onboarding accelerator on next 2 customers | Board-ready KPI pack; roll-out plan for the remaining teams |

## Governance & risk controls (built into the repo)
- **Human in the loop**: Claude asks before pushes, Jira writes and production-affecting
  actions (`.claude/settings.json` permissions; `ask` list).
- **Secrets & data**: `.env` reads denied; a hook blocks edits to secrets; synthetic data only; no
  PHI in prompts or fixtures (CLAUDE.md rule).
- **Quality gates unchanged**: lint, types, tests, container smoke test, code review all
  still required. AI output goes through the same pipeline as human output.
- **Auditability**: every AI workflow run is logged (skill, engineer, ticket), and every
  change is a reviewed PR linked to Jira.
- **Cost**: per-run caps (`--max-turns`, agent cycle and tool-step limits), workflow
  timeouts; AI spend and training cost are netted on the Business Value J-curve, and every
  agent run shows its token cost.
- **Agents propose, humans merge**: factory agents have read and test tools only; changes come
  back as diffs for review.

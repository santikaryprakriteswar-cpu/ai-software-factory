# Executive brief: AI-assisted engineering as a value-creation lever

*Audience: operating partners, portfolio CEOs/CTOs. Pair with the live DevPulse demo.*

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
3. **Before vs after** over equal windows around the adoption date, on the same team.
4. **Attribution**: hooks record which AI workflow touched which ticket. PRs carry an
   "AI assistance" checkbox, so AI-assisted and non-assisted cycle times can be compared
   (`make metrics`).

## Illustrative outcome profile (DevPulse sample data, 8-engineer team)
| KPI | Before | With AI | Change |
|---|---|---|---|
| Customer onboarding time | ~20 days | ~11 days | ~45% faster |
| Features delivered / week | ~9 | ~16 | ~1.8× |
| Engineering cost per delivered item | ~$2.5k | ~$1.3k | ~48% lower |
| Bug turnaround | ~3 days | ~1.3 days | ~56% faster |
| DORA overall tier | Medium | High | one tier up |

*Illustrative profile used for the demo, not a measured result. Real results depend on
codebase, practices and adoption. The platform exists to measure them.*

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
- **Cost**: per-run caps (`--max-turns`), workflow timeouts; AI spend is shown next to the value
  it produced on the Business Value screen.

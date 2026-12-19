# Demo playbook: 12 engineering use cases with Claude Code

Each use case lists **the exact prompt**, **what to show**, and **the business metric it
moves**. Times are typical for this repo; rehearse once. Jira keys below are placeholders:
use the keys printed by `make jira-seed`.

**Before the demo:** `make api` · `make web` · `make seed` · `make traffic` (keep it running)
· VS Code open on the repo with the Claude panel · `/mcp` shows devpulse + atlassian connected
· browser tabs: DevPulse UI, Jira board, GitHub repo.

**Suggested 30-minute run for an executive audience:** 0 → 1 → 3 → 6 → 7 → 0 (close).
Keep the rest as backup or for an engineering deep-dive.

---

## 0. Open and close on business value (3 min)
**Screen:** Business Value tab.
**Say:** "These are the outcomes a CEO or operating partner cares about: how fast a new customer
goes live, how much we ship, what each delivered item costs, how fast bugs get fixed."
**Show:** the four headline cards (onboarding −45%, features/week 1.8×, cost per item −48%,
bug turnaround −56% on the sample profile), then the ROI row and the DORA tier movement
Medium → High. Change *Engineers* and *$/hour* live to show the model is transparent.
**Be explicit:** the banner says SAMPLE DATA; the same screen computes from Jira and deploy
events once connected (Setup §7). That's the measurement plan, not a promise.

## 1. Bug fix, test-first: compliance bug (5 min) · *Bug turnaround*
**Jira:** "Eligibility age is off by one before the subject's birthday" (Highest).
**Prompt:** `/fix-bug DP-6`
**Watch Claude:** read the ticket via Atlassian MCP → write a failing test in
`tests/test_trials.py` → find `services/eligibility.age_on` (year subtraction ignores the
birthday) → fix → edge-case tests (birthday today, Feb 29) → `make lint test` green → commit →
comment root cause on Jira → move to In Review.
**Point at:** the red→green test, the Jira comment, the PR. "A protocol-deviation risk closed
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
pagination bug, it **stops and reports it** instead of encoding it. Then `/fix-bug` it.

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
→ `POST /ops/value/events` → Business Value "ROI from Claude Code usage". Baselines (manual vs
assisted minutes per use case) are in `apps/api/app/ops/value.py`. Present them as
**assumptions to calibrate**, then replace them with measured cycle times from Jira after
4–6 weeks.

## Planted bugs (for rehearsal)
| Area | Location | Symptom |
|---|---|---|
| Telehealth | `services/scheduling.py::overlaps` | back-to-back bookings return 409 |
| Trials | `services/eligibility.py::age_on` | age off by one before birthday |
| Tasks | `routers/tasks.py::list_tasks` | `page=1` skips the first `size` results |

Reset between rehearsals: `git stash` / `git checkout .` and restart the API.

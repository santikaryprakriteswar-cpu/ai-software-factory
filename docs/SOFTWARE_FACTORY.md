# Software factory: a Jira story to a GitHub pull request

The **Jira to PR** screen takes a real story from Jira through seven agents to a pull request.
A person signs off the spec before any code is written and merges the PR at the end. Setup is
WINDOWS_SETUP Step 19.

## The flow

```
Jira story ──► Requirements agent ──► [ person signs off the spec ] ──► Architecture agent
                     ▲  send back with notes                                  │
                                                                              ▼
                                   Bugs only: Test agent writes the regression tests, the
                                   factory runs them on the unfixed code: they must FAIL
                                                                              │
                                                                              ▼
            ┌────────────── Coding agent ◄── review findings (max 2 rounds) ──┐
            │                    │                                           │
            │                    ▼                                           │
            │               Test agent ──► pytest + ruff + mypy (run by the factory)
            │                    │                                           │
            │                    ▼                                           │
            │              Reviewer agent ──── gates not met ───────────────┘
            │                    │ gates met (or rounds used up → draft PR)
            │                    ▼
            │                PR agent ──► commit, push factory/HVM-…, open the PR
            │                    │
            │                    ▼
            └─ CI red (1 fix) ◄─ CI agent ──► GitHub Actions on the PR
                                 │ green
                                 ▼
                    Jira: comment (PR link, scenario → test) + In Review
                                 │
                                 ▼
                    a person reviews and merges (Jira Sync moves it to Done)
```

| Agent | Hands over | Tools |
|---|---|---|
| Requirements | User story, Given/When/Then scenarios AC-1…n, out of scope, open questions, risk | reads the Jira story |
| Architecture | Files to change, API contract, data changes, one test per scenario | list, read, search the repo |
| Coding | The change on the `factory/` branch | read, search, write, edit, run tests, run lint |
| Test | One test per scenario, docstring starts with its scenario id | same as coding |
| Reviewer | Verdict and findings (blocker, major, minor, nit). Gets the diff, spec, design, rules, the factory's test output and, for bugs, the red run | list, read, search the repo (read-only) |
| PR | Title and summary; the factory adds the evidence tables | git commit and push, GitHub PR |
| CI | Waits for GitHub Actions; sends a red build back once | GitHub Actions runs and job logs, Jira |

Two LangGraph graphs: phase 1 (intake → requirements) ends at the sign-off; phase 2 (build →
PR → CI → Jira) starts when a person approves. The approved spec is in the database, so a
restart of the API while the spec waits loses nothing.

## The gates (the factory checks them, not the models)

A change goes to the PR as ready only if **all** of these hold. Otherwise it goes back to the
coding agent with the reasons (up to `max_review_rounds`), and after the last round it opens as
a **draft** PR with the reasons in its description.

1. pytest is green: counts come from the JUnit report of a run the factory starts itself.
   For a **Bug**, at least one new regression test must also have failed on the unfixed code
   (the *Reproduce bug* step); that red commit stays in the branch history.
2. ruff, ruff format and mypy are clean (the same checks as `.github/workflows/ci.yml`).
3. Every scenario has a test: read from the test code on the branch (`AC-n` in the test's
   docstring or name), not from what an agent says.
4. The reviewer agent approves, with no blocker or major finding.

## What the agents can and cannot do

* Code is written only in a git worktree (`.factory/worktrees/run-<n>`) on a branch
  `factory/<KEY>-<summary>`. Your own working copy is never touched.
* `.env`, `.git/`, keys and secrets cannot be read or written. CI workflows (`.github/`),
  `AGENTS.md`, `CLAUDE.md`, `.claude/` and the factory's own code are read-only to the agents.
* Only `factory/` branches can be pushed, with your own git login. The GitHub client has no
  merge call. The token needs Pull requests write and Actions read on one repository.
* Every phase is bounded: `[factory]` in `config/business_metrics.toml` (tool steps, review
  rounds, CI fixes, phase time limit) plus the agent watchdog. Cancel works at any stage.
* AI Governance lists the seven agents with their owners and the control **SF-1**. The audit
  log records who started each run and who signed off, sent back or rejected the spec.

## Evidence for a regulated release (GxP)

Each PR carries: the Jira link, who signed off the spec and when, the scenario → test table,
the test counts, lint results, review rounds and findings, the design and the models used.
The Jira story gets the same scenario → test list. Together with the Release Flow evidence pack
this gives story → requirement → test → PR → CI → release traceability without anyone writing it
by hand.

## What the PR carries

The PR description follows `.github/pull_request_template.md` (Jira, What & why, How tested, AI
assistance ticked for the software factory) and adds: who signed off the spec, the scenario →
test table, test and lint results, for a bug the red run output and the commit that holds the
failing test, the reviewer's findings, the design and the models used. The project key comes
from the ticket (`JIRA_PROJECT_KEY`), so `ASF-2` is as valid as `HVM-1412`.

## The demo bug

A real telehealth defect in this repo: the conflict check treats a visit that starts exactly
when the previous one ends as an overlap. Create it by hand in Jira so existing issues stay
untouched, then set `JIRA_ISSUE_KEY` to its key.

* **Issue type:** Bug · **Priority:** High · **Labels:** `telehealth`, `scheduling`
* **Summary:** Back-to-back telehealth visits are rejected as double-booked
* **Description:**

```
Clinicians cannot book virtual visits back to back. A visit that starts exactly when the previous one ends (09:00-09:30, then 09:30-10:00) is rejected as "provider already booked". Care coordinators work around it by leaving gaps between visits, which costs about one visit slot per clinician per session and delays patients.

Steps to reproduce
1. Create a provider and a patient.
2. Book a visit for the provider on 2027-01-10 from 09:00 to 09:30 (POST /telehealth/appointments).
3. Book the same provider from 09:30 to 10:00.

Expected: the second visit is booked (201 Created).
Actual: 409 Conflict "provider already booked (appointment 1)". A visit ending exactly at 09:00 (08:30-09:00) is rejected the same way.

Acceptance criteria
AC-1 A visit that starts exactly when the provider's previous visit ends is booked.
AC-2 A visit that ends exactly when the provider's next visit starts is booked.
AC-3 A visit that overlaps an existing visit by any amount is still rejected with 409.
AC-4 A cancelled visit never blocks a new booking.
```

AC-1 and AC-2 fail on today's code; AC-3 and AC-4 guard behaviour that must not change. The
same defect is what the Agent Trace mission *fix-scheduling-bug* analyses (it only proposes a
patch). Once the factory's PR is merged, that mission will find the bug already fixed. The
golden eval case BL-01 quotes the code as it was (`evals/snapshots/BL-01/`), so the Evaluation
datasets and their tests are not affected by the fix.

## Jira access modes

| `.env` | Effect |
|---|---|
| `JIRA_TOKEN_SCOPED=true` | Calls `https://api.atlassian.com/ex/jira/<cloud id>`, as tokens with scopes require. `JIRA_CLOUD_ID` blank = looked up from `<site>/_edge/tenant_info` |
| `JIRA_ALLOW_WRITE=false` | Reads only. No comment, no In Progress / In Review; the run shows the comment it would have posted. `seed.py` refuses to create issues |
| `JIRA_ISSUE_KEY=ASF-2` | Preselected on the screen, listed first even if the search doesn't return it |

## Cloud and tools

The factory talks to Jira Cloud REST v3 and GitHub REST, and runs on any of the four model
providers (Anthropic API, Amazon Bedrock, OpenAI, Ollama). Jira and GitHub sit behind two small
interfaces (`JiraLike`, `GitHubLike` in `apps/api/app/factory/`), so Azure Boards and Azure Repos
/ Azure Pipelines are one adapter each; nothing in the pipeline depends on a cloud.

## Talk track for a CDO (2 minutes)

1. "This is a real story from our Jira. Seven agents, each with one job and only the tools that
   job needs."
2. "The requirements agent turns it into testable scenarios. Nothing is coded until a person
   signs this off. That's the control a regulated business needs, and it's in the audit log."
3. "The coding and test agents work on their own branch. The factory runs the tests and the type
   checks itself, and reads the traceability from the test code. If a scenario has no test, the
   reviewer can't pass it."
4. "The PR arrives with the evidence a validation reviewer would otherwise assemble by hand.
   CI runs, and if it's red the factory fixes it once. A person merges. The agents can't."
5. "Every model and tool call has a cost and a trace. The same run shows up in Agent Trace,
   Governance and, once merged, in the DORA numbers."

## Honest status

* Tested here end to end with scripted models, an in-memory Jira and GitHub, and a real git
  repository with real pytest, ruff and mypy runs (`apps/api/tests/test_factory.py`), and with
  a worktree of this repository (full API suite in about 45 s, lint and mypy in about 20 s on
  Linux). It has not yet been run here against a real Jira site, GitHub or a real model.
* Quality of the code the agents write depends on the model. The Recommended mix uses Opus for
  architecture and review and Sonnet for coding and tests; Haiku alone is cheaper but more
  likely to need the second review round.
* The test tools cover the API (pytest, ruff, mypy). Web changes are checked by CI on the PR
  (lint, typecheck, vitest, build), not inside the factory.

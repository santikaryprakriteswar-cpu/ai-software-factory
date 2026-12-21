# Software factory: a Jira story to a GitHub pull request

The **Jira to PR** screen takes a real story from Jira through seven agents to a pull request.
A person signs off the spec before any code is written and merges the PR at the end. Setup is
WINDOWS_SETUP Step 19.

## The flow

```
Jira story ──► Requirements agent ──► [ person signs off the spec ] ──► Architecture agent
                     ▲  send back with notes                                  │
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
| Reviewer | Verdict and findings (blocker, major, minor, nit) | none: reads the diff, spec, design, rules, results |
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

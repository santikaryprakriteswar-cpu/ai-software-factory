---
name: implement-ticket
description: Implement a EngineeringPulse Jira story end to end (plan, tests first, code, PR). Use when asked to build a feature or story by Jira key. Do not use for bug fixes (use fix-bug).
---
# Implement a Jira ticket — Codex copy of .claude/skills/implement-ticket

Keep this in step with `.claude/skills/implement-ticket/SKILL.md`. Rules come from AGENTS.md.

1. **Read the ticket** from Jira with the Atlassian MCP server (or the text the engineer
   pastes): summary, description, acceptance criteria, linked issues.
   If acceptance criteria are missing, draft them and ask before coding.
2. **Branch**: `<KEY>-<short-slug>`.
3. **Plan** (show it, keep it short): files to touch, API/schema changes, tests to add.
   Business rules go in `apps/api/app/services/`; mirror `schemas.py` in `apps/web/src/api.ts`.
4. **Tests first** for each acceptance criterion (pytest / Vitest). Run them; confirm they fail.
5. **Implement** until green. Run tests and lint (AGENTS.md, Commands).
6. **Commit** `<KEY>: <imperative summary>`. Push only after the engineer confirms.
7. **PR** body from `.github/pull_request_template.md`; tick "Codex used".
8. **Jira**: comment with the PR link and a 3-line summary, move to *In Review*, add labels
   `ai-assisted` and `codex` (ask before writing to Jira).

Report: what changed, tests added, anything deferred.

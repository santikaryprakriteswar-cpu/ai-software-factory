---
name: implement-ticket
description: Implement a Jira ticket end to end: read it, plan, code, test, open a PR and update Jira. Use when asked to build a feature or story by Jira key.
argument-hint: "<JIRA-KEY>"
---
# Implement a Jira ticket

Ticket: $ARGUMENTS

1. **Read the ticket** with the Atlassian MCP (`getJiraIssue`): summary, description, acceptance
   criteria, linked issues. If acceptance criteria are missing, draft them and ask before coding.
2. **Branch**: `git checkout -b $ARGUMENTS-<short-slug>`.
3. **Plan** (show it, keep it short): files to touch, API/schema changes, tests to add.
   Follow CLAUDE.md layout: rules in `services/`, schema changes mirrored in `apps/web/src/api.ts`.
4. **Tests first** for each acceptance criterion (pytest / Vitest), run them, confirm they fail.
5. **Implement** until green. Run `make lint test`.
6. **Commit** `$ARGUMENTS: <imperative summary>`; push only after the user confirms.
7. **PR** with `gh pr create` using `.github/pull_request_template.md`; tick "AI assistance".
8. **Jira**: comment with the PR link and a 3-line summary; transition to *In Review*;
   add label `ai-assisted`.

Report: what changed, tests added, PR link, anything deferred.

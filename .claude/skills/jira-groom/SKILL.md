---
name: jira-groom
description: Groom a Jira backlog: tighten stories, add acceptance criteria, estimate, split, and flag duplicates. Use for sprint planning.
argument-hint: "<JQL or epic key>"
---
# Backlog grooming

Scope: $ARGUMENTS (default: `project = DP AND status = "To Do" ORDER BY rank`).

Via the Atlassian MCP, for each issue:
1. Rewrite unclear summaries as user value ("As a … I can … so that …").
2. Add Given/When/Then acceptance criteria grounded in the actual code paths.
3. Estimate (S/M/L) with a one-line rationale from code complexity; split anything L.
4. Flag duplicates, missing dependencies and bugs lacking repro steps.

Show the proposed edits as a table and **ask before writing** changes back to Jira.

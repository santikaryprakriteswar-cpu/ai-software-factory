---
name: fix-bug
description: Reproduce, root-cause and fix a EngineeringPulse bug test-first, then open a PR. Use for a bug report, failing behavior or a Jira Bug key (HVM-1412). Do not use for new features (use implement-ticket).
---
# Fix a bug (test-first) — Codex copy of .claude/skills/fix-bug

Keep this in step with `.claude/skills/fix-bug/SKILL.md`. Rules come from AGENTS.md.

1. Read the bug from Jira with the Atlassian MCP server (steps, expected vs actual). If Jira
   isn't connected, use the text the engineer pastes.
2. **Reproduce with a failing test** in the closest test file under `apps/api/tests/`.
   Run it and show the failure. No fix before a red test.
3. **Root cause**: look in `apps/api/app/services/` first. Explain the cause in one or two
   sentences, including why the existing tests missed it.
4. **Fix** minimally. Add edge-case tests around the boundary (off-by-one, empty, max).
5. Run the API tests and lint (AGENTS.md, Commands; PowerShell on Windows). Never weaken an
   existing assertion.
6. Branch `<KEY>-<short-slug>`, commit `<KEY>: fix <summary>`. Ask before pushing.
   PR body from `.github/pull_request_template.md`, tick "Codex used".
7. **Jira**: comment root cause + fix + PR link on the issue and move it to *In Review*
   (ask before writing to Jira).

Report: root cause, fix, tests, blast radius, follow-ups.

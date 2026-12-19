---
name: fix-bug
description: Reproduce, root-cause and fix a bug test-first, then update Jira. Use for any bug report, failing behavior or Jira Bug key.
argument-hint: "<JIRA-KEY or description>"
---
# Fix a bug (test-first)

Bug: $ARGUMENTS

1. If a Jira key is given, read it via the Atlassian MCP (steps to reproduce, expected vs actual).
2. **Reproduce with a failing test** in the closest test file. Run it; paste the failure.
   No fix before a red test.
3. **Root cause**: locate the faulty logic (check `apps/api/app/services/` first). Explain the
   cause in one or two sentences, including *why* existing tests missed it.
4. **Fix** minimally. Add edge-case tests around the boundary (off-by-one, empty, max).
5. `make lint test` must be green. Never weaken an existing assertion.
6. Commit `<KEY>: fix <summary>`; open PR; comment root cause + fix on the Jira issue and
   transition it to *In Review*.

Output a short bug report: root cause, fix, tests, blast radius, follow-ups.

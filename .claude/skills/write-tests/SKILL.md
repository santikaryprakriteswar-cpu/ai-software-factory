---
name: write-tests
description: Raise test coverage for a module or file with meaningful behavior tests. Use when asked to add tests or improve coverage.
argument-hint: "<path or module>"
---
# Write tests

Target: $ARGUMENTS

1. Measure first: `cd apps/api && .venv/bin/pytest --cov=app --cov-report=term-missing` or
   `cd apps/web && npx vitest run --coverage`. Note uncovered lines for the target.
2. List behaviors (happy path, validation errors, boundaries, not-found, conflicts, auth).
3. Write tests that assert **behavior**, not implementation. API: use the `client` fixture.
   Web: Testing Library queries by role/label; mock `fetch`.
4. If a test exposes a real bug, stop and report it (suggest `/fix-bug`) — don't encode the bug.
5. Re-run coverage; report before/after % for the target.

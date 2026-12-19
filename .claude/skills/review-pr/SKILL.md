---
name: review-pr
description: Senior-level code review of the current branch or a PR number against CLAUDE.md standards. Use before opening or merging a PR.
argument-hint: "[PR number]"
---
# Review a PR

Scope: `$ARGUMENTS` (if empty, review `git diff origin/main...HEAD`; else `gh pr diff $ARGUMENTS`).

Delegate the deep pass to the **code-reviewer** subagent, then summarize.

Check, in priority order:
1. **Correctness**: logic errors, boundaries, error handling, race conditions.
2. **Security & privacy**: secrets, injection, authz, real PHI in fixtures/logs.
3. **Tests**: does every behavior change have a test? Would the tests catch a regression?
4. **Contracts**: `schemas.py` and `apps/web/src/api.ts` in sync; migrations needed?
5. **Ops**: logging, metrics labels cardinality, timeouts, rollback plan.
6. **Readability**: naming, dead code, comments explaining *why*.

Output: verdict (Approve / Request changes), then findings as
`severity · file:line · issue · suggested fix`. Max 10 findings; no style nits ruff/eslint catch.

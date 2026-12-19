---
name: sustaining-sweep
description: Weekly sustaining-engineering sweep: dependencies, security, flaky tests, TODOs and tech debt, filed as one prioritized issue. Runs on a schedule in CI.
---
# Weekly sustaining sweep

1. **Dependencies**: outdated + known-vulnerable packages (pip-audit / npm audit if available).
2. **Test health**: slowest tests, skipped tests, coverage of `apps/api/app` vs last week.
3. **Code health**: TODO/FIXME/HACK comments, functions > 60 lines, duplicated logic, dead code.
4. **Ops hygiene**: alerts without runbooks, runbooks referencing missing endpoints.
5. Prioritize with **impact × effort** (P1 security/correctness, P2 reliability, P3 hygiene).
6. Open one GitHub issue titled `Sustaining sweep YYYY-MM-DD` with a checklist; for P3
   patch-level dependency bumps that pass tests, open a PR directly.

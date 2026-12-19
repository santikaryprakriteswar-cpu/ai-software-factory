---
name: dependency-upgrade
description: Upgrade Python or npm dependencies safely, with changelog review and tests. Use for Dependabot PRs or version bumps.
argument-hint: "[package or 'all-patch']"
---
# Dependency upgrade (sustaining)

Target: $ARGUMENTS

1. Inventory: `pip list --outdated` (apps/api venv) and `npm outdated` (apps/web).
2. Group: patch (safe batch) · minor (review) · major (one PR each).
3. For each minor/major, read the changelog / release notes for breaking changes and
   deprecations relevant to how *this* repo uses the package (grep usages).
4. Upgrade, then `make lint test` and `docker compose build`.
5. Fix deprecation warnings surfaced by the test run.
6. One PR per group; body lists versions, breaking changes checked, risk, rollback.

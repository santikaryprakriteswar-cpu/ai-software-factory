---
name: ci-triage
description: Diagnose a failing CI run from its logs and propose or apply the fix. Use when GitHub Actions is red.
argument-hint: "[run-id or PR number]"
---
# CI failure triage

Target: $ARGUMENTS (if empty: `gh run list --limit 5` and pick the latest failure on this branch).

1. `gh run view <id> --log-failed` — find the **first** failing step; ignore cascade failures.
2. Classify: test failure · lint/type · dependency/install · infra/flaky · config/secret.
3. Reproduce locally with the same command from `.github/workflows/ci.yml`.
4. Root cause in one sentence, with the exact log line as evidence.
5. If the fix is in code/tests and low-risk, apply it and run `make lint test`. If it is infra,
   flaky, or needs secrets, propose the fix instead.
6. When running in GitHub Actions, post the diagnosis as a PR comment (`gh pr comment`).

Format: **Cause** · **Evidence** · **Fix** · **Prevention** (e.g. add a test / pin a version).

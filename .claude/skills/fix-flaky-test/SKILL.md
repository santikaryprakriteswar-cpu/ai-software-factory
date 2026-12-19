---
name: fix-flaky-test
description: Find and fix the root cause of a flaky or intermittently failing test. Use when CI fails randomly.
argument-hint: "<test id>"
---
# Fix a flaky test

Test: $ARGUMENTS

1. Reproduce: run it in a loop (`pytest -x --count` not installed → use a shell loop 20×, or
   `npx vitest run --sequence.shuffle`). Record failure rate.
2. Classify the cause: time/date dependence · ordering/shared state · async timing ·
   randomness · network · test pollution from global settings (see `get_settings()` mutations).
3. Fix the cause (inject clock, isolate state, await properly, seed RNG) — never add sleeps or
   retries to hide it.
4. Prove it: 50 consecutive passes. Report cause, fix and loop result.

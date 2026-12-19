---
name: log-analyze
description: Analyze recent logs for errors, latency regressions and anomalies and explain the likely cause. Use when asked what the logs say.
argument-hint: "[window like 15m or 1h]"
---
# Log analysis

Window: $ARGUMENTS (default 15m; convert to seconds).

1. `analyze_logs` (devpulse MCP) for clusters, slow routes and the deterministic hypothesis.
2. Drill in with `search_logs` (by route, status, request id) to confirm or reject it.
3. Compare against SLOs in `docs/sre/SLOS.md`.
4. Map the hot route to code (`apps/api/app/routers/...`) and recent commits touching it.

Output: **What's happening** (1-2 lines) · **Evidence** (counts, p95, sample request ids) ·
**Likely cause** · **Next step** (fix, runbook, or `/incident-triage`).

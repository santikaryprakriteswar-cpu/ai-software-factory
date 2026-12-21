# Runbook: high error rate / error-budget burn

**Alert:** `EngineeringPulseHighErrorBudgetBurn` · **Severity:** page · **Owner:** on-call

## 1. Confirm (2 min)
- Operations screen or `curl -s localhost:8000/ops/summary | jq '.error_rate,.slo'`
- In Claude Code: `/incident-triage error budget burn alert`

## 2. Scope
- Which routes? `/ops/summary` → `routes[]` with `errors > 0`.
- Since when? Log Analyzer, 1h window, level = error.
- Recent change? `git log --since="3 hours ago" --oneline` and DevOps screen pipelines.

## 3. Common causes → mitigation
| Signal | Likely cause | Mitigation |
|---|---|---|
| detail = `injected fault (chaos drill)` | chaos drill left on | `POST /ops/chaos {"enabled":false}` |
| errors began right after a deploy | regression | roll back to previous image/tag |
| `OperationalError` / connection errors | database unavailable or pool exhausted | check `db` container health, restart API, raise pool size |
| one route only, `TypeError`/`KeyError` | code bug on an edge case | feature-flag or hotfix via `/fix-bug` |

## 4. Verify & close
- Error rate back under 0.5% for 10 min; burn rate < 1.
- Resolve the incident (`resolve_incident`) so recovery time is recorded.
- `/postmortem` within 2 business days for SEV1/SEV2.

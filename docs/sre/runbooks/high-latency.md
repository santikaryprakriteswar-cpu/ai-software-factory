# Runbook: p95 latency above SLO

**Alert:** `EngineeringPulseLatencySLOBreach` · **Severity:** ticket

1. Identify routes: Operations screen → Routes table (p95 in red), or `/log-analyze 30m`.
2. Is it global (every route slow → infra, DB, chaos latency) or one route (query/code)?
3. Check chaos state: `/ops/summary` → `chaos.latency_ms`.
4. For a single route: look for N+1 queries or missing indexes in `apps/api/app/routers/<route>.py`.
   Ask Claude: *"Profile GET /telehealth/appointments and its DB queries; propose a fix with a test."*
5. Mitigate (cache, index, pagination), deploy, confirm p95 < 500 ms for 30 min.

# Service level objectives: EngineeringPulse API

| SLI | Definition | SLO (28-day) | Error budget |
|---|---|---|---|
| Availability | non-5xx responses ÷ all responses (excluding /health, /ready, /metrics, /ops) | 99.5% | 0.5% ≈ 3h 22m / 28 d |
| Latency | p95 request duration per route | < 500 ms | — |

**Measurement:** Prometheus (`devpulse_http_requests_total`,
`devpulse_http_request_duration_seconds`), plus the in-app Operations screen for the
5-minute view.

**Alerts** (`infra/prometheus/alerts.yml`):
- `EngineeringPulseHighErrorBudgetBurn`: 5-min error ratio > 14.4 × budget for 2 min → **page**
  (budget gone in ~2 days at this rate). Runbook: `runbooks/high-error-rate.md`.
- `EngineeringPulseLatencySLOBreach`: p95 > 500 ms for 5 min → **ticket**. Runbook:
  `runbooks/high-latency.md`.

**Policy:** if the 28-day budget is exhausted, feature deploys pause and the sprint
prioritizes reliability work until the burn rate is < 1.

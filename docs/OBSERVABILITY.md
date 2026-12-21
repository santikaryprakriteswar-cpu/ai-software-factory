# Observability and uptime

Screens: **Software factory → Uptime** (`#/uptime`) and **Observability** (`#/observability`).
APIs: `GET /uptime?range`, `GET /observability`, `GET /observability/traces/{trace_id}`.

## The stack
| Layer | Tool | In this repo | On Azure (Cytel) |
|---|---|---|---|
| Instrumentation | **OpenTelemetry** SDK | `apps/api/app/telemetry.py`: FastAPI requests, SQL statements, httpx calls, agent runs (one trace per run, one span per model call and MCP tool call, GenAI semantic conventions) | same code |
| Traces backend | **Jaeger** (OTLP) | `docker compose --profile observability up -d`, `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318` | **Azure Monitor / Application Insights**: set `APPLICATIONINSIGHTS_CONNECTION_STRING` |
| Metrics | **Prometheus** | `/metrics` (RED metrics + `devpulse_agent_*` tokens, cost, tool calls, runs), `infra/prometheus/` scrape + SLO burn-rate alerts | Azure Monitor managed service for Prometheus (same scrape config and rules) |
| Dashboards | **Grafana** | `infra/grafana/` provisions Prometheus + Jaeger data sources and the *EngineeringPulse: API SLOs and AI agents* dashboard | Azure Managed Grafana (import the same JSON) |
| In-app | Observability tab | stack status (checked live), recent traces with a span waterfall, golden signals, telemetry coverage, time to detect | same |

Because everything is OpenTelemetry, changing backend is configuration, not code: both
exporters can run at once.

## What the Observability tab shows
- **The stack**: each component and whether it is reachable now.
- **Recent traces**: from an in-memory buffer of the last 5,000 spans. Click a trace for the
  waterfall: HTTP request → SQL statements; or agent run → model calls (orange) and MCP tool
  calls (green). Errors are red.
- **Golden signals by route**: last 15 minutes from the structured request log.
- **Detection got faster as coverage grew**: median deploy → incident opened, by month, and the
  share of services with tracing.
- **Telemetry coverage by service**: logs, metrics, traces, SLO, alerts, runbook. The
  EngineeringPulse API row is verified from the repository on every load; other services come
  from `[observability] services` (**[est]**, METRICS_CONFIG row 32).

## What the Uptime tab shows
- Availability per service against its SLO (99.9% customer-facing, 99.5% internal; **[est]**).
- Error budget used, incidents, time to detect, time to restore, time between failures.
- User-impact minutes by month against what the SLO allows.
- Live probes of the health URLs in `[uptime] probes`, run from the API when the page loads.
- Availability = 1 − user-impact minutes ÷ minutes in the period; user-impact minutes = time
  an incident was open × the share of users its severity affects (`[uptime] impact`, **[est]**).
  In production incidents arrive from PagerDuty / Opsgenie; history follows the storyline.

## Talk track (60 seconds)
"Every request, query and agent step is an OpenTelemetry trace, so when an agent run is slow I
can see whether it was the model, a tool or the database. Prometheus and Grafana carry the SLOs
and burn-rate alerts. Since we rolled tracing across services, time to detect a bad deploy went
from about 50 minutes to 5, and customer-facing availability is back above 99.9%. On Azure it's
the same code: one setting sends the traces to Application Insights."

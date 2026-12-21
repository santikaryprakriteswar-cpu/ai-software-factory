---
name: incident-triage
description: Run first-response SRE triage on a live incident using EngineeringPulse metrics and logs. Use when something is down, slow or erroring.
argument-hint: "<symptom>"
---
# Incident triage (SRE first response)

Symptom: $ARGUMENTS

Use the **devpulse** MCP tools (start the API with `make api` / `make up` if unreachable).

1. **Assess impact** — `service_health`: availability vs 99.5% SLO, p95 vs 500 ms, burn rate,
   which routes. Declare severity: SEV1 (>5% errors or core flow down), SEV2 (SLO breach),
   SEV3 (degraded, within SLO).
2. **Open the incident** — `open_incident` (link a deployment_id if a recent deploy is suspected;
   check `pipeline_status` / `git log --since=2.hours`).
3. **Evidence** — `analyze_logs` then `search_logs min_status=500`; correlate by route and time.
   Check `/ops/summary` chaos state (drills are a known cause in demo envs).
4. **Hypotheses** — top 3, each with evidence for/against and a 1-command check.
5. **Mitigate first** — rollback, disable chaos (`POST /ops/chaos {"enabled":false}`), scale,
   feature-flag. Ask before any production-affecting action.
6. **Verify recovery** with `service_health`; then `resolve_incident`.
7. Hand off: timeline (UTC), actions taken, open questions → suggest `/postmortem`.

Follow the matching runbook in `docs/sre/runbooks/`.

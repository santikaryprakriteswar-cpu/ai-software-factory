---
name: postmortem
description: Write a blameless postmortem from incident data, logs and git history. Use after an incident is resolved.
argument-hint: "<incident id or summary>"
---
# Blameless postmortem

Incident: $ARGUMENTS

Gather: EngineeringPulse `service_health`/`analyze_logs`, incident open/resolve times, `git log` and
deploys in the window, the triage conversation if available.

Write `docs/sre/postmortems/YYYY-MM-DD-<slug>.md` from `docs/sre/postmortems/TEMPLATE.md`:
summary · impact (users, duration, error-budget consumed) · timeline (UTC) · root cause
(5 whys) · what went well / poorly · action items (owner, Jira ticket, due date).

Rules: blameless language (systems, not people); every action item is specific and testable.
Offer to create the action items as Jira tickets via the Atlassian MCP.

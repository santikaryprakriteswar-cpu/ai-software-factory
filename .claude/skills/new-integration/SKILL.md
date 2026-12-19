---
name: new-integration
description: Scaffold a new partner/customer integration (inbound webhook or outbound API client) with tests and docs. Use when onboarding a customer system.
argument-hint: "<system name> <inbound|outbound>"
---
# New customer integration (onboarding accelerator)

Request: $ARGUMENTS

Model it on `apps/api/app/integrations/jira_webhook.py`.

1. Gather: sample payloads / API docs from the user; auth method; field mapping to our models.
2. Scaffold `apps/api/app/integrations/<name>.py` — signature/secret verification, payload →
   model mapping as a pure function, idempotent upsert by external key.
3. Config via env (`config.py` + `.env.example`), never hard-coded secrets.
4. Tests with recorded sample payloads: create, update, delete, bad signature, malformed.
5. Docs: `docs/integrations/<name>.md` (setup steps for the customer, field map, retries).
6. Jira: label the ticket `onboarding` so onboarding cycle time is tracked.

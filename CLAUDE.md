# DevPulse — guide for Claude

DevPulse is a demo platform showing AI-assisted engineering end to end. It has three
product domains, plus DevOps, SRE and business-value tooling around them.

## Layout
- `apps/api` — FastAPI + SQLAlchemy 2 (Python 3.11+). Domains: `routers/telehealth.py`,
  `routers/trials.py`, `routers/tasks.py`. Business rules live in `services/`.
  Ops / SRE / value: `app/ops/` (log buffer, analyzer, DORA, outcomes, GitHub pipelines).
  Jira inbound webhook: `app/integrations/jira_webhook.py`.
- `apps/web` — React 19 + TypeScript + Vite. Screens in `src/pages/`, typed client `src/api.ts`.
- `mcp-server/devpulse_server.py` — custom MCP server exposing ops data to Claude.
- `scripts/jira` — seed tickets, PR→Jira sync. `scripts/metrics` — GitHub productivity report.
- `infra/` — Prometheus config + SLO alert rules. `docs/` — playbook, runbooks, SLOs, ADRs.

## Commands (run from repo root)
- Setup (any OS): `cd apps/api && python -m venv .venv` then `pip install -r requirements.txt` (the only dependency list). Windows: docs/WINDOWS_SETUP.md
- Shortcuts on macOS/Linux: `make setup` · API: `make api` (:8000) · Web: `make web` (:5173)
- Tests: `make test` · Lint/types: `make lint` · Format: `make fmt`
- Single API test: `cd apps/api && .venv/bin/pytest tests/test_tasks.py -k name`
- Single web test: `cd apps/web && npx vitest run src/__tests__/TasksPage.test.tsx`
- Full stack: `make up` · Incident drill: `make chaos` / `make calm` · Load: `make traffic`

## Engineering rules
- **Test first for bugs**: write a failing test that reproduces the bug, then fix, then show
  the test passing. Never "fix" by loosening an assertion.
- Every behavior change ships with tests. API: pytest via the `client` fixture (in-memory
  SQLite). Web: Vitest + Testing Library; mock `fetch`, never hit the network.
- Keep business rules in `services/` (pure functions), not in routers.
- API changes: update `schemas.py` and `apps/web/src/api.ts` types together.
- Python: ruff (line length 100), type hints everywhere, `mypy app` must pass.
- TypeScript: strict mode, no `any`, accessible markup (labels, roles) so tests can query by role.
- Small PRs. Branch name and PR title must contain the Jira key, e.g. `DP-12-fix-pagination`.
- Commit style: `DP-12: fix task list pagination offset` (imperative, Jira key first).

## Data & safety
- All patient / subject data is **synthetic**. Never add real PHI, names or MRNs to code,
  tests, fixtures, logs or prompts.
- Never commit secrets. Config comes from env vars (`apps/api/app/config.py`, `.env.example`).
- Chaos controls (`/ops/chaos`) are for demos only and are refused when ENVIRONMENT=production.
- Don't edit `.env`, lockfiles by hand, or `.github/workflows/*` without being asked.

## Jira
- Project key: `DP` (override with `JIRA_PROJECT_KEY`). Use the Atlassian MCP server to read
  the ticket before starting work, and to comment/transition when done.
- Labels drive business KPIs: `onboarding` (customer onboarding work), `ai-assisted`.

## Definition of done
`make lint test` green → PR opened with template filled → Jira ticket linked and moved to
In Review → CI green → Claude review addressed.

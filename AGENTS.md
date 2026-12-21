# EngineeringPulse — guide for coding agents (Claude Code, Codex, any AGENTS.md tool)

One file of rules for every coding agent in this repo. Claude Code loads it through
`CLAUDE.md` (`@AGENTS.md`); Codex reads it directly. Change the rules here, not in copies.

EngineeringPulse is the engineering intelligence platform for Cirventis (B2B medical-order
Marketplace, Cirventis Doctor) and HelixVM (B2C virtual care): AI-assisted engineering end to
end, measured in business terms, plus a LangGraph agent factory.

## Layout
- `apps/api` — FastAPI + SQLAlchemy 2 (Python 3.11+). Domains: `routers/telehealth.py`
  (visits, treatment eligibility), `routers/tasks.py`. Business rules live in `services/`.
  Ops / SRE / value: `app/ops/` (log buffer, analyzer, DORA, delivery, AI value, pipelines).
  Business KPIs: `app/insights/` (reads `config/business_metrics.toml`, the one metrics file).
  Agent factory: `app/agents/` (LangGraph graph, missions, MCP runner, tracing).
  Jira inbound webhook: `app/integrations/jira_webhook.py`.
- `apps/web` — React 19 + TypeScript + Vite. Screens in `src/pages/`, typed client `src/api.ts`.
- `mcp-server/devpulse_server.py` — custom MCP server exposing ops data to Claude.
- `scripts/jira` — seed tickets, PR→Jira sync. `scripts/metrics` — GitHub productivity report.
- `infra/` — Prometheus config + SLO alert rules. `docs/` — playbook, runbooks, SLOs, ADRs.

## Commands (run from repo root)
- Setup (any OS): `cd apps/api && python -m venv .venv` then `pip install -r requirements.txt` (the only dependency list). Windows: docs/WINDOWS_SETUP.md
- Shortcuts on macOS/Linux: `make setup` · API: `make api` (:8000) · Web: `make web` (:5173)
- Tests: `make test` · Lint/types: `make lint` · Format: `make fmt`
- Windows (PowerShell, no make): API tests `cd apps/api; .venv\Scripts\pytest -q`, lint
  `.venv\Scripts\ruff check .; .venv\Scripts\ruff format --check .; .venv\Scripts\mypy app`,
  web `cd apps/web; npm test; npm run lint; npm run typecheck`.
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
- Small PRs. Branch name and PR title must contain the Jira key, e.g. `HVM-1412-fix-back-to-back`
  (the prefix is your `JIRA_PROJECT_KEY`: DP, HVM, ASF, ... are all valid).
- Commit style: `HVM-1412: allow back-to-back visits` (imperative, Jira key first, any project key).
- Metrics: never hard-code a business or productivity number in code; add it to
  `config/business_metrics.toml` with a source tag and list it in docs/METRICS_CONFIG.md.
- AI-assisted PRs: tick "AI assistance" in the PR template and name the tool (Claude Code,
  Codex or the EngineeringPulse software factory), so EngineeringPulse can compare tools on the same DORA and rework metrics.
- Golden eval datasets (`evals/datasets`) are frozen snapshots: a case that quotes code quotes it
  as it was (`evals/snapshots/<case>/`). Fixing a demo bug never means editing a golden case.
- Agents: specialists get least-privilege MCP tools (`app/agents/missions.py`) and never
  edit files; tests use `llm.MODEL_OVERRIDE` and `runner.TOOLS_OVERRIDE`, never the network.

## Data & safety
- All patient data is **synthetic**. Never add real PHI, names or MRNs to code,
  tests, fixtures, logs or prompts.
- Never commit secrets. Config comes from env vars (`apps/api/app/config.py`, `.env.example`).
- Chaos controls (`/ops/chaos`) are for demos only and are refused when ENVIRONMENT=production.
- Don't edit `.env`, lockfiles by hand, or `.github/workflows/*` without being asked.

## Jira
- Project key: whatever `JIRA_PROJECT_KEY` says (`DP` in the sample backlog, `HVM` or `ASF` on real
  sites). Any key from that project is valid in branches, PR titles, commits and test docstrings. Read the ticket before starting work (Atlassian MCP
  server, or the Jira extension in VS Code), and comment/transition it when done.
- Labels drive business KPIs: `onboarding` (customer onboarding work), `ai-assisted`.

## Definition of done
`make lint test` green → PR opened with template filled → Jira ticket linked and moved to
In Review → CI green → Claude review addressed.

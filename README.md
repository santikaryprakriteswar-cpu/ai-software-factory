# DevPulse: AI-assisted engineering, measured

DevPulse is a working reference platform that shows **how Claude Code raises engineering
productivity and how to prove it in business terms**. It covers feature work, bug fixing,
testing, code review, DevOps, SRE/incident response, sustaining engineering and Jira, and it
measures the result with **DORA metrics** and **business outcomes** (onboarding time, delivery
speed, cost per item, bug turnaround).

| Screen | What it proves |
|---|---|
| **Business Value** | Before-vs-after-AI outcomes: onboarding time, features/week, cost per delivered item, bug turnaround. ROI from Claude usage. DORA tier movement. |
| **DevOps** | DORA five keys with 2024 Elite/High/Medium/Low tiers + live GitHub Actions pipelines |
| **Operations** | Live SLOs (99.5% availability, p95 < 500 ms), error-budget burn, one-click incident drill |
| **Log Analyzer** | Filter/search structured logs, automatic error clustering, and a Claude incident read-out |
| Tasks · Telehealth · Trials | The product: three domains the engineers build, fix and ship during the demo |

## What's inside

```
apps/api        FastAPI + SQLAlchemy · domains, Jira webhook, ops/DORA/value engine, Prometheus
apps/web        React 19 + TypeScript + Vite · 7 screens · Vitest
mcp-server/     Custom MCP server: Claude queries live health, logs, DORA, outcomes, incidents
.claude/        14 skills · 4 subagents · hooks (usage capture, file protection, auto-format)
CLAUDE.md       Project memory: architecture, commands, rules, definition of done
.mcp.json       devpulse (custom) + Atlassian (Jira) + GitHub MCP servers
.github/        CI · Claude @mentions · Claude PR review · CI failure triage · weekly
                sustaining sweep · Jira sync · engineering metrics · Dependabot
infra/          Prometheus scrape config + SLO burn-rate alerts
scripts/        Jira backlog seeding + PR sync · GitHub productivity report · demo data/traffic
docs/           Executive brief · demo playbook · setup · SLOs · runbooks · postmortem template
```

## Quick start (10 minutes)

**On Windows?** Follow **[docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md)**: numbered PowerShell
steps, no `make` needed.

All Python dependencies are in one file, **`apps/api/requirements.txt`**.

macOS / Linux, step by step:

```bash
git clone https://github.com/<you>/devpulse && cd devpulse
cp .env.example .env                          # optional; the local demo works with defaults

# 1. Python venv + dependencies (terminal 1)
cd apps/api
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. Run the API (terminal 1, stays running) -> http://localhost:8000/docs
uvicorn app.main:app --reload --port 8000

# 3. Run the web app (terminal 2, stays running) -> http://localhost:5173
cd apps/web && npm ci && npm run dev

# 4. Demo data + live traffic (terminal 3, from the repo root)
source apps/api/.venv/bin/activate
python scripts/demo/seed_demo.py
python scripts/demo/traffic.py --seconds 120 --rps 5
```

The `Makefile` wraps these same commands (`make setup`, `make api`, `make web`, `make seed`)
if you prefer shortcuts; it is optional.

Then open the folder in **VS Code**, install the recommended extensions (Claude Code is
first), click the Claude icon, and run `/mcp` to connect Atlassian. Full guide:
[docs/SETUP.md](docs/SETUP.md).

Full stack with Postgres + Prometheus: `make up` (web on :8080, Prometheus on :9090).

## Demo

- **[docs/EXECUTIVE_BRIEF.md](docs/EXECUTIVE_BRIEF.md)**: the value-creation story for
  leadership/investors, KPI definitions and measurement method.
- **[docs/DEMO_PLAYBOOK.md](docs/DEMO_PLAYBOOK.md)**: 12 scripted use cases with the exact
  prompts, what to point at, and the business metric each one moves.
- **[docs/BEDROCK.md](docs/BEDROCK.md)**: running the whole agent lifecycle on Amazon Bedrock
  (Claude Code in VS Code, CI agents via OIDC, in-app agents, AgentCore Runtime, governance).

## Quality gates

`make lint test`: ruff, mypy, pytest (API) · ESLint, tsc strict, Vitest (web). CI also builds
both containers and smoke-tests the stack.

> All patient and subject data in this repo is synthetic. "Sample data" on the Business Value
> screen is an illustrative profile and is labeled as such in the UI. Connect Jira, CI deploy
> events and incident tooling to measure your own numbers.

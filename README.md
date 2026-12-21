# EngineeringPulse: engineering intelligence for Cirventis and HelixVM

EngineeringPulse shows **how AI-assisted engineering raises productivity and how to prove it in
business terms**, running across Cirventis (the B2B medical-order Marketplace and the
Cirventis Doctor physician network) and HelixVM (B2C virtual urgent and primary care). It
covers feature work, bug fixing, testing, code review, DevOps, SRE and Jira, measures the
result with **DORA** and the **DX AI Measurement Framework**, connects it to **B2B and B2C
business KPIs**, and runs a **LangGraph multi-agent software factory** with full tracing.

| Screen | What it proves |
|---|---|
| **Business Value** | 12-month J-curve of cumulative AI net value with the training waves on it: learning dip, payback month, run-rate ROI. Utilization → impact → cost (DX framework), value by workflow and team |
| **Investment Mix** | Sustaining existing products vs new products & features: capacity split, the same DORA / velocity / cost scorecard for both, hours AI gave back, SAFe Program Increment predictability and dependencies |
| **Executive Overview** | The value chain from AI adoption to engineering speed to business outcomes, on one page |
| **Marketplace (B2B)** | Claim-ready orders, first-pass approval, referral-to-order time, partner onboarding, by segment and region |
| **HelixVM (B2C)** | Visits, time to treatment, completion, CSAT, repeat patients, by condition, channel, visit type and payer |
| **Provider Network** | Physician throughput, chart prep, SOAP-note readiness, admin load, live visit schedule |
| **Jira to PR** | Software factory: a real Jira story through requirements, architecture, coding, test, reviewer, PR and CI agents to a GitHub pull request. A person signs off the spec and merges the PR; every scenario is traced to a test |
| **Agent Trace** | LangGraph supervisor → developer / QA / DevOps agents → evaluator loop over MCP tools: every model call, MCP call, token and dollar; runs on Anthropic, Bedrock, OpenAI or local Ollama models, with a Model evaluation bake-off |
| **Evaluation** | Six versioned golden datasets (bug localization, release gate, incident triage, story readiness, test gaps, judge calibration), viewable case by case; any model graded with precision, recall, F1, specificity and kappa, every answer traced; leaderboard |
| **AI Governance** | Inventory of every agent, model, MCP tool and Claude Code skill with an accountable owner; controls checked against the repository when the page loads; model registry (approved vs pilot, eval coverage, review dates); audit log of agent runs, tool calls, evaluations and audited actions |
| **Code Flow** | "Faster, but breaking more?": AI adoption against change fail rate, rework and PR size, plus PR flow (cycle time split into coding, waiting for review, review and merge to production; PR size; time to first review) |
| **Release Flow** | Kanban flow for sustaining, the PI release train (12-week PIs, release on demand) for cross-product releases, a promotion pipeline with gates, release readiness, and a GxP validation evidence pack per release (traceability matrix, downloadable report) |
| **Delivery (DORA)** | The four keys month by month against the DORA clusters, plus a *Live from GitHub* panel: the four keys and their tiers computed from the connected repo's Actions runs, PRs and incident issues |
| **AI Tooling** | The AI tooling strategy: Claude Code as the standard, Claude on Bedrock for pipeline agents, Codex in pilot, open-weight models for evaluation, Copilot retired; adoption, cost per tool and value per dollar |
| **Uptime** | Availability per service against its SLO, error budgets, time to detect / restore, live probes of the health endpoints |
| **Observability** | OpenTelemetry traces (requests, SQL, outbound calls, agent steps), Prometheus metrics, Grafana dashboards, Jaeger or Azure Monitor export; telemetry coverage by service |
| **Reliability (SRE)** · **Log Analyzer** | Live SLOs, error-budget burn, incident drill, log clustering and a Claude read-out |
| **Engineering Backlog** | Jira-synced board the engineers and agents work from |

Every filter (time range, region, partner segment, condition, channel, payer, team, value
lens) changes the numbers underneath. Every business and productivity number comes from
**one file, `config/business_metrics.toml`**; [docs/METRICS_CONFIG.md](docs/METRICS_CONFIG.md)
lists which values to replace with actuals and how each is measured.

## What's inside

```
apps/api        FastAPI + SQLAlchemy · domains, insights, DORA/value engine, agent factory, Prometheus
apps/web        React 19 + TypeScript + Vite · 10 screens · Vitest
config/         business_metrics.toml: every number, the 12-month storyline, agent settings
mcp-server/     Custom MCP server (14 tools): health, logs, DORA, delivery, AI value, backlog,
                code search, test runs, eligibility, incidents
.claude/        14 skills · 4 subagents · hooks (usage capture, file protection, auto-format)
CLAUDE.md       Project memory: architecture, commands, rules, definition of done
.mcp.json       devpulse (custom) + Atlassian (Jira) + GitHub MCP servers
.github/        CI · Claude @mentions · Claude PR review · CI failure triage · weekly
                sustaining sweep · Jira sync · engineering metrics · Dependabot
infra/          Prometheus scrape config + SLO burn-rate alerts
scripts/        Jira backlog seeding + PR sync · GitHub productivity report · workspace loader/traffic
docs/           Executive brief · playbook · metrics config · agent factory · setup · SLOs · runbooks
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

# 2. Run the API (terminal 1, stays running) -> http://127.0.0.1:8000/docs
uvicorn app.main:app --reload --port 8000

# 3. Run the web app (terminal 2, stays running) -> http://localhost:5173
cd apps/web && npm ci && npm run dev

# 4. Workspace + 12 months of history + live traffic (terminal 3, from the repo root)
source apps/api/.venv/bin/activate
python scripts/demo/seed_demo.py              # add --agents to run one agent mission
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
- **[docs/DEMO_PLAYBOOK.md](docs/DEMO_PLAYBOOK.md)**: the storyline walk-through plus 12
  scripted use cases with the exact prompts and the business metric each one moves.
- **[docs/METRICS_CONFIG.md](docs/METRICS_CONFIG.md)**: the one metrics file, the values to
  confirm, and how each number is measured.
- **[docs/AGENT_FACTORY.md](docs/AGENT_FACTORY.md)**: the LangGraph multi-agent system,
  its reason → act → evaluate loop, MCP tools and tracing.
- **[docs/OBSERVABILITY.md](docs/OBSERVABILITY.md)**: OpenTelemetry + Prometheus + Grafana,
  Azure Monitor, the Uptime and Observability tabs.
- **[docs/GOVERNANCE.md](docs/GOVERNANCE.md)**: AI governance: owners, controls, model
  registry, audit log and the talk track.
- **[docs/CODE_FLOW.md](docs/CODE_FLOW.md)**: PR flow, the "faster but breaking more?" check,
  definitions and the talk track.
- **[docs/RELEASE_FLOW.md](docs/RELEASE_FLOW.md)**: Kanban vs PI release train, the promotion
  pipeline, the validation evidence pack, and the CDO talk track.
- **[docs/INVESTMENT_MIX.md](docs/INVESTMENT_MIX.md)**: sustaining vs new, where each number
  comes from, SAFe PI rollup, and the Cytel talk track.
- **[docs/EVALUATION.md](docs/EVALUATION.md)**: golden datasets, how answers are scored and
  traced, and which labels to confirm before calling them measured.
- **[docs/BEDROCK.md](docs/BEDROCK.md)**: running the whole agent lifecycle on Amazon Bedrock
  (Claude Code in VS Code, CI agents via OIDC, in-app agents, AgentCore Runtime, governance).

## Quality gates

`make lint test`: ruff, mypy, pytest (API) · ESLint, tsc strict, Vitest (web). CI also builds
both containers and smoke-tests the stack.

> All patient data in this repo is synthetic. Values tagged `[est]` in
> `config/business_metrics.toml` are planning estimates: replace them with actuals before
> presenting them as measured (checklist in docs/METRICS_CONFIG.md).

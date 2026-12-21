# Architecture

```mermaid
flowchart LR
  subgraph Dev["Engineer in VS Code"]
    CC[Claude Code<br/>CLAUDE.md · skills · subagents · hooks]
  end
  subgraph MCP["MCP servers (.mcp.json)"]
    DPM[devpulse MCP<br/>health · logs · DORA · backlog · code · tests]
    ATL[Atlassian MCP<br/>Jira]
    GHM[GitHub MCP]
  end
  subgraph App["EngineeringPulse"]
    WEB[React web<br/>Value · Investment · AI tooling · B2B · B2C · Providers<br/>Agent trace · Evaluation · Governance · DORA · Code flow · Release flow<br/>Uptime · Observability · SRE]
    API[FastAPI<br/>domains · insights · DORA · value]
    AGF[Agent factory<br/>LangGraph supervisor · specialists · evaluator]
    CFG[[config/business_metrics.toml]]
    DB[(Postgres / SQLite)]
    OTEL[OpenTelemetry SDK<br/>requests · SQL · outbound · agent steps]
  end
  subgraph OBS["Observability (docker compose --profile observability)"]
    PROM[Prometheus + SLO alerts]
    GRAF[Grafana dashboards]
    JAEG[Jaeger traces]
    AZM[Azure Monitor / App Insights]
  end
  subgraph CI["GitHub Actions"]
    CIY[CI: lint · test · build · smoke]
    CLR[Claude PR review]
    CLT[Claude CI triage]
    CLS[Weekly sustaining sweep]
    JS[Jira sync]
  end
  JIRA[(Jira Cloud)]

  CC --> DPM --> API
  CC --> ATL --> JIRA
  CC --> GHM
  CC -- hook: skill usage --> API
  WEB --> API --> DB
  API --> AGF -- MCP stdio --> DPM
  AGF -- Claude API / Bedrock --> LLM[(Claude models)]
  CFG --> API
  PROM -- scrape /metrics --> API
  API --> OTEL -- OTLP --> JAEG
  OTEL -- connection string --> AZM
  GRAF --> PROM
  GRAF --> JAEG
  JIRA -- webhook --> API
  CIY -- deploy events --> API
  JS --> JIRA
  API -- Actions runs --> CI
```

**Data flow for the value story:** Jira (work items) + deploy events + incidents + skill-usage
events → `app/ops/dora.py` and `app/ops/value.py` → Business Value / Delivery screens and the
`delivery_metrics` / `ai_value` / `dora_metrics` MCP tools. Business KPIs (Marketplace,
HelixVM, provider network) come from `app/insights/`, driven by
`config/business_metrics.toml` ([METRICS_CONFIG.md](METRICS_CONFIG.md)).

**Agent factory:** `app/agents/` runs a LangGraph supervisor → developer / QA / DevOps →
evaluator loop. Specialists call the devpulse MCP server; every LLM call, MCP call, handoff and
evaluation is stored and shown on the Agent Trace tab ([AGENT_FACTORY.md](AGENT_FACTORY.md)).

**Observability:** `app/telemetry.py` traces every request, SQL statement, outbound call and
agent step with OpenTelemetry (GenAI semantic conventions for model and tool spans) and exports
over OTLP (Jaeger, Grafana Tempo, Datadog...) or to Azure Monitor. `app/observability.py` exposes
Prometheus metrics, including agent tokens, cost and tool calls; Grafana is provisioned from
`infra/grafana/`. See [OBSERVABILITY.md](OBSERVABILITY.md).

**Platform screens:** Uptime (`app/insights/uptime.py`), Observability
(`app/insights/observe.py`), AI Tooling (`app/insights/tooling.py`), Code Flow
(`app/insights/flow.py`), AI Governance (`app/governance.py`).

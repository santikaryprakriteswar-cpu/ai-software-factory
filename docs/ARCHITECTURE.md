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
  subgraph App["DevPulse"]
    WEB[React web<br/>Value · B2B · B2C · Providers · Agent trace · DORA · SRE]
    API[FastAPI<br/>domains · insights · DORA · value]
    AGF[Agent factory<br/>LangGraph supervisor · specialists · evaluator]
    CFG[[config/business_metrics.toml]]
    DB[(Postgres / SQLite)]
    PROM[Prometheus + SLO alerts]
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

# Architecture

```mermaid
flowchart LR
  subgraph Dev["Engineer in VS Code"]
    CC[Claude Code<br/>CLAUDE.md · skills · subagents · hooks]
  end
  subgraph MCP["MCP servers (.mcp.json)"]
    DPM[devpulse MCP<br/>health · logs · DORA · incidents]
    ATL[Atlassian MCP<br/>Jira]
    GHM[GitHub MCP]
  end
  subgraph App["DevPulse"]
    WEB[React web<br/>Value · DevOps · Ops · Logs · domains]
    API[FastAPI<br/>domains · ops · DORA · value]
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
  PROM -- scrape /metrics --> API
  JIRA -- webhook --> API
  CIY -- deploy events --> API
  JS --> JIRA
  API -- Actions runs --> CI
```

**Data flow for the value story:** Jira (work items) + deploy events + incidents + skill-usage
events → `app/ops/dora.py` and `app/ops/value.py` → Business Value / DevOps screens and the
`business_outcomes` / `dora_metrics` MCP tools.

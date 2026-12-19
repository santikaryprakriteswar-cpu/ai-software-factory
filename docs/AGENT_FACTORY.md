# The AI software factory (Agent Trace tab)

A multi-agent system built with **LangGraph** and **LangChain** that does engineering
productivity, DevOps and QA work against the live platform, through the **DevPulse MCP
server**, and records every step so it can be audited and costed.

## The graph

```
            ┌──────────────── goal not met: reason again with the evaluator's feedback ───────────────┐
            ▼                                                                                          │
START → Supervisor ──(LangGraph Send, in parallel)──► Developer ─┐                                     │
        (reason: plan                                 QA ─────────┼──► Evaluator ── goal met or ─► Report → END
         + delegate)                                  DevOps ────┘     (eval: LLM-as-judge   budget spent
                                                         │              against the rubric)
                                                         ▼
                                              DevPulse MCP server (stdio, 14 tools)
                                              live API · logs · DORA · backlog · code · tests
```

| Step | Agent | Model (default) | What it does |
|---|---|---|---|
| Reason | Supervisor | claude-opus-5-5, effort high | Reads the goal, the rubric and all earlier work; returns a structured plan with 1 to 3 assignments |
| Act | Developer, QA, DevOps | claude-sonnet-5-5, effort medium | ReAct loop over MCP tools (up to `max_tool_steps` calls), then a report with evidence |
| Eval | Evaluator | claude-sonnet-5-5, effort high | Scores each rubric criterion 0 to 1 from the evidence only; goal met when every criterion holds and the average ≥ `eval_threshold` |
| Loop | | | Not met → back to the supervisor with the feedback, up to `max_iterations` cycles |
| Report | Supervisor | | Final answer for the engineering leader, with evidence and next steps |

Code: `apps/api/app/agents/` (`graph.py` the graph, `missions.py` goals and rubrics,
`runner.py` MCP session and background run, `tracing.py` spans and cost, `router.py` API).

## Least privilege

Each specialist only gets the MCP tools its role needs (`AGENT_TOOLS` in `missions.py`).
A call to any other tool is refused and recorded as an error span. Agents **cannot edit
files or merge**: they read code, run the test suite and propose patches as diffs for a
human to review. `read_source` refuses `.env`, `.git`, `node_modules` and `.venv`.

| Agent | MCP tools |
|---|---|
| Developer | list_backlog, read_source, search_code, run_tests, ai_value, delivery_metrics |
| QA | run_tests, read_source, search_code, list_backlog, treatment_eligibility |
| DevOps | service_health, search_logs, analyze_logs, dora_metrics, delivery_metrics, pipeline_status, list_backlog, ai_value, run_tests |

## Missions

| Mission | Area | Agents |
|---|---|---|
| Fix: back-to-back HelixVM visits rejected | Engineering productivity | Developer, QA |
| Release readiness: go / no-go for HelixVM web | DevOps | DevOps, QA |
| Incident triage: API error rate and latency | DevOps | DevOps |
| QA automation: close test gaps in business rules | QA automation | QA, Developer |
| Engineering productivity brief for the CDO | Engineering productivity | DevOps, Developer |

Each mission has a rubric of 5 criteria the evaluator scores. Add a mission by adding a
`Mission(...)` to `missions.py`.

Tip for a live demo: start an incident drill on the Reliability tab first, then run
*Incident triage*: the DevOps agent finds the injected 503s through the MCP log tools.

## What is traced

Every run is stored (`agent_runs`, `agent_spans` tables) with one span per:

- **LLM call**: agent, model, input/output tokens, cache-read tokens, cost, latency, the
  tail of the prompt, the output and any tool calls it asked for (LangChain callback).
- **MCP tool call**: tool, arguments, result, duration, ok or error.
- **Handoff**: supervisor → specialist task, specialist → supervisor report, evaluator →
  supervisor verdict.
- **Evaluation**: per-criterion scores and reasons, average, pass or retry, feedback.

Cost = tokens × `[agents] prices` in `config/business_metrics.toml`. API:
`GET /agents/missions`, `GET /agents/providers`, `POST /agents/runs {"mission": "...", "provider": "bedrock", "model": "mix"}`, `GET /agents/compare`, `GET /agents/runs`,
`GET /agents/runs/{id}` (with spans and the communication graph), `GET /agents/stats`.

## Running it

- Pick **Provider** (Anthropic API or Amazon Bedrock) and **Model** (recommended mix, or one
  model for every agent) above the mission cards; the choice applies to that run and is
  recorded on it.
- Anthropic API: `ANTHROPIC_API_KEY` in `.env` at the repo root, restart the API.
- Amazon Bedrock: AWS credentials (IAM role, `AWS_PROFILE`, or keys in `.env` for a local
  demo) and `AWS_REGION`. Models run through cross-region inference profiles such as
  `us.anthropic.claude-sonnet-5-5`. See [BEDROCK.md](BEDROCK.md).
- **Provider comparison**: run the same mission on both providers; the panel under the run
  averages time, tokens, cost and evaluator score per provider and model
  (`GET /agents/compare?mission=...`).
- Without a key the tab shows *Agents are offline* and nothing is invented: only real runs
  create history.

## Production path

| Here | In production |
|---|---|
| Background thread in the API | A worker queue (SQS / Celery) or Amazon Bedrock AgentCore Runtime |
| MCP server over stdio | The same server over streamable HTTP behind auth |
| Spans in the app database | OpenTelemetry export to LangSmith, Datadog or CloudWatch |
| Patches proposed in the report | The agent opens a draft PR; humans review and merge |
| Rubric per mission | An offline eval set per mission, run in CI before a prompt or model change ships |

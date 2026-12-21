# The AI software factory (Agent Trace tab)

> The **Jira to PR** screen is the other half: a story taken end to end to a pull request by seven
> agents. See [SOFTWARE_FACTORY.md](SOFTWARE_FACTORY.md).

A multi-agent system built with **LangGraph** and **LangChain** that does engineering
productivity, DevOps and QA work against the live platform, through the **EngineeringPulse MCP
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
                                              EngineeringPulse MCP server (stdio, 14 tools)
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
`GET /agents/missions`, `GET /agents/providers`, `POST /agents/runs {"mission": "...", "provider": "bedrock", "model": "claude-haiku-5-5"}`, `POST /agents/benchmark`, `GET /agents/compare`, `GET /agents/runs`,
`GET /agents/runs/{id}` (with spans and the communication graph), `GET /agents/stats`.

## How the agents are graded

The in-loop evaluator scores one run. The **Evaluation** tab grades each agent role, and the
evaluator itself, against golden datasets with precision, recall, F1 and specificity. See
[EVALUATION.md](EVALUATION.md).

## Running it

- Pick **Provider** and **Model** above the mission cards; the choice applies to that run and
  is recorded on it. Each provider preselects its cheapest current model.

  | Provider | Set up | Models |
  |---|---|---|
  | Anthropic API | `ANTHROPIC_API_KEY` | Claude Haiku 5.5 (default), Sonnet 5.5, Opus 5.5, recommended mix |
  | Amazon Bedrock | AWS credentials + `AWS_REGION` ([BEDROCK.md](BEDROCK.md)) | the Claude models above via `us.anthropic.*`, Llama 4 Maverick, Nova 2 Lite |
  | OpenAI API | `OPENAI_API_KEY` | GPT-6 Luna (default), GPT-6.1 Terra, GPT-6.2 Sol, GPT-6.3 Astra |
  | Ollama (local) | Ollama running, `ollama pull <model>` | whatever you pulled that supports tool calling (Qwen 4, Llama, Gemma, Mistral, gpt-oss, Phi); $0 per token |

- Structured outputs (plan, evaluation, report) use native JSON schema where the model has it;
  otherwise the schema goes into the prompt and the reply is validated, with one retry.
- **Model evaluation** (below the runs): every finished run grouped by provider and model, with
  judge score, goal-met rate, MCP tool-call success, model latency, time, cost per run and cost
  per goal met (`GET /agents/compare[?mission=...]`). **Benchmark on N providers** runs one
  mission on the default model of every provider that is set up
  (`POST /agents/benchmark {"mission": "...", "targets": [{"provider": "openai", "model": "gpt-6-luna"}]}`).
- **Pass rule**: a cycle passes when the average rubric score reaches `eval_threshold` and no
  criterion scores below 0.6 (or the judge says the goal is met). The run then writes its
  final answer and ends; if that write-up call fails, the answer is built from the agents'
  own reports, so a passed run is never lost at the last step.
- **Hard limits** (`[agents]` in `config/business_metrics.toml`): `call_timeout_s` (180 s per
  model call, retried once; 600 s on Ollama), `tool_timeout_s` (330 s per MCP call; the agent sees the error
  and carries on), `max_iterations` (3 cycles), `max_tool_steps` (8 per agent turn) and
  `run_timeout_s` (20 min per run). Every run ends as succeeded, failed, timed_out or cancelled,
  with the reason and the last step. A separate watchdog thread ends a run that stops moving
  (even if its event loop is blocked) and prints where it was stuck: the run thread's Python
  stack and every pending task. Runs left "running" when the API stops are marked failed at
  the next start.
- `run_tests` runs one pytest at a time; agents asking for the same tests within 2 minutes
  share the result.
- **Live progress**: while a run is in progress the screen shows *Now: QA agent calling
  run_tests (MCP)*, the elapsed time and a **Cancel run** button
  (`POST /agents/runs/{id}/cancel`). The API window prints one line per step
  (`agent run 3 cycle 2: tool qa run_tests in 12.4 s`); the screen's 2-second polls are kept
  out of the console.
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

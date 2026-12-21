# AI Governance

Screen: **Software factory → AI Governance** (`#/governance`). API: `GET /governance`,
`GET /governance/audit?kind=agent|tool|eval|system&limit=200`.

## What it shows
1. **Controls**, each checked when the page loads:
   | ID | Control | How it is checked |
   |---|---|---|
   | AG-1 | Mission agents cannot change code or merge | No tool in `AGENT_TOOLS` writes files, pushes, merges or changes records |
   | SF-1 | Software factory: a person signs off the spec and merges the PR | `factory/workspace.py` keeps CI workflows and AGENTS.md read-only and pushes only `factory/` branches; `factory/github.py` has no merge call; review rounds are configured |
   | AG-2 | Agents cannot read secrets | `.env` is in the MCP server's `BLOCKED` list |
   | AG-3 | Every agent run is bounded | `max_iterations`, `call_timeout_s`, `run_timeout_s` set in `[agents]` |
   | AG-4 | Agent work is judged against a rubric | evaluator threshold ≥ 0.7 |
   | CC-1 | Claude Code cannot read or edit `.env` | `.claude/settings.json` deny rule + `protect_files.py` hook |
   | CC-2 | Pushing needs a person | `git push` in `ask`, force push and `rm -rf` in `deny` |
   | CC-3 | Claude Code usage is metered | `record_usage.py` hook is registered |
   | GH-1 | DORA screens read GitHub read-only | `ops/github.py` sends no POST/PUT/PATCH/DELETE (the factory has its own client and token) |
   | MD-1 | Approved models are evaluated | every approved model has a succeeded eval run on record |
   | MD-2 | Models are re-reviewed | no review date older than `review_cycle_days` |
   | OW-1 | Everything has an owner | owners set in `[governance] owners` |
   | DP-1 | No patient data reaches a model | policy, attested by people (shown as "Policy") |

   On a fresh install MD-1 shows **Needs attention** until you run the golden datasets on the
   Evaluation screen for each approved model. That is intended: it shows the control works.
2. **Agents** (the five mission agents and the seven software factory agents): role, owner, what each may do, MCP tools, default model, model and tool calls.
3. **Model registry**: every model in the dropdowns (Anthropic API, Bedrock, OpenAI, Ollama),
   approval status, data it may see, golden-dataset coverage and mean F1 (latest run per
   dataset), agent runs, review due date.
4. **MCP tools**: effect (read / execute / write), scope, which agents hold each tool.
5. **Claude Code skills** with their owner.
6. **Audit log**, newest first: agent runs (start and end), every MCP tool call with its
   arguments, eval runs, and audited actions (history loaded, validation report downloaded,
   agent run cancelled, in the `audit_events` table).

## Honesty
- Inventory comes from code and config; usage, eval coverage and the audit log come from the
  database. Nothing is generated. An environment with no runs shows zeros and an empty log.
- Owners, approvals and review dates in `[governance]` are **[est]** (METRICS_CONFIG.md row 30).
  They are roles until you add names.
- The screenshot `docs/screenshots/16-governance.png` was taken right after loading history,
  before any agent or eval runs.

## Talk track (60 seconds)
"Every AI component in our pipeline has an owner, a scope and a trail. Agents can read and run
tests but can't change code or merge; that's verified from the code, not a slide. Only models
that passed our golden datasets are approved for delivery work, and they're re-reviewed every
90 days. And if an auditor asks what an agent looked at on a given day, it's this log. For a
validated environment like Cytel's, that's the difference between a pilot and something QA
will sign."

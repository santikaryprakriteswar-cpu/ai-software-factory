# Running the agent lifecycle on Amazon Bedrock

DevPulse works with either the Claude API or **Amazon Bedrock**. Moving to Bedrock keeps
inference, billing, IAM, logging and guardrails inside your AWS account. This guide covers every
stage of the agent lifecycle.

| Stage | Today (Claude API) | On Bedrock |
|---|---|---|
| **Build**: engineers in VS Code | Claude Code, claude.ai login | Claude Code with `CLAUDE_CODE_USE_BEDROCK=1` |
| **Automate**: CI agents | `claude-code-action` + `ANTHROPIC_API_KEY` | `claude-code-action` + `use_bedrock: "true"` + GitHub OIDC → IAM role |
| **Run**: in-app agents | Provider dropdown: *Anthropic API* | Provider dropdown: *Amazon Bedrock* (Converse API, cross-region inference profiles) |
| **Operate**: production agents | n/a | Claude Agent SDK on **Amazon Bedrock AgentCore Runtime** |
| **Govern** | Claude Code permissions + hooks | + IAM, Bedrock Guardrails, CloudTrail, inference-profile cost allocation |

## 0. One-time AWS setup
1. Bedrock console → Model catalog → choose an Anthropic model → submit the use-case form
   (once per account; with AWS Organizations, once from the management account).
2. Create an IAM policy with `bedrock:InvokeModel`, `bedrock:InvokeModelWithResponseStream`,
   `bedrock:ListInferenceProfiles`, `bedrock:GetInferenceProfile` (see
   `infra/aws/bedrock-invoke-policy.json`).
3. Recommended: one **application inference profile per workload** (e.g. `devpulse-dev`,
   `devpulse-ci`, `devpulse-runtime`) so cost shows up per lifecycle stage in Cost Explorer.
   That AI cost is what `ai_spend_per_active_engineer_month_usd` in `config/business_metrics.toml` should hold.

## 1. Build: Claude Code in VS Code on Bedrock
Easiest: run `claude` → **3rd-party platform → Amazon Bedrock** (or `/setup-bedrock`). The
wizard detects your AWS profile, checks model access and pins models in `~/.claude/settings.json`.

Team rollout (managed or user settings `env` block):
```json
{
  "env": {
    "CLAUDE_CODE_USE_BEDROCK": "1",
    "AWS_REGION": "us-east-1",
    "AWS_PROFILE": "devpulse-engineers",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "<pinned Opus inference profile ID or ARN>",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "<pinned Sonnet inference profile ID or ARN>"
  },
  "awsAuthRefresh": "aws sso login --profile devpulse-engineers"
}
```
- **Pin models** for a team rollout so upgrades happen on your schedule.
- In the VS Code extension, tick **Disable Login Prompt** (`claudeCode.disableLoginPrompt`).
- Guardrails: add `ANTHROPIC_CUSTOM_HEADERS` with your Bedrock Guardrail id/version.
- Everything in this repo (CLAUDE.md, skills, subagents, hooks, MCP servers) works the same on
  Bedrock. The one difference: Claude Code's WebSearch tool isn't available on Bedrock.

## 2. Automate: GitHub Actions agents on Bedrock
Use `.github/workflows/claude-bedrock.yml.example`: rename it to `.yml` and disable
`claude.yml`.
- AWS: add GitHub OIDC provider (`token.actions.githubusercontent.com`, audience
  `sts.amazonaws.com`) and an IAM role trusted for `repo:<you>/devpulse:*` with the invoke policy.
- Secret: `AWS_ROLE_TO_ASSUME` (role ARN). No long-lived keys.
- The same switch (`use_bedrock: "true"` + `aws-actions/configure-aws-credentials`) applies to
  the review, CI-triage and sustaining workflows.

## 3. Run: in-app agents (Agent Trace factory and Log Analyzer read-out)
Both screens have **Provider** and **Model** dropdowns, chosen per run, so the same mission can
run on the Anthropic API and on Bedrock and be compared side by side (Agent Trace → *Provider
comparison*: time, tokens, cost, evaluator score).

| Model choice | Anthropic API | Amazon Bedrock (Converse) |
|---|---|---|
| Recommended mix | `claude-opus-5-5` supervisor, `claude-sonnet-5-5` agents | `us.anthropic.claude-opus-5-5` + `us.anthropic.claude-sonnet-5-5` |
| Claude Opus 5.5 | `claude-opus-5-5` | `us.anthropic.claude-opus-5-5` |
| Claude Sonnet 5.5 | `claude-sonnet-5-5` | `us.anthropic.claude-sonnet-5-5` |
| Claude Haiku 5.5 | `claude-haiku-5-5` | not listed |

The `us.` prefix is the US cross-region inference profile (set `bedrock_profile` in
`config/business_metrics.toml` to `eu`, `jp`, `au`, `ca` or `global` for other geographies;
see the AWS model cards, e.g. *Claude Sonnet 5.5* in the Bedrock user guide).

```bash
# .env at the repo root
AWS_REGION=us-east-1
# Credentials, in this order of preference: an IAM role (on AWS), AWS_PROFILE (e.g. after
# `aws configure sso`), or for a laptop demo only AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
# (/ AWS_SESSION_TOKEN). Leave them blank to use the AWS CLI's default sign-in.
AWS_PROFILE=
AI_PROVIDER=anthropic          # which provider the dropdowns preselect
```
The API checks for credentials and the inference profile at startup of each screen and greys
Bedrock out with the reason if they are missing (*Check again* re-tests after you sign in).
Code: `apps/api/app/agents/providers.py` (credentials, availability, model IDs),
`app/agents/llm.py` (`ChatBedrockConverse`), `app/ops/analysis.py::_bedrock`.
The IAM policy in `infra/aws/bedrock-invoke-policy.json` covers both (Converse needs
`bedrock:InvokeModel`).

## 4. Operate: production agents on AgentCore Runtime
Graduate a proven workflow (e.g. `/incident-triage`) into a **headless agent**:
- Build it with the **Claude Agent SDK** (the same agent loop and tools as Claude Code), reusing
  this repo's `sre-oncall` subagent prompt and the **devpulse MCP server** as its toolset.
- Deploy to **Amazon Bedrock AgentCore Runtime** (serverless, framework-agnostic, session
  isolation, observability). Trigger it from CloudWatch alarms / the Prometheus
  `DevPulseHighErrorBudgetBurn` alert via EventBridge.
- Expose DevPulse tools to it through **AgentCore Gateway** (or run the MCP server alongside).
- Keep a human approval step for mitigations (same policy as `.claude/settings.json`'s `ask` list).

Suggested lifecycle gates for every agent:
`prototype in Claude Code (skill)` → `CI agent with --max-turns + timeout` →
`eval set (replay past incidents/PRs)` → `AgentCore staging` → `AgentCore prod with alarms,
guardrails, cost budget` → `quarterly review against DORA/value KPIs`.

## 5. Govern & measure
- **Identity**: IAM roles per stage; engineers via IAM Identity Center; CI via OIDC.
- **Audit**: CloudTrail for every Bedrock invocation, plus the DevPulse value-event log of
  which skill ran on which ticket.
- **Safety**: Bedrock Guardrails, model allowlists (`availableModels` +
  `enforceAvailableModels` in managed settings), Claude Code permission rules and hooks.
- **Cost**: application inference profiles + cost allocation tags per stage → monthly AI
  cost on the Business Value screen next to hours saved, so ROI is net of real spend.

References: Claude Code on Amazon Bedrock (code.claude.com/docs/en/amazon-bedrock), Claude
Code GitHub Actions with cloud providers (code.claude.com/docs/en/github-actions-cloud-providers),
Amazon Bedrock AgentCore developer guide (docs.aws.amazon.com/bedrock-agentcore).

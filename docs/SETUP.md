# Setup: VS Code + Claude Code + GitHub + Jira

## 1. Prerequisites
> **Windows:** start with [WINDOWS_SETUP.md](WINDOWS_SETUP.md) to install and run the app, then
> come back here for GitHub, Claude Code and Jira.

- VS Code 1.94+ · Python 3.11+ · Node 22+ · Git · Docker (optional, for `make up`)
- A paid Claude plan (Pro/Max/Team/Enterprise) or a Claude Console account
- GitHub CLI (`gh auth login`) for PR workflows

## 2. Get the code into your GitHub
```bash
unzip devpulse.zip && cd devpulse
git init -b main && git add . && git commit -m "EngineeringPulse initial import"
gh repo create devpulse --private --source . --push
```

## 3. Claude Code in VS Code
1. Open the folder → accept **Install recommended extensions** (or install *Claude Code* by
   Anthropic from the Extensions view).
2. Click the Claude icon (orange starburst) at the top-right of an editor → sign in.
3. Claude automatically loads **CLAUDE.md**, the **skills** in `.claude/skills/` (type `/`
   to see them), the **subagents** in `.claude/agents/`, the **hooks** in
   `.claude/settings.json`, and the MCP servers in **.mcp.json** (approve them when prompted).
4. Type `/mcp` to check server status and authenticate:
   - **atlassian**: browser OAuth to your Jira site. No token in files.
   - **github**: needs `GITHUB_PAT` exported in your shell before starting VS Code
     (`export GITHUB_PAT=...`).
   - **devpulse**: needs the API running (`make api`).

## 4. Jira
1. Create a Jira **Scrum** software project with key `DP` (or set `JIRA_PROJECT_KEY`).
2. Create an API token: https://id.atlassian.com/manage-profile/security/api-tokens
3. Put `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` in `.env` (git-ignored).
4. `make jira-dry` to preview, then `make jira-seed` to create 5 epics and 13 demo issues
   (3 planted bugs, features, onboarding, SRE, sustaining). Keys go to
   `scripts/jira/seeded_keys.json`.
5. **Optional live sync into EngineeringPulse**: Jira → Settings → System → WebHooks → URL
   `https://<public-api-url>/integrations/jira/webhook` (use a tunnel such as ngrok for
   localhost), events *Issue created/updated/deleted*. Set `JIRA_WEBHOOK_SECRET`.

## 5. GitHub repository secrets (Settings → Secrets and variables → Actions)
| Secret | Used by |
|---|---|
| `ANTHROPIC_API_KEY` *or* `CLAUDE_CODE_OAUTH_TOKEN` (run `claude setup-token`) | claude.yml, claude-review.yml, claude-ci-triage.yml, claude-sustaining.yml |
| `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` | jira-sync.yml |

Install the Claude GitHub App (https://github.com/apps/claude) on the repo, or run
`/install-github-app` inside Claude Code to do it all interactively. If you use the OAuth
token, change `anthropic_api_key:` to `claude_code_oauth_token:` in the four Claude workflows.

## 6. Optional API integrations (`.env`)
- `ANTHROPIC_API_KEY` → Claude read-outs on the Log Analyzer screen
- `GITHUB_TOKEN` + `GITHUB_REPOSITORY` → live pipelines on the DevOps screen
- `config/business_metrics.toml` → every business and engineering number, the storyline and the agent settings ([METRICS_CONFIG.md](METRICS_CONFIG.md))
- `ANTHROPIC_API_KEY` → the Log Analyzer read-out and the agent factory ([AGENT_FACTORY.md](AGENT_FACTORY.md))

## 7. Recording real DORA data
- **Deployments**: after each production deploy, call
  `POST /ops/deployments {"version","commit_sha","first_commit_at","deployed_at"}`.
- **Incidents**: `POST /ops/incidents` (or the `open_incident` MCP tool) and
  `POST /ops/incidents/{id}/resolve`. Link `deployment_id` to count a change failure.
- **Work items**: Jira webhook (created/resolved timestamps, Bug vs Story, `onboarding` label).
- **AI usage**: captured automatically by the `UserPromptSubmit` hook whenever a project skill
  runs (skill name, git email, Jira key; never prompt text).

## Troubleshooting
- Skills don't appear → make sure you opened the repo root, not `apps/api`.
- `devpulse` MCP fails → create `apps/api/.venv` and `pip install -r requirements.txt` (it includes the MCP SDK), then start the API. On Windows, also point `.mcp.json` at `apps/api/.venv/Scripts/python.exe` (see WINDOWS_SETUP.md step 8).
- Hook errors → hooks run `python` from PATH (on macOS, if only `python3` exists, change `python` to `python3` in `.claude/settings.json`); they never block prompts if the API is down.

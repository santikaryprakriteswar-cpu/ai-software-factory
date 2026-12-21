# Run EngineeringPulse on Windows, step by step (PowerShell)

No `make` needed. Every command below is typed into **PowerShell**. You will use **three
PowerShell windows** (or three terminals in VS Code: **Terminal → New Terminal**, then pick
*PowerShell* from the dropdown next to the **+**).

All Python packages are listed in one file: **`apps\api\requirements.txt`**. You install them
into a virtual environment called **`.venv`** that lives in `apps\api\.venv`.

---

## Step 1. Install the tools (one time)

| Tool | Version | Where to get it |
|---|---|---|
| Python | 3.11, 3.12 or 3.13 | https://www.python.org/downloads/ (tick **"Add python.exe to PATH"** in the installer) |
| Node.js | 22 or newer (LTS) | https://nodejs.org |
| Git | any | https://git-scm.com/download/win (also needed by Claude Code on Windows) |
| VS Code | 1.94+ | https://code.visualstudio.com |

Check them in a **new** PowerShell window:

```powershell
python --version     # Python 3.11.x / 3.12.x / 3.13.x
node --version       # v22.x or newer
npm --version
git --version
```

> If `python` opens the Microsoft Store instead, turn it off: **Settings → Apps → Advanced app
> settings → App execution aliases**, switch off both *python.exe* and *python3.exe*, then
> open a new PowerShell window.

## Step 2. Allow PowerShell to run the venv activation script (one time)

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

Answer `Y`. This only affects your user account and is needed for `Activate.ps1` in Step 4.

## Step 3. Unzip and open the project

```powershell
cd $HOME\Documents                      # or wherever you keep projects
Expand-Archive .\devpulse.zip -DestinationPath .
cd devpulse
Copy-Item .env.example .env             # optional settings; the demo works with the defaults
```

The rest of this guide calls this folder the **repo root** (`...\devpulse`). The product is
called **EngineeringPulse**; the folder, the database file and a few internal names keep
`devpulse` so earlier setups keep working.

> **Updating from an earlier zip?** Unzip the new one over a fresh folder, or in the old one
> delete `apps\api\devpulse.db` (a clean database) and run
> `pip install -r requirements.txt` again in Step 4: this version adds the OpenTelemetry
> and Azure Monitor packages. Keep your `.env` (copy it across), and compare it with the new
> `.env.example`: it has new, optional `OTEL_*` and `APPLICATIONINSIGHTS_CONNECTION_STRING`
> lines. Then run `seed_demo.py` again (Step 7).

## Step 4. Create the `.venv` and install the Python packages

**PowerShell window 1:**

```powershell
cd apps\api
python -m venv .venv                    # creates apps\api\.venv
.\.venv\Scripts\Activate.ps1            # your prompt now starts with (.venv)
python -m pip install --upgrade pip
pip install -r requirements.txt         # everything EngineeringPulse needs, from one file
```

Check it worked:

```powershell
python -m pytest                        # should end with "passed"
```

> Every time you open a new PowerShell window for the API, run
> `cd <repo root>\apps\api` and `.\.venv\Scripts\Activate.ps1` again first.

## Step 5. Start the API (keep this window open)

Still in **window 1**, inside `apps\api` with `(.venv)` showing:

```powershell
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs in your browser. You should see the API documentation.
It stores data in `apps\api\devpulse.db` (SQLite), so no database install is needed.

## Step 6. Start the web app (keep this window open)

**PowerShell window 2**, from the repo root:

```powershell
cd apps\web
npm ci                                  # first time only: installs from package-lock.json
npm run dev
```

Open http://localhost:5173. This is the EngineeringPulse dashboard.

## Step 7. Load the Cirventis workspace and live traffic

**PowerShell window 3**, from the repo root, with the API from Step 5 still running:

```powershell
.\apps\api\.venv\Scripts\Activate.ps1
python scripts\demo\seed_demo.py                         # physicians, visits, backlog + 12 months of history
python scripts\demo\traffic.py --seconds 120 --rps 5     # 2 minutes of traffic for Reliability / Log Analyzer
```

The seed script prints a progress line for each step with the elapsed time, and finishes in a
few seconds. Example:

```
[  0.0s] Loading the Cirventis workspace into http://127.0.0.1:8000
[  0.0s] Provider network: physicians
[  0.1s] HelixVM: patients and today's visits
[  0.1s] Engineering backlog (Jira)
[  0.2s] 12 months of delivery history: deploys, incidents, Jira items, Claude Code runs
[  0.4s]   359 deploys, 40 incidents, 1114 work items, 2009 skill runs (2026-01-01 to 2026-12-19)
[  0.4s] Done. Open http://127.0.0.1:5173
```

> The scripts talk to the API at **`127.0.0.1`**, not `localhost`. On Windows, `localhost`
> tries IPv6 first and waits about 2 seconds per request before falling back, because the API
> listens on IPv4 only. Keep `127.0.0.1` if you ever set `DEVPULSE_API` yourself.

Refresh http://localhost:5173. Every screen now has data. All business and engineering
numbers come from **`config\business_metrics.toml`**: edit that one file to put in Cirventis
actuals, restart the API (Step 5) and run `seed_demo.py` again. The checklist of values to
replace or confirm is in [METRICS_CONFIG.md](METRICS_CONFIG.md).

## Step 8. Open it in VS Code with Claude Code

1. In window 3: `code .` (or **File → Open Folder…** and pick the repo root, not `apps\api`).
2. Accept **Install recommended extensions** (Claude Code is first).
3. Point VS Code at the venv: **Ctrl+Shift+P → Python: Select Interpreter → Enter interpreter
   path… →** `apps\api\.venv\Scripts\python.exe`.
4. **One edit for the EngineeringPulse MCP server on Windows.** Open `.mcp.json` and change
   ```json
   "command": "apps/api/.venv/bin/python",
   ```
   to
   ```json
   "command": "apps/api/.venv/Scripts/python.exe",
   ```
   (Windows puts venv programs in `Scripts`, macOS/Linux in `bin`.)
5. Click the Claude icon, sign in, then type `/mcp` to check the servers. `devpulse` needs the
   API from Step 5 running.

The VS Code tasks (**Terminal → Run Task…**) also work on Windows without `make`:
*API*, *Web*, *Seed demo data*, *Generate traffic*, *Test all*, *Lint all*, *Incident drill*.

## Step 9. Run the agent factory (Agent Trace tab)

The Agent Trace tab runs a real LangGraph multi-agent system against the live API through the
EngineeringPulse MCP server, and records every model call, MCP call, token and dollar.

1. Your key goes in the **`.env` file at the repo root** (not in `apps\api`):
   ```
   ANTHROPIC_API_KEY=sk-ant-...
   ```
   For Amazon Bedrock as well, do Step 10.
2. Restart the API (window 1: **Ctrl+C**, then the `uvicorn` command from Step 5 again).
3. Open **Agent Trace** in the sidebar, pick **Provider** and **Model** under *Run on*, and
   press **Run mission** on any card. The run appears
   in *Run history* and updates every 1.5 seconds: the agent graph, the evaluation loop, and
   the step-by-step trace. A mission takes about 1 to 4 minutes and typically costs well under
   a dollar; the exact cost is shown on the run.
4. Or from window 3: `python scripts\demo\seed_demo.py --agents` runs one mission and prints
   progress.

If the tab says *Agents are offline*, the API found neither the key nor AWS credentials: check the `.env` location
and restart the API. Settings (model per agent, max cycles, pass threshold) are in the
`[agents]` section of `config\business_metrics.toml`. How it works:
[AGENT_FACTORY.md](AGENT_FACTORY.md).

## Step 10. Add Amazon Bedrock (optional)

You need an AWS account where Claude is enabled in Amazon Bedrock (Bedrock console → *Model
catalog* → *Claude Haiku 5.5*, *Claude Sonnet 5.5* and *Claude Opus 5.5* → open in playground
once; the first use may ask for a short use-case form). For the Meta and Amazon models in the
Bedrock list, open *Llama 4 Maverick 17B* and *Nova 2 Lite* once too. Your IAM user or role needs the permissions in
`infra\aws\bedrock-invoke-policy.json`.

**Pick one way to give the API AWS credentials:**

*A. Keys in `.env` (quickest for a laptop demo).* In the Bedrock-enabled account, create an
access key (IAM → Users → your user → *Security credentials* → *Create access key*), then in
`.env`:
```
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=AKIA...
AWS_SECRET_ACCESS_KEY=...
```
(Temporary keys that start with `ASIA` also need `AWS_SESSION_TOKEN=...`.)

*B. AWS CLI sign-in (closer to how production works).* Install the AWS CLI
(`winget install Amazon.AWSCLI`, then open a new PowerShell window), and either:
```powershell
aws configure sso          # company SSO / IAM Identity Center; name the profile e.g. devpulse
aws sso login --profile devpulse
```
then put `AWS_PROFILE=devpulse` in `.env`; or run `aws configure` (access key, secret,
region `us-east-1`) and leave the AWS lines in `.env` blank.

> Leave `# AWS_PROFILE=` and `# AWS_SESSION_TOKEN=` commented out unless you use them. The API
> treats a blank AWS value as "not set", but other AWS tools may not.

Check the CLI can reach Bedrock (optional):
```powershell
aws bedrock-runtime converse --region us-east-1 --model-id us.anthropic.claude-haiku-5-5 --messages '[{\"role\":\"user\",\"content\":[{\"text\":\"Hello\"}]}]'
```

**Then:** restart the API (window 1), open **Agent Trace**, click **Check again** under the
dropdowns. *Amazon Bedrock* is now selectable. The Log Analyzer has the same dropdowns next to
**Analyze with AI**.

> Keys in `.env` are fine for a demo on your own laptop. In production the API runs with an
> IAM role (or SSO for people), so no long-lived keys exist anywhere. `.env` is git-ignored.

---

## Step 11. Add OpenAI (optional)

Create a key at <https://platform.openai.com/api-keys> and put it in `.env`:
```
OPENAI_API_KEY=sk-...
```
Restart the API (window 1) and click **Check again**. *OpenAI API* appears in the Provider
dropdown with GPT-6 Luna (default, lowest cost), GPT-6.1 Terra, GPT-6.2 Sol and GPT-6.3 Astra.

---

## Step 12. Add open models with Ollama (optional, runs on your laptop, $0 per token)

1. Install Ollama:
   ```powershell
   winget install Ollama.Ollama
   ```
   (or download it from <https://ollama.com/download>). It starts in the background and listens
   on `http://127.0.0.1:11434`.
2. Open a **new** PowerShell window and pull one or more models that support tool calling. Pick
   by how much memory your laptop has:
   ```powershell
   ollama pull qwen4              # Qwen 4, good all-rounder (default when installed)
   ollama pull llama3.1:8b        # Meta Llama 3.1 8B, about 5 GB, runs on most laptops
   ollama pull phi4-mini          # Microsoft Phi-4 mini, about 2.5 GB, smallest
   ollama pull gemma4:12b         # Google Gemma 4 12B, about 8 GB
   ollama pull mistral-small3.2   # Mistral Small 3.2 24B, about 15 GB
   ollama pull gpt-oss:20b        # OpenAI gpt-oss 20B, about 14 GB, needs 16 GB+ RAM
   ```
   Check what you have with `ollama list`.
3. In EngineeringPulse click **Check again**. *Ollama (local)* becomes selectable and the Model dropdown
   lists the models you pulled that support tool calling (embedding-only models are left out).

Small local models are slower and score lower than Claude or GPT on the harder missions. That is
the point of the comparison: the **Model evaluation** panel shows it with numbers.

---

## Step 13. Benchmark every provider (Model evaluation panel)

On **Agent Trace**, scroll to **Model evaluation**, pick a mission, and click **Benchmark on N
providers**. It runs that mission once on the default model of every provider that is set up
(for example Claude Haiku 5.5 on the Anthropic API and on Bedrock, GPT-6 Luna, and your Ollama
model). Each row then shows, per provider and model: judge score, goal met, MCP tool-call success,
model latency, time per run, cost per run and cost per goal met. To add a bigger model (Opus 5.5,
GPT-6.3 Astra, Llama 4 on Bedrock), pick it in the dropdowns at the top and click **Run mission**.

Every benchmark run is a real run that calls the models and costs what they cost (cents with
the default models; Ollama is free).

## Step 14. Connect the Delivery tab to GitHub (live DORA keys)

The **Delivery (DORA)** tab has a **Live from GitHub** panel. It reads your repository's Actions
runs, pull requests and incident issues (read-only; nothing is written to GitHub) and computes
the four DORA keys from them, with the DORA tier for each.

1. On github.com, create a new **private** repository named `devpulse`, with no README.
2. In PowerShell, from the EngineeringPulse folder (it already has its git history):
   ```powershell
   git remote add origin https://github.com/<your-github-user>/devpulse.git
   git push -u origin main
   ```
   The push starts the **CI** workflow. A green CI run on `main` counts as one deployment.
3. Create the token: github.com → Settings → Developer settings → **Fine-grained tokens** →
   Generate new token. Repository access: **only** `devpulse`. Permissions, all **Read-only**:
   Actions, Contents, Metadata, Pull requests, Issues. Copy the token.
4. In `.env` at the repo root:
   ```
   GITHUB_TOKEN=github_pat_...
   GITHUB_REPOSITORY=<your-github-user>/devpulse
   DEPLOY_WORKFLOW_NAME=CI
   GITHUB_INCIDENT_LABEL=incident
   ```
5. Restart the API (Ctrl+C in its window, then the Step 5 command). Open **Delivery (DORA)** and
   scroll to **Live from GitHub**. Use **Refresh from GitHub** after new activity (results are
   cached for 5 minutes).

How each key is counted:

| Key | From GitHub |
|---|---|
| Deployment frequency | Successful `DEPLOY_WORKFLOW_NAME` runs on the default branch from a push |
| Change lead time | First commit of the pull request that shipped it → that run finished (no PR: the commit's own time) |
| Change fail rate | Deployments undone by a later deployment whose commit is a revert, hotfix or rollback; the undoing deployment counts as rework |
| Recovery time | Issues labelled `incident`: opened → closed |

The numbers move only with real activity: merge pull requests to `main`, and open and close
`incident` issues when something breaks. For Cirventis' own repositories, point
`GITHUB_REPOSITORY` at that repo and `DEPLOY_WORKFLOW_NAME` at the workflow that deploys to
production. The 12-month storyline above the panel is unaffected.

## Step 15. Before the meeting: one live run of everything

With the keys in `.env` and the API restarted (cents in total on the default models):

1. **Agent Trace**: Provider *Anthropic API*, Model *Claude Haiku 5.5*, mission
   *fix-scheduling-bug*, **Run mission**. Wait for *succeeded* (a few minutes). Open the run and
   check the graph, the MCP calls, tokens and cost.
2. **Evaluation**: same provider and model, **Evaluate on all 6 datasets** (62 model calls).
   Repeat with OpenAI (GPT-6 Luna) and, if set up, Bedrock and Ollama, so the leaderboard
   compares providers.
3. **Agent Trace → Model evaluation**: **Benchmark on N providers**.
4. **Delivery (DORA) → Live from GitHub**: **Refresh from GitHub**.
5. **AI Governance**: the control "Approved models are evaluated" turns to *Pass* once step 2
   has run for Haiku, Sonnet and Opus (or mark only the ones you evaluated as approved in
   `[governance] models`). The audit log now lists the run, its tool calls and the evals.
6. **Jira to PR** (Step 19): one rehearsal run with *Push* unticked, so the spec, rounds and
   diff are on screen before the meeting.
7. **Observability → Recent traces**: click the `agent.run` trace from step 1 to show the
   model calls and MCP tool calls as OpenTelemetry spans. If Step 18 is running, open the same
   trace in Jaeger and the *EngineeringPulse* dashboard in Grafana.

If a run fails, the error is on screen and in the API window; send both. If a run stops with
*Stopped by the watchdog*, send the stack trace printed in the API window.

## Step 16. Connect Jira (real Atlassian site needed)

The VS Code demo starts from a Jira ticket and ends back in it. This needs a real Jira Cloud
site (the free plan is enough). Nothing here is simulated.

1. On atlassian.com create a free Jira site and a **Scrum** software project. Use the key
   **HVM** so ticket keys match the HelixVM story (or keep `DP`).
2. Create an API token at id.atlassian.com → Security → API tokens. Either kind works:
   * **Create API token**: leave `JIRA_TOKEN_SCOPED=false`.
   * **Create API token with scopes** (app *Jira*, scopes `read:jira-work` and, if the factory
     may comment and move tickets, `write:jira-work`): set `JIRA_TOKEN_SCOPED=true`. Scoped
     tokens only work through `api.atlassian.com`; the app finds your site's cloud ID itself
     (or set `JIRA_CLOUD_ID`, from `https://<your-site>.atlassian.net/_edge/tenant_info`).
3. In `.env` (repo root): `JIRA_BASE_URL=https://<your-site>.atlassian.net`, `JIRA_EMAIL=`,
   `JIRA_API_TOKEN=`, `JIRA_PROJECT_KEY=HVM` (or your project's key, e.g. `ASF`). Optional:
   `JIRA_ALLOW_WRITE=false` keeps everything read-only (no comments, no status changes, and
   `seed.py` refuses to create issues), and `JIRA_ISSUE_KEY=ASF-2` preselects that ticket on
   the **Jira to PR** screen.
4. Load the demo backlog (bugs and stories, with acceptance criteria):
   ```powershell
   apps\api\.venv\Scripts\python.exe scripts\jira\seed.py --dry-run
   apps\api\.venv\Scripts\python.exe scripts\jira\seed.py
   ```
   It prints the real keys. Note the keys of the eligibility bug, *Reschedule an appointment*
   and *Provider daily schedule endpoint*: you type those in the demo.
5. In VS Code, Claude panel → `/mcp` → **atlassian** → sign in with the same Atlassian
   account. Test: *"Read <KEY> from Jira and summarise the acceptance criteria."*
6. Optional, for PR → Jira transitions from GitHub: add `JIRA_BASE_URL`, `JIRA_EMAIL`,
   `JIRA_API_TOKEN` as **Actions secrets** on the GitHub repo from Step 14. The *Jira Sync*
   workflow then moves the ticket to In Review when the PR opens and to Done when it merges.

## Step 17. Add Codex to the same repo (optional, for the "two agents" part)

The repo is already set up for both agents: rules in `AGENTS.md` (Claude Code imports it
from `CLAUDE.md`), Codex skills in `.agents\skills\`, Codex MCP servers in `.codex\config.toml`.

1. Install the **Codex** extension (publisher OpenAI, id `openai.chatgpt`; it is in the
   recommended extensions). Sign in with a ChatGPT plan or an OpenAI API key.
2. Open `.codex\config.toml` and change the devpulse command to
   `apps/api/.venv/Scripts/python.exe` (same edit as Step 8.4). If Codex can't start it,
   use the full path, e.g. `C:/Users/<you>/devpulse/apps/api/.venv/Scripts/python.exe`.
3. When Codex asks whether to trust the project, say yes (it only reads `.codex\config.toml`
   for trusted projects). Then type `/mcp` in the Codex panel: devpulse and atlassian should
   be listed. Click **Authenticate** on atlassian.
4. Test: type `/skills` in the Codex panel. `fix-bug` and `implement-ticket` should be listed.

## Step 18. Observability stack: Prometheus, Grafana, Jaeger (optional, needs Docker Desktop)

The Observability tab works without this step (traces stay in memory). This step adds the
real tools next to it.

1. Install **Docker Desktop** for Windows and start it.
2. In PowerShell, from the project folder:
   ```powershell
   docker compose --profile observability up -d
   ```
   This starts Prometheus (http://127.0.0.1:9090), Grafana (http://127.0.0.1:3000, no login
   needed to view) and Jaeger (http://127.0.0.1:16686). Prometheus scrapes your API on the
   laptop through `host.docker.internal:8000`.
3. In `.env`, remove the `#` in front of
   `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318`, then restart the API (Step 5).
4. Reload **Observability**: Prometheus, Grafana and Jaeger show *up*. In Grafana open
   **Dashboards → EngineeringPulse → EngineeringPulse: API SLOs and AI agents** (request rate,
   5xx ratio, p95, error-budget burn, agent tokens, cost and MCP tool calls).
5. Stop it with `docker compose --profile observability down`.

**Azure (Cytel runs on Azure):** create an Application Insights resource, copy its
**Connection String** (Overview blade) into `.env` as
`APPLICATIONINSIGHTS_CONNECTION_STRING=...` and restart the API. Traces then appear in
Application Insights (Transaction search, Application map) as well. On Azure the same stack
maps to Azure Monitor managed service for Prometheus and Azure Managed Grafana; see
[OBSERVABILITY.md](OBSERVABILITY.md).

## Step 19. Software factory: a Jira story to a GitHub pull request

The **Jira to PR** screen takes a real story from your Jira site through seven agents to a pull
request on your private repo. You sign off the spec before any code is written, and you merge
the PR yourself. Needs Step 14 (repo on GitHub with CI) and Step 16 (Jira with the HVM backlog).

1. Push this version to GitHub first, so the factory's branches start from it. In PowerShell,
   from the EngineeringPulse folder:
   ```powershell
   git add -A
   git commit -m "Software factory"
   git push origin main
   ```
2. Create a second token: github.com → Settings → Developer settings → **Fine-grained tokens** →
   Generate new token. Repository access: **only** `devpulse`. Permissions: **Pull requests:
   Read and write**, **Actions: Read**, **Contents: Read**, Metadata: Read. Copy the token.
   (The Step 14 token stays read-only for the DORA screen.)
3. In `.env` at the repo root, add:
   ```
   FACTORY_GITHUB_TOKEN=github_pat_...
   FACTORY_BASE_BRANCH=main
   FACTORY_GIT_REMOTE=origin
   ```
   `GITHUB_REPOSITORY` and the `JIRA_*` lines from Steps 14 and 16 are reused.
4. Optional, so the agents can move the story (needs `JIRA_ALLOW_WRITE=true`): in Jira, **Project settings → Workflow**, add an
   **In Review** status (the default Scrum workflow only has To Do, In Progress and Done).
   Without it the factory still comments on the story; it just doesn't move it.
5. Restart the API (Ctrl+C in its window, then the Step 5 command). Open **Jira to PR**. The
   three dots at the top (Jira, GitHub, Git remote) must be green; each red one says what is
   missing.
6. Create the ticket to work on. To leave your existing issues untouched, create a new **Bug**
   by hand with the text in [SOFTWARE_FACTORY.md](SOFTWARE_FACTORY.md#the-demo-bug) (*Back-to-back
   telehealth visits are rejected as double-booked*) and put its key in `.env` as
   `JIRA_ISSUE_KEY=ASF-2`. Restart the API.
7. First a rehearsal: pick that ticket, Provider *Anthropic API*, Model
   *Recommended mix*, **untick** *Push the branch and open the pull request*, then **Start the
   factory**. After about a minute the spec appears. Type your name in *Signed off by* and
   click **Approve spec and build**. Wait for *finished* (5 to 15 minutes; the test agent runs
   the full API suite and mypy more than once). Check the stages, the rounds, **Show diff** and
   the pull request description. Nothing leaves your laptop in this mode.
   For a Bug there is an extra step, **Reproduce bug**: the test agent writes the regression
   tests first, and the factory runs them on the unchanged code. They must fail, and that red
   commit is kept on the branch, before the coding agent fixes anything.
8. Then the real run: same ticket with the box **ticked**. The PR agent pushes
   `factory/HVM-…` and opens the PR; the CI agent waits for GitHub Actions and, if CI goes red,
   sends one fix back to the coding agent. The story gets a comment with the PR link and the
   scenario → test list, and moves to In Progress, then In Review. With
   `JIRA_ALLOW_WRITE=false` Jira is left alone; the screen shows the comment it would have posted.
9. Review and merge the PR on github.com yourself. With the Step 16.6 *Jira Sync* secrets set,
   the merge moves the story to Done, and the merged change shows up on **Delivery (DORA) →
   Live from GitHub**.

Each run is also in **Agent Trace** (every model and tool call, tokens, cost) and in **AI
Governance → Audit log** (who signed off the spec). The run's working copy is in
`.factory\worktrees\run-<n>`; your own folder is never changed. To clean up old ones:
`git worktree prune` after deleting the folder.

If the push fails with an authentication error, run `git push origin main` once in PowerShell
so Git Credential Manager stores your login, then start again.

---

## Everyday commands (cheat sheet)

| What | Where | Command |
|---|---|---|
| Activate the venv | `apps\api` | `.\.venv\Scripts\Activate.ps1` |
| Run the API | `apps\api` (venv active) | `uvicorn app.main:app --reload --port 8000` |
| Run the web app | `apps\web` | `npm run dev` |
| API tests | `apps\api` (venv active) | `python -m pytest` |
| Web tests | `apps\web` | `npm test` |
| Lint the API | `apps\api` (venv active) | `ruff check .` |
| Load workspace + history | repo root (venv active) | `python scripts\demo\seed_demo.py` |
| Run one agent mission | repo root (venv active) | `python scripts\demo\seed_demo.py --agents` |
| Generate traffic | repo root (venv active) | `python scripts\demo\traffic.py --seconds 120 --rps 5` |
| Start incident drill | any | `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/ops/chaos -ContentType 'application/json' -Body '{"enabled":true,"latency_ms":800,"error_rate":0.2}'` |
| Stop incident drill | any | `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/ops/chaos -ContentType 'application/json' -Body '{"enabled":false}'` |
| Leave the venv | any | `deactivate` |

## Adding or upgrading a Python package

1. Activate the venv, then `pip install <package>==<version>`.
2. Add the same line to `apps\api\requirements.txt` (it is the only list of dependencies).
3. Run `python -m pytest` to make sure nothing broke.

## Start over from scratch

```powershell
cd <repo root>\apps\api
deactivate                          # if (.venv) is showing
Remove-Item -Recurse -Force .venv
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Troubleshooting

| Problem | Fix |
|---|---|
| Business Value shows a negative number for *Last 12 months* (about −$20k to −$40k) | That was the training cost alone: older versions kept skill runs in memory, so restarting the API (including `--reload`) lost them. Skill runs are now saved in the database. Run `python scripts\demo\seed_demo.py` once after upgrading. |
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Do Step 2. |
| New tabs (Code Flow, Uptime) are empty after upgrading | Run `python scripts\demo\seed_demo.py` again: it loads the pull requests and the new incident detection times. |
| Observability shows Prometheus / Grafana / Jaeger *not running* | Expected without Step 18. With it: is Docker Desktop running? `docker compose ps` should list the three services. |
| `pip install` fails on `azure-monitor-opentelemetry-exporter` or `opentelemetry-*` | Use the exact versions in `requirements.txt` (they are pinned to install together); run `pip install -r requirements.txt` again in a fresh `.venv`. |
| `uvicorn` / `pytest` "is not recognized" | The venv is not active. Run `.\.venv\Scripts\Activate.ps1` in `apps\api`. |
| `No module named app` | You are not in `apps\api`. `cd` there first. |
| Port 8000 or 5173 already in use | Close the other window running it, or use `--port 8001` (then set `$env:API_URL="http://127.0.0.1:8001"` before `npm run dev`). |
| Seeding or traffic is slow (about 2 s per request) | Something is pointing at `localhost` instead of `127.0.0.1`. Check `$env:DEVPULSE_API` (`Remove-Item Env:DEVPULSE_API` to clear it). |
| Web screens are empty | The API (Step 5) is not running, or Step 7 has not been run yet. |
| Numbers didn't change after editing the config | Restart the API and run `seed_demo.py` again (it reloads the 12-month history). |
| Agent Trace says *Agents are offline* | Put `ANTHROPIC_API_KEY=...` (or `OPENAI_API_KEY`, or AWS credentials) in `.env` at the repo root and restart the API, or start Ollama with a pulled model. |
| `ProfileNotFound: The config profile () could not be found` | A blank `AWS_PROFILE=` line. Comment it out in `.env` (`# AWS_PROFILE=`), close and reopen the PowerShell / VS Code terminal (it may have exported the blank value), and restart the API. Current EngineeringPulse ignores blank AWS values. |
| *Ollama (local) (not set up)* | Ollama isn't running (start the Ollama app) or has no model with tool calling: `ollama pull qwen4`, then **Check again**. |
| An Ollama run is very slow or runs out of memory | Pull a smaller model (`ollama pull phi4-mini` or `llama3.1:8b`) and pick it in the Model dropdown. |
| A run shows *Running…* for a long time | The panel shows *Now: ...* (what it is waiting on) and the elapsed time, and the API window prints one line per step. **Cancel run** stops it. Every run stops by itself after 20 minutes (`run_timeout_s`); a stalled model call is retried once after 3 minutes, and a watchdog ends a run that stops moving and prints `Stopped by the watchdog` with a stack trace (send that to whoever supports you). If you close the API mid-run, the run is marked failed at the next start. Also check the API window's title: if it starts with *Select*, a click froze the console; press Esc. |
| An OpenAI run fails with 401 or 429 | 401: wrong `OPENAI_API_KEY`. 429: the OpenAI account has no credit or hit its rate limit. |
| *Amazon Bedrock (not set up)* in the Provider dropdown | The hint under the dropdowns says why. Usually: no AWS credentials (Step 10), expired SSO (`aws sso login`), or the region doesn't offer the `us.` profile. Restart the API after changing `.env`, then **Check again**. |
| A Bedrock run fails with `AccessDeniedException` | Your IAM user/role lacks `bedrock:InvokeModel`, or Claude isn't enabled in the Bedrock console for that account. |
| An agent run fails with `ModuleNotFoundError` (`langgraph`, `langchain_openai`, `langchain_ollama`) | Run `pip install -r requirements.txt` again with the venv active. |
| `devpulse` shows *failed* in `/mcp` | Do the `.mcp.json` edit in Step 8.4 and make sure the API is running. |
| *Live from GitHub* says `GitHub API 401` | The token is wrong or expired. Make a new one (Step 14.3). |
| *Live from GitHub* says `GitHub API 403` or `404` | The token can't see the repository or lacks a read permission (Actions, Contents, Pull requests, Issues), or `GITHUB_REPOSITORY` is misspelled (`owner/repo`). |
| *Live from GitHub* shows 0 deployments | No green `CI` run on `main` in the window, or `DEPLOY_WORKFLOW_NAME` doesn't match the workflow's `name:`. |
| Claude Code hook errors mention `python` | Python is not on PATH. Re-run the Python installer and tick *Add python.exe to PATH*. |

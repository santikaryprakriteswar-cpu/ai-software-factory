# Run DevPulse on Windows, step by step (PowerShell)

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

The rest of this guide calls this folder the **repo root** (`...\devpulse`).

## Step 4. Create the `.venv` and install the Python packages

**PowerShell window 1:**

```powershell
cd apps\api
python -m venv .venv                    # creates apps\api\.venv
.\.venv\Scripts\Activate.ps1            # your prompt now starts with (.venv)
python -m pip install --upgrade pip
pip install -r requirements.txt         # everything DevPulse needs, from one file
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

Open http://localhost:5173. This is the DevPulse dashboard.

## Step 7. Load the demo data and live traffic

**PowerShell window 3**, from the repo root, with the API from Step 5 still running:

```powershell
.\apps\api\.venv\Scripts\Activate.ps1
python scripts\demo\seed_demo.py                         # synthetic data + sample before/after numbers
python scripts\demo\traffic.py --seconds 120 --rps 5     # 2 minutes of traffic for Operations / Log Analyzer
```

The seed script prints a progress line for each step with the elapsed time, and finishes in a
few seconds. Example:

```
[  0.0s] Seeding demo data into http://127.0.0.1:8000
[  0.0s] Telehealth: providers and patients
[  0.1s] Telehealth: appointments
[  0.1s] Clinical trials: 3 trials and 89 enrolled subjects (the slowest step)
...
[  0.9s] Done.
```

> The scripts talk to the API at **`127.0.0.1`**, not `localhost`. On Windows, `localhost`
> tries IPv6 first and waits about 2 seconds per request before falling back, because the API
> listens on IPv4 only. Keep `127.0.0.1` if you ever set `DEVPULSE_API` yourself.

Refresh http://localhost:5173. The Business Value, DevOps, Operations and Log Analyzer screens
now have data. (The before/after numbers are **sample data** and are labeled that way.)

## Step 8. Open it in VS Code with Claude Code

1. In window 3: `code .` (or **File → Open Folder…** and pick the repo root, not `apps\api`).
2. Accept **Install recommended extensions** (Claude Code is first).
3. Point VS Code at the venv: **Ctrl+Shift+P → Python: Select Interpreter → Enter interpreter
   path… →** `apps\api\.venv\Scripts\python.exe`.
4. **One edit for the DevPulse MCP server on Windows.** Open `.mcp.json` and change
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
| Seed demo data | repo root (venv active) | `python scripts\demo\seed_demo.py` |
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
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Do Step 2. |
| `uvicorn` / `pytest` "is not recognized" | The venv is not active. Run `.\.venv\Scripts\Activate.ps1` in `apps\api`. |
| `No module named app` | You are not in `apps\api`. `cd` there first. |
| Port 8000 or 5173 already in use | Close the other window running it, or use `--port 8001` (then set `$env:API_URL="http://127.0.0.1:8001"` before `npm run dev`). |
| Seeding or traffic is slow (about 2 s per request) | Something is pointing at `localhost` instead of `127.0.0.1`. Check `$env:DEVPULSE_API` (`Remove-Item Env:DEVPULSE_API` to clear it). |
| Web screens are empty | The API (Step 5) is not running, or Step 7 has not been run yet. |
| `devpulse` shows *failed* in `/mcp` | Do the `.mcp.json` edit in Step 8.4 and make sure the API is running. |
| Claude Code hook errors mention `python` | Python is not on PATH. Re-run the Python installer and tick *Add python.exe to PATH*. |

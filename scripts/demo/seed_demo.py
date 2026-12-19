#!/usr/bin/env python3
"""Load the Cirventis / HelixVM workspace into a running API.

    python scripts/demo/seed_demo.py               # workspace + 12 months of engineering history
    python scripts/demo/seed_demo.py --agents      # also runs one agent mission (uses your API key)

All people and patients are invented: never put real PHI in this database."""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

# 127.0.0.1, not "localhost": on Windows, "localhost" tries IPv6 (::1) first and waits ~2 s per
# request before falling back, because uvicorn only listens on IPv4 127.0.0.1 by default.
API = os.environ.get("DEVPULSE_API", "http://127.0.0.1:8000")

_started = time.monotonic()


def step(label: str) -> None:
    """Print a progress line (flushed right away so it shows up live in PowerShell)."""
    print(f"[{time.monotonic() - _started:5.1f}s] {label}", flush=True)


def check_api() -> None:
    try:
        with urllib.request.urlopen(f"{API}/health", timeout=5) as r:
            r.read()
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Can't reach the API at {API} ({e}). Start it first: "
                 "uvicorn app.main:app --reload --port 8000 (from apps/api, venv active).")


def post(path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(f"{API}{path}", method="POST",
                                 data=json.dumps(body or {}).encode(),
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"error": e.code}


def get(path: str) -> dict:
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as r:
        return json.loads(r.read() or b"{}")


PHYSICIANS = [  # Cirventis Doctor network (invented names)
    ("Dr. Avery Lin, MD", "Family Medicine"), ("Dr. Sam Okafor, DO", "Internal Medicine"),
    ("Dr. Priya Raman, MD", "Dermatology"), ("Dr. Elena Cruz, MD", "Urgent Care"),
    ("Dr. Marcus Hale, MD", "Endocrinology & Weight Management"),
    ("Jordan Reyes, PMHNP", "Behavioral Health"),
]

BACKLOG = [  # (jira, title, status, priority, kind, ai_assisted)
    ("HVM-1412", "Back-to-back HelixVM visits rejected as a conflict", "todo", "high", "bug", False),
    ("HVM-1418", "Weight-loss eligibility accepts a patient the day before their 18th birthday",
     "todo", "critical", "bug", False),
    ("HVM-1421", "FastTrack: resume an abandoned check-in from the SMS link", "in_progress", "high",
     "feature", True),
    ("HVM-1425", "Show estimated wait time on the payment step", "todo", "medium", "feature", False),
    ("MKT-2207", "Partner API: bulk order status webhook (v2)", "in_review", "high", "feature", True),
    ("MKT-2211", "Order rework: auto-flag missing ICD-10 before physician review", "in_progress",
     "high", "feature", True),
    ("INT-0874", "Onboard ResMed-style DME partner: SFTP to FHIR adapter", "in_progress", "high",
     "onboarding", True),
    ("INT-0879", "Pharmacy partner go-live checklist automation", "todo", "medium", "onboarding",
     False),
    ("DOC-0533", "Chart prep: pre-fill SOAP note from intake answers", "in_review", "high",
     "feature", True),
    ("DOC-0538", "Physician queue: prioritise orders by partner SLA", "todo", "medium", "feature",
     False),
    ("PLT-0391", "Record every production deploy for DORA (CI hook)", "done", "medium", "ops", True),
    ("PLT-0395", "p95 latency alert on /telehealth routes", "todo", "medium", "ops", False),
    ("PLT-0398", "Upgrade FastAPI and Pydantic minor versions", "done", "low", "feature", True),
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--agents", action="store_true",
                    help="also run one agent mission (needs ANTHROPIC_API_KEY in .env; costs tokens)")
    args = ap.parse_args()

    step(f"Loading the Cirventis workspace into {API}")
    check_api()

    step("Provider network: physicians")
    providers = [post("/telehealth/providers", {"name": n, "specialty": s}) for n, s in PHYSICIANS]
    step("HelixVM: patients and today's visits")
    patients = [post("/telehealth/patients", {"name": f"HelixVM patient {1000 + i}",
                                              "date_of_birth": f"19{62 + i * 3}-0{1 + i % 9}-15"})
                for i in range(10)]
    base = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()) + timedelta(hours=8)
    for i, pat in enumerate(patients):
        prov = providers[i % len(providers)]
        start = base + timedelta(minutes=45 * i)
        post("/telehealth/appointments", {"provider_id": prov["id"], "patient_id": pat["id"],
                                          "start_time": start.isoformat(),
                                          "end_time": (start + timedelta(minutes=30)).isoformat()})

    step("Engineering backlog (Jira)")
    for key, title, status, prio, kind, ai in BACKLOG:
        post("/tasks", {"title": title, "jira_key": key, "status": status, "priority": prio,
                        "kind": kind, "ai_assisted": ai})

    step("12 months of delivery history: deploys, incidents, Jira items, Claude Code runs")
    h = post("/ops/history", None)
    step(f"  {h.get('deployments')} deploys, {h.get('incidents')} incidents, "
         f"{h.get('work_items')} work items, {h.get('skill_runs')} skill runs "
         f"({h.get('from')} to {h.get('to')})")

    if args.agents:
        missions = get("/agents/missions")
        if missions.get("ready"):
            step(f"Skipping agents: {missions['ready']}")
        else:
            run = post("/agents/runs", {"mission": "fix-scheduling-bug"})
            step(f"Agent mission started (run #{run.get('id')}). Watch it on the Agent Trace tab.")
            while True:
                time.sleep(5)
                r = get(f"/agents/runs/{run.get('id')}")
                step(f"  {r['status']}: cycle {r['iterations']}, {r['llm_calls']} LLM calls, "
                     f"{r['tool_calls']} MCP calls, ${r['cost_usd']:.3f}")
                if r["status"] in ("succeeded", "failed"):
                    break

    step("Done. Open http://127.0.0.1:5173")


if __name__ == "__main__":
    main()

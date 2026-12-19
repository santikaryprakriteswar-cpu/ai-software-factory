#!/usr/bin/env python3
"""Load synthetic demo data into a running API (make seed). No real PHI — all names invented."""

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
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"error": e.code}


def main() -> None:
    step(f"Seeding demo data into {API}")
    check_api()
    step("Telehealth: providers and patients")
    providers = [post("/telehealth/providers", {"name": n, "specialty": s}) for n, s in [
        ("Dr. Avery Lin", "Cardiology"), ("Dr. Sam Okafor", "Primary Care"),
        ("Dr. Priya Raman", "Dermatology")]]
    patients = [post("/telehealth/patients", {"name": f"Test Patient {i}",
                                              "date_of_birth": f"19{60 + i * 4}-0{1 + i % 9}-15"})
                for i in range(6)]
    step("Telehealth: appointments")
    base = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()) + timedelta(hours=9)
    for i, pat in enumerate(patients):
        prov = providers[i % len(providers)]
        start = base + timedelta(hours=i)
        post("/telehealth/appointments", {"provider_id": prov["id"], "patient_id": pat["id"],
                                          "start_time": start.isoformat(),
                                          "end_time": (start + timedelta(minutes=30)).isoformat()})
    step("Clinical trials: 3 trials and 89 enrolled subjects (the slowest step)")
    for code, title, lo, hi, target, n in [
        ("ONC-201", "Phase II NSCLC targeted therapy", 18, 75, 40, 26),
        ("CARD-110", "Heart failure remote monitoring", 40, 85, 120, 51),
        ("DERM-032", "Atopic dermatitis biologic", 12, 65, 60, 12),
    ]:
        t = post("/trials", {"code": code, "title": title, "min_age": lo, "max_age": hi,
                             "target_enrollment": target})
        step(f"  {code}: enrolling {n} subjects")
        for k in range(n):
            post(f"/trials/{t.get('id')}/enroll", {"subject_code": f"{code}-S{k:03d}",
                                                  "date_of_birth": "1970-01-01"})
    step("Tasks backlog")
    for title, status, prio, kind in [
        ("Reschedule appointment endpoint", "in_progress", "high", "feature"),
        ("Back-to-back appointments rejected", "todo", "high", "bug"),
        ("Eligibility age off by one", "todo", "critical", "bug"),
        ("EHR webhook for Clinic #42", "in_review", "high", "onboarding"),
        ("Record deploys for DORA", "todo", "medium", "ops"),
        ("Upgrade FastAPI minor", "done", "low", "feature"),
    ]:
        post("/tasks", {"title": title, "status": status, "priority": prio, "kind": kind})
    step("Business Value: sample before/after outcomes")
    post("/ops/outcomes/sample", None)
    post("/ops/value/sample", None)
    step("Done.")
    print("Demo data loaded (synthetic). Business Value screen shows SAMPLE DATA banner.")


if __name__ == "__main__":
    main()

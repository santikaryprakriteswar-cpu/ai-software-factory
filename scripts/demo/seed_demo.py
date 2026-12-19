#!/usr/bin/env python3
"""Load synthetic demo data into a running API (make seed). No real PHI — all names invented."""

import json
import os
import urllib.request
from datetime import date, datetime, timedelta

API = os.environ.get("DEVPULSE_API", "http://localhost:8000")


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
    providers = [post("/telehealth/providers", {"name": n, "specialty": s}) for n, s in [
        ("Dr. Avery Lin", "Cardiology"), ("Dr. Sam Okafor", "Primary Care"),
        ("Dr. Priya Raman", "Dermatology")]]
    patients = [post("/telehealth/patients", {"name": f"Test Patient {i}",
                                              "date_of_birth": f"19{60 + i * 4}-0{1 + i % 9}-15"})
                for i in range(6)]
    base = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()) + timedelta(hours=9)
    for i, pat in enumerate(patients):
        prov = providers[i % len(providers)]
        start = base + timedelta(hours=i)
        post("/telehealth/appointments", {"provider_id": prov["id"], "patient_id": pat["id"],
                                          "start_time": start.isoformat(),
                                          "end_time": (start + timedelta(minutes=30)).isoformat()})
    for code, title, lo, hi, target, n in [
        ("ONC-201", "Phase II NSCLC targeted therapy", 18, 75, 40, 26),
        ("CARD-110", "Heart failure remote monitoring", 40, 85, 120, 51),
        ("DERM-032", "Atopic dermatitis biologic", 12, 65, 60, 12),
    ]:
        t = post("/trials", {"code": code, "title": title, "min_age": lo, "max_age": hi,
                             "target_enrollment": target})
        for k in range(n):
            post(f"/trials/{t.get('id')}/enroll", {"subject_code": f"{code}-S{k:03d}",
                                                  "date_of_birth": "1970-01-01"})
    for title, status, prio, kind in [
        ("Reschedule appointment endpoint", "in_progress", "high", "feature"),
        ("Back-to-back appointments rejected", "todo", "high", "bug"),
        ("Eligibility age off by one", "todo", "critical", "bug"),
        ("EHR webhook for Clinic #42", "in_review", "high", "onboarding"),
        ("Record deploys for DORA", "todo", "medium", "ops"),
        ("Upgrade FastAPI minor", "done", "low", "feature"),
    ]:
        post("/tasks", {"title": title, "status": status, "priority": prio, "kind": kind})
    post("/ops/outcomes/sample", None)
    post("/ops/value/sample", None)
    print("Demo data loaded (synthetic). Business Value screen shows SAMPLE DATA banner.")


if __name__ == "__main__":
    main()

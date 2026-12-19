#!/usr/bin/env python3
"""Generate steady API traffic so Reliability / Log Analyzer have live data (make traffic).

  python3 scripts/demo/traffic.py --seconds 120 --rps 5
"""

import argparse
import random
import time
import urllib.error
import urllib.request
import os

API = os.environ.get("DEVPULSE_API", "http://127.0.0.1:8000")
PATHS = ["/tasks", "/tasks?status=todo", "/telehealth/providers", "/telehealth/appointments",
         "/telehealth/patients", "/tasks/1", "/tasks/999999"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--rps", type=float, default=5)
    a = ap.parse_args()
    end = time.time() + a.seconds
    counts: dict[int, int] = {}
    while time.time() < end:
        path = random.choices(PATHS, weights=[5, 2, 2, 3, 2, 2, 1])[0]
        try:
            with urllib.request.urlopen(f"{API}{path}", timeout=10) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception:
            code = 0
        counts[code] = counts.get(code, 0) + 1
        time.sleep(1 / a.rps)
    print("status counts:", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()

"""Business-value model: turns AI-assisted engineering events into hours and dollars saved.

Events are posted by Claude Code hooks (.claude/hooks/record_usage.sh) whenever an engineer
runs a project skill such as /fix-bug or /incident-triage. Baselines are conservative,
editable estimates of manual effort; present them as assumptions, not measurements.
"""

import threading
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

# skill -> (category, manual baseline minutes, typical minutes with Claude)
BASELINES: dict[str, tuple[str, int, int]] = {
    "implement-ticket": ("Feature delivery", 240, 90),
    "fix-bug": ("Bug fixing", 120, 35),
    "write-tests": ("Testing", 90, 20),
    "review-pr": ("Code review", 45, 15),
    "ci-triage": ("DevOps", 60, 10),
    "incident-triage": ("SRE / Incidents", 90, 25),
    "postmortem": ("SRE / Incidents", 120, 30),
    "log-analyze": ("SRE / Incidents", 45, 10),
    "dependency-upgrade": ("Sustaining", 120, 30),
    "fix-flaky-test": ("Sustaining", 150, 40),
    "sustaining-sweep": ("Sustaining", 180, 20),
    "jira-groom": ("Planning", 60, 15),
    "release-notes": ("Release", 45, 5),
    "new-integration": ("Customer onboarding", 480, 120),
}

DEFAULT_HOURLY_RATE = 110.0  # fully loaded USD/hour; override per request


@dataclass
class ValueEvent:
    ts: float
    skill: str
    engineer: str
    jira_key: str | None
    outcome: str  # "completed" | "abandoned"
    sample: bool = False


class EventStore:
    def __init__(self) -> None:
        self._events: list[ValueEvent] = []
        self._lock = threading.Lock()

    def add(self, e: ValueEvent) -> None:
        with self._lock:
            self._events.append(e)

    def since(self, seconds: float) -> list[ValueEvent]:
        cutoff = time.time() - seconds
        with self._lock:
            return [e for e in self._events if e.ts >= cutoff]

    def clear_samples(self) -> None:
        with self._lock:
            self._events = [e for e in self._events if not e.sample]


EVENTS = EventStore()


def report(events: list[ValueEvent], hourly_rate: float, ai_cost_per_task: float) -> dict:
    done = [e for e in events if e.outcome == "completed"]
    by_cat: dict[str, dict] = defaultdict(
        lambda: {"tasks": 0, "baseline_h": 0.0, "assisted_h": 0.0}
    )
    for e in done:
        cat, base, ai = BASELINES.get(e.skill, ("Other", 60, 30))
        c = by_cat[cat]
        c["tasks"] += 1
        c["baseline_h"] += base / 60
        c["assisted_h"] += ai / 60

    categories = []
    for cat, c in sorted(
        by_cat.items(), key=lambda kv: -(kv[1]["baseline_h"] - kv[1]["assisted_h"])
    ):
        saved = c["baseline_h"] - c["assisted_h"]
        categories.append(
            {
                "category": cat,
                "tasks": c["tasks"],
                "hours_saved": round(saved, 1),
                "value_usd": round(saved * hourly_rate),
                "speedup": round(c["baseline_h"] / c["assisted_h"], 1) if c["assisted_h"] else None,
            }
        )

    hours_saved = sum(c["hours_saved"] for c in categories)
    gross = hours_saved * hourly_rate
    ai_cost = len(done) * ai_cost_per_task
    engineers = Counter(e.engineer for e in done)
    return {
        "assumptions": {
            "hourly_rate_usd": hourly_rate,
            "ai_cost_per_task_usd": ai_cost_per_task,
            "baselines": {
                k: {"category": v[0], "manual_min": v[1], "assisted_min": v[2]}
                for k, v in BASELINES.items()
            },
        },
        "tasks_completed": len(done),
        "tasks_abandoned": sum(1 for e in events if e.outcome != "completed"),
        "hours_saved": round(hours_saved, 1),
        "fte_equivalent": round(hours_saved / 160, 2),  # ~160 working hours/month
        "gross_value_usd": round(gross),
        "ai_cost_usd": round(ai_cost),
        "net_value_usd": round(gross - ai_cost),
        "roi_multiple": round(gross / ai_cost, 1) if ai_cost else None,
        "categories": categories,
        "engineers": [{"engineer": k, "tasks": v} for k, v in engineers.most_common()],
        "contains_sample_data": any(e.sample for e in events),
        "recent": [asdict(e) for e in sorted(events, key=lambda e: -e.ts)[:20]],
    }

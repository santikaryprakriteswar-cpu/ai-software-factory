"""Code Flow: PR cycle-time split, PR size, time to first review, and the
"faster, but breaking more?" check."""

from datetime import datetime, timedelta

import pytest

from app.insights import flow as FL
from app.models import PullRequest


@pytest.fixture()
def history(client):
    client.post("/ops/history")
    return client


def test_every_history_deploy_ships_pull_requests(history):
    r = history.post("/ops/history").json()
    assert r["pull_requests"] >= r["deployments"]


def test_stage_split_adds_up_to_the_cycle_time(history):
    r = history.get("/insights/code-flow", params={"range": "90d"}).json()
    for period in ("baseline", "current"):
        f = r[period]["flow"]
        assert f["prs"] > 0
        assert sum(s["share"] for s in f["split"]) == pytest.approx(1, abs=0.01)
        assert sum(s["hours"] for s in f["split"]) == pytest.approx(f["cycle_hours"], rel=0.02)
        assert r[period]["ai"]["prs"] + r[period]["human"]["prs"] == f["prs"]
    # Storyline: waiting for review shrinks the most once the pickup SLO lands.
    assert r["current"]["flow"]["pickup_hours"] < r["baseline"]["flow"]["pickup_hours"] / 3
    assert r["current"]["flow"]["median_lines"] < r["baseline"]["flow"]["median_lines"]


def test_faster_and_not_breaking_more_after_the_guardrails(history):
    r = history.get("/insights/code-flow", params={"range": "90d"}).json()
    v = r["verdict"]
    assert v["faster"] is True and v["breaking_more"] is False
    assert v["headline"] == "Faster, and not breaking more"
    assert {c["area"] for c in v["changes"]} == {"speed", "risk"}
    # ...but it got worse first: instability peaks after AI adoption takes off.
    months = {m["month"]: m for m in r["months"]}
    peak = r["peak"]
    assert peak["change_fail_rate"] > months[r["months"][0]["month"]]["change_fail_rate"]
    assert months[peak["month"]]["ai_share"] > r["months"][0]["ai_share"]
    early = [m for m in r["months"][1:4] if m["ai_median_lines"] and m["human_median_lines"]]
    assert any(m["ai_median_lines"] > 1.4 * m["human_median_lines"] for m in early)
    assert r["guardrails"] and r["recent"]


def test_bigger_prs_fail_more_often(history):
    r = history.get("/insights/code-flow", params={"range": "12m"}).json()
    b = {x["bucket"]: x for x in r["buckets"]}
    assert b["M"]["fail_rate"] > b["S"]["fail_rate"]
    assert sum(x["prs"] for x in r["buckets"]) == r["current"]["flow"]["prs"]


def test_team_filter_changes_the_numbers(history):
    all_ = history.get("/insights/code-flow").json()
    one = history.get("/insights/code-flow", params={"team": "doctor"}).json()
    assert one["team"] == "Cirventis Doctor"
    assert 0 < one["current"]["flow"]["prs"] < all_["current"]["flow"]["prs"]
    assert {p["team"] for p in one["recent"]} == {"Cirventis Doctor"}


def test_summary_metrics_for_known_prs():
    t0 = datetime(2026, 6, 1, 9)

    def pr(lines: int, ai: bool, pickup_h: float, fail: bool = False) -> PullRequest:
        opened = t0 + timedelta(hours=10)
        review = opened + timedelta(hours=pickup_h)
        merged = review + timedelta(hours=4)
        return PullRequest(
            number=1,
            team="doctor",
            lines_changed=lines,
            ai_assisted=ai,
            first_commit_at=t0,
            opened_at=opened,
            first_review_at=review,
            merged_at=merged,
            deployed_at=merged + timedelta(hours=2),
            caused_failure=fail,
            reworked=fail,
        )

    prs = [pr(100, True, 2), pr(300, True, 6), pr(500, False, 10, fail=True)]
    s = FL.summary(prs, days=7, budget=400, engineers=3)
    assert s["prs"] == 3 and s["median_lines"] == 300
    assert s["pickup_hours"] == 6 and s["review_hours"] == 4 and s["deploy_hours"] == 2
    assert s["over_budget_share"] == pytest.approx(1 / 3, abs=0.001)
    assert s["fail_rate"] == pytest.approx(1 / 3, abs=0.001)
    assert s["ai_share"] == pytest.approx(2 / 3, abs=0.001)
    assert s["cycle_hours"] == 22
    split = FL.by_ai(prs, 7, 400, 3)
    assert split["ai"]["prs"] == 2 and split["human"]["fail_rate"] == 1

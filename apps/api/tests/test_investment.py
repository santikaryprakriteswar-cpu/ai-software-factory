"""Investment mix: sustaining vs new products & features, plus SAFe Program Increments."""

import pytest

from app.integrations.jira_webhook import _to_task_fields

KEYS = (
    "deployment_frequency_per_week",
    "lead_time_hours",
    "change_fail_rate",
    "recovery_time_hours",
    "items_per_week",
    "cycle_days",
    "hours",
    "cost_usd",
    "cost_per_item_usd",
    "capacity_share",
    "ai_assisted_share",
)


@pytest.fixture()
def history(client):
    client.post("/ops/history")
    return client


def test_both_investment_types_get_dora_velocity_and_cost(history):
    r = history.get("/insights/investment").json()
    assert [t["id"] for t in r["types"]] == ["new", "sustaining"]
    for period in ("baseline", "current"):
        new, sus = r[period]["new"], r[period]["sustaining"]
        for k in KEYS:
            assert k in new and k in sus, k
        assert new["capacity_share"] + sus["capacity_share"] == pytest.approx(1, abs=0.002)
    # Storyline: AI shrinks sustaining effort, capacity moves to new products.
    assert (
        r["current"]["sustaining"]["capacity_share"] < r["baseline"]["sustaining"]["capacity_share"]
    )
    sus_rows = {c["kpi"]: c for c in r["compare"]["sustaining"]}
    assert sus_rows["lead_time_hours"]["improved"] is True
    assert len(r["months"]) >= 1 and "sustaining_capacity_share" in r["months"][0]


def test_freed_capacity_matches_the_business_value_screen(history):
    r = history.get("/insights/investment", params={"range": "12m"}).json()
    v = history.get("/ops/value", params={"range": "12m"}).json()["totals"]
    freed = r["freed"]
    # Every hour Claude Code saved is credited to exactly one investment type.
    assert freed["hours"] + freed["new_hours"] == pytest.approx(v["hours_saved"], abs=2)
    assert freed["hours"] > 0 and freed["engineer_weeks_per_month"] > 0


def test_program_increments_predictability_and_dependencies(history):
    pis = history.get("/insights/investment").json()["pis"]
    assert pis and pis[0]["id"].startswith("PI ")
    done = [p for p in pis if p["status"] == "done"]
    assert done and all(0 < p["predictability"] <= 1.2 for p in done)
    p = done[-1]
    assert p["committed"] > 0 and p["stretch"] > 0 and p["dependencies"] > 0
    # SAFe predictability counts value delivered by stretch objectives too.
    assert p["actual_bv_stretch"] > 0 and p["actual_bv"] >= p["actual_bv_stretch"]
    assert (
        p["dependencies_on_time"] + p["dependencies_late"] + p["dependencies_missed"]
        == p["dependencies"]
    )
    o = p["objective_list"][0]
    assert {"team", "title", "investment", "planned_bv", "actual_bv", "depends_on"} <= o.keys()
    # Predictability improves over the year as AI-assisted delivery matures.
    assert done[-1]["predictability"] > done[0]["predictability"]


def test_team_filter_narrows_objectives(history):
    all_ = history.get("/insights/investment").json()["pis"][0]["objectives"]
    one = history.get("/insights/investment", params={"team": "doctor"}).json()
    assert one["team"] == "Cirventis Doctor"
    assert 0 < one["pis"][0]["objectives"] < all_
    assert {o["team"] for o in one["pis"][0]["objective_list"]} == {"Cirventis Doctor"}


def test_jira_labels_and_time_tracking_feed_the_mix():
    f = _to_task_fields(
        {
            "key": "DOC-77",
            "fields": {
                "summary": "Upgrade to Node 24",
                "issuetype": {"name": "Task"},
                "labels": ["tech-debt"],
                "timespent": 5400,
                "status": {"statusCategory": {"key": "done"}},
            },
        }
    )
    assert f["kind"] == "upgrade" and f["effort_hours"] == 1.5


def test_ci_reports_the_change_type(client):
    r = client.post("/ops/deployments", json={"version": "1.2.3", "change_type": "sustaining"})
    assert r.status_code == 201
    bad = client.post("/ops/deployments", json={"version": "1.2.4", "change_type": "other"})
    assert bad.status_code == 422

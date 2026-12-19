"""Release Flow: Kanban for sustaining, the PI release train, and validation evidence."""

import pytest


@pytest.fixture()
def history(client):
    client.post("/ops/history")
    return client


def test_kanban_flow_for_sustaining(history):
    k = history.get("/release/flow").json()["kanban"]
    assert k["items"] > 0 and k["throughput_per_week"] > 0
    assert k["cycle_p50_days"] <= k["cycle_p85_days"] <= k["cycle_p95_days"]
    assert k["sle_percentile"] == 85 and k["sle_days"] == k["cycle_p85_days"]
    assert k["wip"] > 0 and set(k["by_kind"]) == {"bug", "upgrade", "ops"}
    assert sum(w["done"] for w in k["weeks"]) == k["items"]


def test_release_train_one_release_per_pi(history):
    f = history.get("/release/flow").json()
    rels = f["releases"]
    assert [r["version"] for r in rels][:2] == ["26.1.0", "26.2.0"]
    # SAFe: 12-week PIs (5 two-week iterations + IP), release on demand after code complete.
    pis = history.get("/insights/investment").json()["pis"]
    from datetime import date

    span = date.fromisoformat(pis[0]["to"]) - date.fromisoformat(pis[0]["from"])
    assert span.days + 1 == 84
    done = [r for r in rels if r["status"] == "released"]
    assert done and all(len(r["stages"]) == 4 for r in rels)
    assert all(s["status"] == "passed" for s in done[0]["stages"])
    # The storyline: IP stabilisation (the "hardening" anti-pattern) goes to ~0, releases land
    # sooner after code complete, and the pipeline assembles more of the evidence.
    assert done[-1]["ip_stabilization_days"] < done[0]["ip_stabilization_days"]
    assert done[-1]["days_cut_to_release"] < done[0]["days_cut_to_release"]
    assert all("hardening" not in r["status"] for r in rels)
    assert done[-1]["validation_doc_hours"] < done[0]["validation_doc_hours"]
    r = f["readiness"]
    if r:
        assert r["decision"] in ("ready", "on track", "blocked") and len(r["items"]) == 7


def test_evidence_pack_traces_requirements_to_approvals(history):
    ev = history.get("/release/26.2.0/evidence").json()
    s = ev["summary"]
    assert s["requirements"] > 0 and s["trace_coverage"] == 1.0
    assert s["approvals_signed"] == s["requirements"] and s["reviewed_share"] == 1.0
    row = ev["matrix"][0]
    assert row["requirement"].startswith("REQ-26.2-") and row["stories"]
    assert row["pull_requests"][0]["author"] != row["pull_requests"][0]["reviewer"]
    assert row["approval"]["e_signature"] is True
    # Same release, same evidence (deterministic).
    assert history.get("/release/26.2.0/evidence").json()["matrix"] == ev["matrix"]


def test_evidence_pack_downloads_as_a_validation_summary(history):
    r = history.get("/release/26.2.0/evidence.md")
    assert r.status_code == 200
    assert "validation-summary-cirventis-platform-26.2.0.md" in r.headers["content-disposition"]
    assert r.text.startswith("# Validation Summary Report: Cirventis Platform 26.2.0")
    assert "## 3. Traceability matrix" in r.text and "REQ-26.2-001" in r.text
    assert history.get("/release/99.9.0/evidence").status_code == 404

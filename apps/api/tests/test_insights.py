"""Business metrics follow the config storyline and every filter changes the numbers."""

import pytest


def _kpi(body: dict, kpi_id: str) -> dict:
    return next(k for k in body["kpis"] if k["id"] == kpi_id)


def test_meta_lists_filters_and_milestones(client):
    meta = client.get("/insights/meta").json()
    assert meta["organization"]["company"] == "Cirventis"
    assert {r["id"] for r in meta["ranges"]} >= {"30d", "90d", "12m"}
    assert meta["milestones"]


@pytest.mark.parametrize(
    ("path", "kpi", "filters"),
    [
        ("/insights/b2b", "orders", {"segment": "dme"}),
        ("/insights/b2b", "orders", {"region": "west"}),
        ("/insights/b2c", "visits", {"condition": "weight"}),
        ("/insights/b2c", "visits", {"payer": "selfpay"}),
        ("/insights/providers", "encounters", {"region": "southeast"}),
    ],
)
def test_filters_change_the_numbers(client, path, kpi, filters):
    base = _kpi(client.get(path, params={"range": "90d"}).json(), kpi)["value"]
    narrowed = _kpi(client.get(path, params={"range": "90d", **filters}).json(), kpi)["value"]
    assert narrowed != base


def test_range_changes_the_numbers_and_year_shows_gains(client):
    year = client.get("/insights/b2b", params={"range": "12m"}).json()
    month = client.get("/insights/b2b", params={"range": "30d"}).json()
    assert _kpi(year, "orders")["value"] != _kpi(month, "orders")["value"]
    assert _kpi(month, "orders")["improved"] is True
    assert _kpi(month, "turnaround")["improved"] is True


def test_overview_combines_business_and_engineering(client):
    o = client.get("/insights/overview").json()
    assert o["business"] and o["delivery"] and o["ai"]

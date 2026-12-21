"""Valuing real mutual-fund holdings at the latest price (MFapi is faked: no network)."""
from __future__ import annotations

from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.api import funds
from src.api.context import ScenarioContext
from src.api.main import create_app
from src.data.lifetable import LifeTable
from src.scenarios.bootstrap import BlockBootstrap
from src.scenarios.generators import BootstrapGenerator

FAKE = {
    122640: ("Parag Parikh Flexi Cap Fund - Regular Plan - Growth", "Equity Scheme - Flexi Cap Fund", "88.4767", "11-12-2026"),
    900001: ("HDFC Liquid Fund - Direct Plan - Growth", "Debt Scheme - Liquid Fund", "5000.00", "11-12-2026"),
    900002: ("ANGEL ONE GOLD ETF FOF - Direct Plan - Growth", "Fund of Funds Scheme (Domestic) - Fund of Funds Scheme (Domestic)", "20.5", "10-12-2026"),
    900003: ("Kotak Aggressive Hybrid Fund - Direct - Growth", "Hybrid Scheme - Aggressive Hybrid Fund", "40.0", "11-12-2026"),
    900004: ("ANGEL ONE NIFTY 50 INDEX FUND - Direct Plan - Growth", "Index Funds - Equity Funds", "30.0", "11-12-2026"),
    900005: ("Canara Robeco Gilt Advantage Fund - Direct Plan - Growth", "Income", "70.0", "11-12-2026"),
    900007: ("Old Liquid Fund - Direct - Growth", "Debt Scheme - Liquid Fund", "1200.0", "09-10-2014"),
    900008: ("Some Equity Fund - Direct - IDCW Payout", "Equity Scheme - Large Cap", "15.0", "11-12-2026"),
    900006: ("Dead Fund", "Equity Scheme - Large Cap", "0", "11-12-2026"),
}


@pytest.fixture(autouse=True)
def fake_mfapi(monkeypatch):
    calls = []
    monkeypatch.setattr(funds, "_today", lambda: date(2026, 12, 14))

    def get(url, params=None):
        calls.append(url)
        code = int(url.rstrip("/").split("/")[-2])
        if code not in FAKE:
            return {"status": "ERROR", "data": []}
        name, cat, nav, when = FAKE[code]
        return {"meta": {"scheme_name": name, "scheme_category": cat, "fund_house": "X"}, "data": [{"date": when, "nav": nav}], "status": "SUCCESS"}

    monkeypatch.setattr(funds, "_get", get)
    return calls


def test_classification_uses_category_and_name():
    assert funds.classify("Equity Scheme - Flexi Cap Fund", "Parag Parikh") == "equity"
    assert funds.classify("Debt Scheme - Liquid Fund", "HDFC Liquid") == "debt"
    assert funds.classify("Fund of Funds Scheme (Domestic) - x", "ANGEL ONE GOLD ETF FOF") == "gold"
    assert funds.classify("Index Funds - Equity Funds", "NIFTY 50 INDEX FUND") == "equity"
    assert funds.classify("Income", "Gilt Advantage Fund") == "debt"
    assert funds.classify("Hybrid Scheme - Aggressive Hybrid Fund", "Kotak Aggressive Hybrid") is None      # holds both: the user decides
    assert funds.classify("Formerly Known as IIFL Mutual Fund", "IDBI Liquid Fund Growth Direct") == "debt"  # category useless: the name decides
    assert funds.classify(None, None) is None


def test_value_is_units_times_latest_price_and_totals_by_class():
    out = funds.holdings([(122640, 1000.0), (900001, 10.0), (900002, 500.0), (900003, 100.0)])
    by = {h["code"]: h for h in out["holdings"]}
    assert by[122640]["value"] == pytest.approx(88476.7) and by[122640]["asset_class"] == "equity"
    assert out["totals"] == {"equity": pytest.approx(88476.7), "debt": pytest.approx(50000.0), "gold": pytest.approx(10250.0)}
    assert out["unclassified"] == pytest.approx(4000.0)                                   # the hybrid fund is left for the user to place
    assert out["total"] == pytest.approx(88476.7 + 50000 + 10250 + 4000)
    assert out["nav_dates"] == {"oldest": "2026-12-10", "newest": "2026-12-11"}


def test_the_same_fund_twice_is_fetched_once_and_both_lines_counted(fake_mfapi):
    out = funds.holdings([(122640, 100.0), (122640, 50.0)])
    assert len(fake_mfapi) == 1 and out["totals"]["equity"] == pytest.approx(150 * 88.4767)


def test_bad_inputs_are_refused():
    with pytest.raises(ValueError, match="at least one"):
        funds.holdings([])
    with pytest.raises(ValueError, match="at most 25"):
        funds.holdings([(i + 1, 1.0) for i in range(26)])
    with pytest.raises(ValueError, match="no price found"):
        funds.holdings([(777, 1.0)])
    with pytest.raises(ValueError, match="no usable price"):
        funds.holdings([(900006, 1.0)])


def test_upstream_trouble_is_reported_not_crashed(monkeypatch):
    def boom(url, params=None):
        raise funds.FundServiceError("down")
    monkeypatch.setattr(funds, "_get", boom)
    with pytest.raises(funds.FundServiceError):
        funds.holdings([(122640, 1.0)])


@pytest.fixture()
def client(joint, tmp_path):
    life = LifeTable("total", np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)]), is_placeholder=True)
    factory = lambda: (BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=4000), dict(generator="test"))
    app = create_app(lambda: ScenarioContext(life=life, generator_factory=factory), results_dir=tmp_path, rate_per_minute=0, assistant=None)
    with TestClient(app) as c:
        yield c


def test_endpoint_values_holdings_and_never_forwards_units(client, fake_mfapi):
    r = client.post("/api/funds/holdings", json={"items": [{"code": 122640, "units": 1234.5}, {"code": 900001, "units": 2}]})
    assert r.status_code == 200
    body = r.json()
    assert body["totals"]["equity"] == pytest.approx(1234.5 * 88.4767, rel=1e-6) and body["totals"]["debt"] == pytest.approx(10000.0)
    assert all("1234.5" not in url and "units" not in url for url in fake_mfapi)            # only scheme codes go upstream


def test_endpoint_validation_and_errors(client, monkeypatch):
    assert client.post("/api/funds/holdings", json={"items": []}).status_code == 422
    assert client.post("/api/funds/holdings", json={"items": [{"code": 122640, "units": -1}]}).status_code == 422
    assert client.post("/api/funds/holdings", json={"items": [{"code": 122640, "units": 1, "extra": 1}]}).status_code == 422
    assert client.post("/api/funds/holdings", json={"items": [{"code": 777, "units": 1}]}).status_code == 422
    monkeypatch.setattr(funds, "_get", lambda url, params=None: (_ for _ in ()).throw(funds.FundServiceError("The fund-data service could not be reached.")))
    r = client.post("/api/funds/holdings", json={"items": [{"code": 122640, "units": 1}]})
    assert r.status_code == 502 and "could not be reached" in r.json()["detail"]


def test_a_closed_fund_is_flagged_not_silently_valued():
    out = funds.holdings([(122640, 10.0), (900007, 5.0)])
    by = {h["code"]: h for h in out["holdings"]}
    assert by[900007]["stale"] is True and by[122640]["stale"] is False
    assert any("No recent price" in n and "Old Liquid Fund" in n for n in out["notes"])
    assert out["totals"]["debt"] == 0.0 and out["total"] == pytest.approx(10 * 88.4767, abs=0.01)      # the old price is not counted as today's value


def test_payout_plans_are_flagged_because_units_are_valued_as_growth():
    out = funds.holdings([(900008, 10.0), (122640, 1.0)])
    by = {h["code"]: h for h in out["holdings"]}
    assert by[900008]["payout_plan"] is True and by[122640]["payout_plan"] is False

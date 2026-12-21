import numpy as np
import pandas as pd
import pytest

from src.data import proxies as px


def test_parse_fred_csv_handles_missing_marker():
    text = "observation_date,X\n2020-01-01,1.5\n2020-02-01,.\n2020-03-01,2.5\n"
    s = px.parse_fred_csv(text, "X")
    assert list(s.values) == [1.5, 2.5]


def test_parse_fred_csv_rejects_html_page():
    with pytest.raises(px.ProxyUnavailable, match="manual_csv"):
        px.parse_fred_csv("<!DOCTYPE html><html>challenge</html>", "X")


def test_equity_proxy_adds_dividend_yield():
    idx = pd.date_range("2020-01-31", periods=3, freq="ME")
    r = px.equity_proxy_returns(pd.Series([100.0, 110.0, 110.0], index=idx), dividend_yield=0.12)
    assert r.iloc[0] == pytest.approx(0.10 + 0.01)
    assert r.iloc[1] == pytest.approx(0.0 + 0.01)


def test_gold_proxy_multiplies_price_and_fx():
    idx = pd.date_range("2020-01-31", periods=3, freq="ME")
    usd = pd.Series([1000.0, 1100.0, 1100.0], index=idx)
    fx = pd.Series([70.0, 70.0, 77.0], index=idx)
    r = px.gold_proxy_returns(usd, fx)
    assert r.iloc[0] == pytest.approx(0.10)
    assert r.iloc[1] == pytest.approx(0.10)


def test_calibrate_debt_proxy_recovers_known_parameters():
    rng = np.random.default_rng(1)
    idx = pd.date_range("2000-01-31", periods=120, freq="ME")
    y = pd.Series(7 + np.cumsum(rng.normal(0, 0.15, 120)), index=idx)   # yield in %
    true = px.debt_proxy_returns(y, duration=2.5, carry=0.9)
    fund = true.dropna() + rng.normal(0, 1e-4, len(true.dropna()))
    cal = px.calibrate_debt_proxy(fund, y)
    assert cal["duration"] == pytest.approx(2.5, abs=0.15)
    assert cal["carry"] == pytest.approx(0.9, abs=0.1)
    assert cal["r2"] > 0.95


def test_calibrate_carry_only_sets_zero_duration():
    idx = pd.date_range("2000-01-31", periods=60, freq="ME")
    y = pd.Series(6.0, index=idx)
    fund = pd.Series(1.1 * 0.06 / 12, index=idx)
    cal = px.calibrate_debt_proxy(fund, y, use_duration=False)
    assert cal["duration"] == 0.0 and cal["carry"] == pytest.approx(1.1)


def test_calibrate_needs_enough_overlap():
    idx = pd.date_range("2000-01-31", periods=10, freq="ME")
    with pytest.raises(px.ProxyUnavailable):
        px.calibrate_debt_proxy(pd.Series(0.005, index=idx), pd.Series(6.0, index=idx))


def test_get_level_prefers_manual_csv_and_respects_offline(tmp_path):
    csv = tmp_path / "y.csv"
    csv.write_text("date,value\n2020-01-31,6.5\n2020-02-29,6.4\n")
    spec = {"source": "fred", "id": "NOPE", "manual_csv": "y.csv"}
    s = px.get_level(spec, tmp_path, tmp_path / "proc", allow_download=False)
    assert list(s.values) == [6.5, 6.4]
    with pytest.raises(px.ProxyUnavailable):
        px.get_level({"source": "yahoo", "ticker": "^X"}, tmp_path, tmp_path / "proc", allow_download=False)
    with pytest.raises(px.ProxyUnavailable):
        px.get_level({"source": "csv", "path": "missing.csv"}, tmp_path, tmp_path / "proc")

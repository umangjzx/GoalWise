import json

import numpy as np
import pandas as pd
import pytest

from src.data.nav import adjust_unit_splits, load_nav, parse_nav_json

PAYLOAD = {
    "meta": {"scheme_code": 1, "scheme_name": "Test Fund"},
    "data": [
        {"date": "03-01-2023", "nav": "12.0"},   # MFapi lists newest first
        {"date": "02-01-2023", "nav": "11.0"},
        {"date": "02-01-2023", "nav": "11.5"},   # duplicate date -> keep last row
        {"date": "bad-date", "nav": "10.0"},
        {"date": "30-12-2022", "nav": "n/a"},
    ],
}


def test_parse_sorts_dedups_and_drops_bad_rows():
    meta, s = parse_nav_json(PAYLOAD)
    assert meta["scheme_name"] == "Test Fund"
    assert list(s.index) == [pd.Timestamp("2023-01-02"), pd.Timestamp("2023-01-03")]
    assert s.iloc[0] == 11.5 and s.iloc[1] == 12.0


def test_parse_empty_payload_raises():
    with pytest.raises(ValueError):
        parse_nav_json({"meta": {}, "data": []})


def test_load_nav_downloads_once_then_uses_cache(tmp_path):
    calls = []

    def fetcher(code):
        calls.append(code)
        return PAYLOAD

    raw, proc = tmp_path / "raw", tmp_path / "proc"
    a = load_nav(1, raw, proc, fetcher=fetcher)
    b = load_nav(1, raw, proc, fetcher=fetcher)
    assert calls == [1]
    pd.testing.assert_series_equal(a, b, check_names=False)
    assert json.loads((raw / "nav" / "1.json").read_text())["meta"]["scheme_code"] == 1
    load_nav(1, raw, proc, refresh=True, fetcher=fetcher)
    assert calls == [1, 1]


def test_load_nav_offline_without_cache_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_nav(9, tmp_path / "raw", tmp_path / "proc", allow_download=False)


def _series(values, start="2021-12-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_split_is_detected_and_history_adjusted():
    nav = _series([2000, 2010, 2020, 40.4, 40.6, 40.5])   # 50:1 split between day 3 and 4
    adj, events = adjust_unit_splits(nav)
    assert len(events) == 1 and events[0]["ratio"] == 50
    assert adj.iloc[-1] == nav.iloc[-1]
    assert adj.pct_change().abs().max() < 0.02             # no spurious -98% day


def test_consolidation_is_detected():
    nav = _series([10.0, 10.1, 100.5, 100.8])             # 1:10 consolidation
    adj, events = adjust_unit_splits(nav)
    assert len(events) == 1 and events[0]["ratio"] == pytest.approx(0.1)
    assert adj.pct_change().abs().max() < 0.02


def test_large_genuine_move_is_not_treated_as_split():
    nav = _series([100, 100, 88, 88.5])                   # -12% day: a crash, not a split
    adj, events = adjust_unit_splits(nav)
    assert events == []
    pd.testing.assert_series_equal(adj, nav)


def test_two_splits_compound():
    nav = _series([1000, 1000, 100, 100, 50, 50])         # 10:1 then 2:1
    adj, events = adjust_unit_splits(nav, min_ratio=2.0)
    assert [e["ratio"] for e in events] == [10, 2]
    assert np.allclose(adj.to_numpy(), 50.0)

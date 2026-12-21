"""End-to-end pipeline test on synthetic caches (no network)."""
import numpy as np
import pandas as pd
import pytest

from src.data.pipeline import build_dataset
from src.data.proxies import ProxyUnavailable


def _write(path, s, name="value"):
    path.parent.mkdir(parents=True, exist_ok=True)
    s.rename(name).to_frame().to_parquet(path)


@pytest.fixture
def cfg(tmp_path):
    rng = np.random.default_rng(7)
    proc = tmp_path / "processed"
    days = pd.bdate_range("2004-01-01", "2013-06-28")
    months = pd.date_range("1997-01-31", "2013-06-30", freq="ME")

    def nav(start, drift, vol):
        d = days[days >= start]
        return pd.Series(10 * np.cumprod(1 + rng.normal(drift, vol, len(d))), index=d)

    # funds start in different years; gold fund has a 10:1 split to exercise adjustment
    gold = nav("2007-03-01", 0.0004, 0.01)
    gold.loc[gold.index >= "2010-01-04"] /= 10
    for code, s in {1: nav("2006-04-03", 0.0004, 0.01), 2: nav("2006-04-03", 0.0002, 0.001), 3: gold}.items():
        _write(proc / "nav" / f"{code}.parquet", s, "nav")

    def level(start, drift, vol, base=100.0, freq_idx=months):
        i = freq_idx[freq_idx >= start]
        return pd.Series(base * np.cumprod(1 + rng.normal(drift, vol, len(i))), index=i)

    _write(proc / "proxies" / "yahoo_BSESN.parquet", level("1997-06-30", 0.008, 0.06))
    _write(proc / "proxies" / "yahoo_GC_F.parquet", level("2000-09-30", 0.008, 0.04))
    _write(proc / "proxies" / "fred_DEXINUS.parquet", level("1997-01-31", 0.002, 0.01, 40.0))
    _write(proc / "proxies" / "fred_IRSTCI01INM156N.parquet", pd.Series(6.0, index=months))
    _write(proc / "proxies" / "fred_INDCPIALLMINMEI.parquet", level("1997-01-31", 0.006, 0.002))
    return {
        "_root": str(tmp_path),
        "fy_end_month": 3,
        "plan_type": "regular",
        "sample_start": "1997-03",
        "paths": {"raw": "raw", "processed": "processed", "results": "results"},
        "funds": {
            "equity": {"regular": {"code": 1, "name": "E"}},
            "debt": {"regular": {"code": 2, "name": "D"}},
            "gold": {"regular": {"code": 3, "name": "G"}},
        },
        "proxies": {
            "equity": {"series": {"source": "yahoo", "ticker": "^BSESN"}, "dividend_yield": 0.013},
            "gold": {"usd": {"source": "yahoo", "ticker": "GC=F"}, "fx": {"source": "fred", "id": "DEXINUS"}},
            "debt": {
                "yield_10y": {"source": "csv", "path": "missing_10y.csv"},
                "short_rate": {"source": "fred", "id": "IRSTCI01INM156N"},
            },
        },
        "cpi": {"general_long": {"source": "fred", "id": "INDCPIALLMINMEI"}},
    }


def test_build_dataset_offline(cfg):
    ds = build_dataset(cfg, allow_download=False, asof="2013-07-15")
    assert list(ds.monthly_returns.columns) == ["equity", "debt", "gold"]
    # proxies extend history before each fund's first month
    assert ds.monthly_returns["equity"].first_valid_index() < pd.Timestamp("2006-04-30")
    eq_src = ds.source["equity"].dropna()
    assert eq_src.iloc[0] == "proxy" and eq_src.iloc[-1] == "fund"
    assert ds.monthly_returns["gold"].first_valid_index() < pd.Timestamp("2007-03-31")
    # the 10:1 split must not appear as a -90% month
    assert ds.monthly_returns["gold"].min() > -0.5
    assert any("unit split detected" in w for w in ds.warnings)
    # no 10y file -> carry-only fallback with a warning
    assert ds.debt_calibration is not None and ds.debt_calibration["duration"] == 0.0
    assert any("CARRY-ONLY" in w for w in ds.warnings)
    # partial last month (June 2013 incomplete as of 15 Jul? no: June is complete) -> July dropped
    assert ds.monthly_returns.index.max() == pd.Timestamp("2013-06-30")
    # annual tables are labelled by FY start year and contain only complete years
    assert ds.fy_returns.index.max() == 2012
    assert "general" in ds.fy_inflation and ds.fy_inflation.index.max() == 2012
    assert set(ds.splice_reports) == {"equity", "debt", "gold"}
    assert all(r.ok for r in ds.validation if r.name.startswith("monthly"))


def test_offline_without_cache_fails_loudly(cfg, tmp_path):
    (tmp_path / "processed" / "nav" / "1.parquet").unlink()
    with pytest.raises(FileNotFoundError):
        build_dataset(cfg, allow_download=False)


def test_missing_proxy_degrades_to_fund_only(cfg, tmp_path):
    (tmp_path / "processed" / "proxies" / "yahoo_BSESN.parquet").unlink()
    ds = build_dataset(cfg, allow_download=False, asof="2013-07-15")
    assert (ds.source["equity"].dropna() == "fund").all()
    assert any("equity: proxy unavailable" in w for w in ds.warnings)
    assert "equity" not in ds.splice_reports
    assert ProxyUnavailable  # imported for clarity of the failure mode being tested

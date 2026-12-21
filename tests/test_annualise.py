import numpy as np
import pandas as pd
import pytest

from src.data.annualise import (
    fy_inflation,
    fy_label,
    fy_returns,
    monthly_returns,
    splice_returns,
    to_month_end,
    trim_incomplete_month,
)


def month_ends(start, periods):
    return pd.date_range(start, periods=periods, freq="ME")


def test_to_month_end_takes_last_and_fills_one_gap():
    idx = pd.to_datetime(["2020-01-10", "2020-01-30", "2020-03-15"])
    out = to_month_end(pd.Series([1.0, 2.0, 3.0], index=idx))
    assert out["2020-01-31"] == 2.0
    assert out["2020-02-29"] == 2.0          # one-month gap forward-filled
    assert out["2020-03-31"] == 3.0


def test_trim_incomplete_month():
    s = pd.Series(1.0, index=month_ends("2026-09-30", 3))   # Sep, Oct, Nov
    assert trim_incomplete_month(s, "2026-11-15").index[-1] == pd.Timestamp("2026-10-31")
    assert trim_incomplete_month(s, "2026-11-30").index[-1] == pd.Timestamp("2026-11-30")


def test_fy_label_uses_start_year():
    idx = pd.DatetimeIndex(["2008-03-31", "2008-04-30", "2009-03-31"])
    assert list(fy_label(idx)) == [2007, 2008, 2008]


def test_fy_returns_compounds_twelve_months_and_drops_partial_years():
    idx = month_ends("2008-04-30", 14)                      # Apr 2008 .. May 2009
    r = pd.Series(0.01, index=idx)
    out = fy_returns(r)
    assert list(out.index) == [2008]                         # FY2009 only has 2 months
    assert out.iloc[0, 0] == pytest.approx(1.01**12 - 1)


def test_fy_inflation_is_march_to_march_labelled_by_start_year():
    idx = month_ends("2008-03-31", 25)                      # Mar 2008 .. Mar 2010
    cpi = pd.Series(np.arange(100.0, 125.0), index=idx)
    out = fy_inflation(cpi)
    assert list(out.index) == [2008, 2009]
    assert out.iloc[0, 0] == pytest.approx(112 / 100 - 1)    # Mar 2009 / Mar 2008
    assert out.iloc[1, 0] == pytest.approx(124 / 112 - 1)


def test_fy_inflation_gap_gives_nan_not_wrong_value():
    idx = pd.DatetimeIndex(["2008-03-31", "2010-03-31"])    # March 2009 missing
    out = fy_inflation(pd.Series([100.0, 120.0], index=idx))
    assert out.empty


def test_monthly_returns():
    s = pd.Series([100.0, 110.0, 99.0], index=month_ends("2020-01-31", 3))
    r = monthly_returns(s)
    assert r.iloc[0] == pytest.approx(0.10) and r.iloc[1] == pytest.approx(-0.10)


def test_splice_uses_proxy_before_fund_and_reports_overlap():
    idx = month_ends("2000-01-31", 60)
    rng = np.random.default_rng(0)
    proxy = pd.Series(rng.normal(0.01, 0.04, 60), index=idx)
    fund = (proxy.iloc[24:] - 0.001)                         # fund starts month 24, tracks proxy
    spliced, flags, rep = splice_returns(fund, proxy, "equity")
    assert len(spliced) == 60
    assert (flags.iloc[:24] == "proxy").all() and (flags.iloc[24:] == "fund").all()
    assert spliced.iloc[30] == fund.iloc[6]
    assert rep.n_overlap == 36
    assert rep.corr == pytest.approx(1.0)
    assert rep.mean_diff_ann == pytest.approx(-0.012)
    assert rep.tracking_error_ann == pytest.approx(0.0, abs=1e-12)


def test_splice_without_proxy_returns_fund_only():
    fund = pd.Series([0.01, 0.02], index=month_ends("2020-01-31", 2))
    spliced, flags, rep = splice_returns(fund, None, "debt")
    assert rep is None and (flags == "fund").all() and len(spliced) == 2

import numpy as np
import pandas as pd

from src.data.validate import summary_stats, validate_cpi, validate_monthly, validate_nav


def nav_series(n=600, start="2018-01-01"):
    idx = pd.bdate_range(start, periods=n)
    return pd.Series(100 * np.cumprod(1 + np.random.default_rng(0).normal(0.0003, 0.003, n)), index=idx)


def checks(rep, level=None):
    return {i.check for i in rep.issues if level is None or i.level == level}


def test_clean_nav_passes():
    s = nav_series()
    rep = validate_nav(s, "x", asof=s.index.max())
    assert rep.ok and checks(rep) == {"clean"}


def test_detects_jump_gap_stale_and_short_history():
    s = nav_series(120)
    s.iloc[50:] *= 1.5                                       # +50% jump
    s = s.drop(s.index[70:90])                               # > 10 day gap
    s.iloc[10:25] = s.iloc[10]                               # stale run of 15
    rep = validate_nav(s, "x", asof=s.index.max())
    assert {"large_move", "gap", "stale", "short_history"} <= checks(rep, "warn")


def test_non_positive_nav_is_an_error():
    s = nav_series()
    s.iloc[5] = 0.0
    rep = validate_nav(s, "x", asof=s.index.max())
    assert not rep.ok and "non_positive" in checks(rep, "error")


def test_empty_nav_is_an_error():
    assert not validate_nav(pd.Series(dtype=float), "x").ok


def test_stale_end_warning():
    rep = validate_nav(nav_series(), "x", asof=pd.Timestamp("2030-01-01"))
    assert "stale_end" in checks(rep, "warn")


def test_validate_monthly_flags_internal_gaps_and_extremes():
    idx = pd.date_range("2020-01-31", periods=10, freq="ME")
    df = pd.DataFrame({"a": 0.01, "b": 0.01}, index=idx)
    df.loc[idx[4], "a"] = np.nan
    df.loc[idx[6], "b"] = 0.8
    rep = validate_monthly(df, "m")
    assert {"missing_months", "extreme_month"} <= checks(rep, "warn")


def test_validate_cpi_flags_gap_and_jump():
    idx = pd.date_range("2020-01-31", periods=12, freq="ME").delete(5)
    s = pd.DataFrame({"general": np.linspace(100, 110, 11)}, index=idx)
    s.iloc[8, 0] = 150.0
    rep = validate_cpi(s)
    assert {"gap", "large_move"} <= checks(rep, "warn")


def test_summary_stats_values():
    df = pd.DataFrame({"a": [0.1, -0.1, 0.2, 0.0]})
    st = summary_stats(df)
    assert st.loc["a", "n"] == 4
    assert abs(st.loc["a", "mean"] - 0.05) < 1e-12

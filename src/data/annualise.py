"""Daily/monthly levels -> monthly returns -> Indian financial-year (Apr-Mar) returns and inflation.

Financial years are labelled by their **start** year: ``fy_start = 2008`` is 1 Apr 2008 to
31 Mar 2009. A plan that "starts in 2008" therefore experiences FY2008 first, and the
FY2008 return is the 31 Mar 2008 -> 31 Mar 2009 move. Inflation uses the same window
(March index to next March index) so returns and inflation line up.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


def to_month_end(s: pd.Series) -> pd.Series:
    """Last observation of each calendar month; at most one empty month is forward-filled."""
    m = s.dropna().sort_index().resample("ME").last()
    return m.ffill(limit=1)


def trim_incomplete_month(s: pd.Series, asof: pd.Timestamp | str | None = None) -> pd.Series:
    """Drop observations after the last *complete* month-end as of ``asof`` (default: today)."""
    t = pd.Timestamp(asof if asof is not None else pd.Timestamp.today()).normalize()
    cutoff = t if t == t + pd.offsets.MonthEnd(0) else t - pd.offsets.MonthEnd(1)
    return s[s.index <= cutoff]


def monthly_returns(level: pd.Series) -> pd.Series:
    """Simple month-on-month returns from a month-end level series."""
    return level.pct_change(fill_method=None).dropna()


def fy_label(index: pd.DatetimeIndex, fy_end_month: int = 3) -> np.ndarray:
    """Financial-year start year of each month-end date."""
    return np.where(index.month > fy_end_month, index.year, index.year - 1)


def fy_returns(monthly: pd.DataFrame | pd.Series, fy_end_month: int = 3) -> pd.DataFrame:
    """Compound monthly returns within each financial year; incomplete years become NaN."""
    df = monthly.to_frame() if isinstance(monthly, pd.Series) else monthly
    label = fy_label(df.index, fy_end_month)
    growth = (1.0 + df).groupby(label).prod() - 1.0
    counts = df.groupby(label).count()
    out = growth.where(counts == 12)
    out.index.name = "fy_start"
    return out.dropna(how="all")


def fy_inflation(index_monthly: pd.DataFrame | pd.Series, fy_end_month: int = 3) -> pd.DataFrame:
    """Point-to-point inflation, March index to next March index, labelled by FY start year."""
    df = index_monthly.to_frame() if isinstance(index_monthly, pd.Series) else index_monthly
    marks = df[df.index.month == fy_end_month].copy()
    marks.index = marks.index.year
    full = marks.reindex(range(int(marks.index.min()), int(marks.index.max()) + 1))
    infl = full.pct_change(fill_method=None)
    infl.index = infl.index - 1          # change ending March Y+1 belongs to FY starting Y
    infl.index.name = "fy_start"
    return infl.dropna(how="all")


@dataclass
class SpliceReport:
    """How well a proxy tracks the fund over their overlap (monthly returns)."""

    asset: str
    fund_start: str | None
    n_overlap: int
    corr: float
    mean_diff_ann: float       # (fund - proxy) annualised mean return, decimal
    tracking_error_ann: float  # annualised std of (fund - proxy)

    def as_dict(self) -> dict:
        return asdict(self)


def splice_returns(
    fund: pd.Series, proxy: pd.Series | None, asset: str = ""
) -> tuple[pd.Series, pd.Series, SpliceReport | None]:
    """Use the fund's returns where it exists, the proxy's before it starts.

    Returns ``(spliced_returns, source_flags, report)``; flags are ``'fund'`` or ``'proxy'``.
    The report compares fund and proxy on their common months.
    """
    fund = fund.dropna()
    if proxy is None or proxy.dropna().empty:
        return fund, pd.Series("fund", index=fund.index, name=asset), None
    proxy = proxy.dropna()
    f0 = fund.index.min()
    before = proxy[proxy.index < f0]
    spliced = pd.concat([before, fund]).sort_index()
    flags = pd.Series(["proxy"] * len(before) + ["fund"] * len(fund), index=spliced.index, name=asset)
    both = pd.concat([fund, proxy], axis=1, join="inner", keys=["fund", "proxy"]).dropna()
    if len(both) >= 3:
        diff = both["fund"] - both["proxy"]
        rep = SpliceReport(
            asset=asset,
            fund_start=str(f0.date()),
            n_overlap=len(both),
            corr=float(both["fund"].corr(both["proxy"])),
            mean_diff_ann=float(diff.mean() * 12),
            tracking_error_ann=float(diff.std(ddof=1) * np.sqrt(12)),
        )
    else:
        rep = SpliceReport(asset, str(f0.date()), len(both), float("nan"), float("nan"), float("nan"))
    return spliced, flags, rep

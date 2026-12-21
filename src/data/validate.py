"""Data validation: structured reports instead of silent cleaning."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Issue:
    level: str      # 'error' | 'warn' | 'info'
    check: str
    message: str


@dataclass
class ValidationReport:
    name: str
    issues: list[Issue] = field(default_factory=list)

    def add(self, level: str, check: str, message: str) -> None:
        self.issues.append(Issue(level, check, message))

    @property
    def ok(self) -> bool:
        return not any(i.level == "error" for i in self.issues)

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            [(self.name, i.level, i.check, i.message) for i in self.issues],
            columns=["series", "level", "check", "message"],
        )


def _fmt_dates(idx, limit: int = 5) -> str:
    items = [str(pd.Timestamp(d).date()) for d in list(idx)[:limit]]
    more = f" (+{len(idx) - limit} more)" if len(idx) > limit else ""
    return ", ".join(items) + more


def validate_nav(
    nav: pd.Series,
    name: str,
    *,
    max_daily_move: float = 0.10,
    max_gap_days: int = 10,
    stale_run: int = 10,
    min_obs: int = 500,
    asof: pd.Timestamp | None = None,
) -> ValidationReport:
    """Checks on a daily NAV series: sign, ordering, jumps, gaps, stale runs, length, freshness."""
    rep = ValidationReport(name)
    if nav.empty:
        rep.add("error", "empty", "no observations")
        return rep
    if (nav <= 0).any():
        rep.add("error", "non_positive", f"non-positive NAV on {_fmt_dates(nav.index[nav <= 0])}")
    if not nav.index.is_monotonic_increasing or nav.index.has_duplicates:
        rep.add("error", "index", "dates not strictly increasing")
    if len(nav) < min_obs:
        rep.add("warn", "short_history", f"only {len(nav)} observations (< {min_obs})")

    ret = nav.pct_change(fill_method=None).dropna()
    jumps = ret[ret.abs() > max_daily_move]
    if len(jumps):
        rep.add("warn", "large_move", f"{len(jumps)} daily moves above {max_daily_move:.0%}: {_fmt_dates(jumps.index)}")

    gaps = nav.index.to_series().diff().dt.days.dropna()
    big = gaps[gaps > max_gap_days]
    if len(big):
        rep.add("warn", "gap", f"{len(big)} gaps over {max_gap_days} days, e.g. before {_fmt_dates(big.index)}")

    flat = (nav.diff() == 0).to_numpy()
    longest = run = 0
    for v in flat:
        run = run + 1 if v else 0
        longest = max(longest, run)
    if longest >= stale_run:
        rep.add("warn", "stale", f"longest run of unchanged NAV is {longest} days")

    t = pd.Timestamp(asof if asof is not None else pd.Timestamp.today()).normalize()
    lag = (t - nav.index.max()).days
    if lag > 30:
        rep.add("warn", "stale_end", f"last NAV is {lag} days old ({nav.index.max().date()})")
    if not rep.issues:
        rep.add("info", "clean", f"{len(nav)} observations, {nav.index.min().date()} to {nav.index.max().date()}")
    return rep


def validate_monthly(df: pd.DataFrame, name: str, *, max_abs_move: float = 0.5, max_nan_share: float = 0.0) -> ValidationReport:
    """Checks on a monthly return table: NaNs inside the sample, extreme months, month sequence."""
    rep = ValidationReport(name)
    for col in df.columns:
        s = df[col]
        first, last = s.first_valid_index(), s.last_valid_index()
        if first is None:
            rep.add("error", "empty", f"{col}: no data")
            continue
        inner = s.loc[first:last]
        nan_share = inner.isna().mean()
        if nan_share > max_nan_share:
            rep.add("warn", "missing_months", f"{col}: {inner.isna().sum()} missing months inside {first.date()}..{last.date()}")
        extreme = inner[inner.abs() > max_abs_move]
        if len(extreme):
            rep.add("warn", "extreme_month", f"{col}: |monthly return| > {max_abs_move:.0%} on {_fmt_dates(extreme.index)}")
    if not rep.issues:
        rep.add("info", "clean", "no missing or extreme months")
    return rep


def validate_cpi(cpi: pd.DataFrame, name: str = "cpi", *, max_mom: float = 0.05) -> ValidationReport:
    """Checks on monthly CPI indices: positivity, month continuity, implausible monthly jumps."""
    rep = ValidationReport(name)
    for col in cpi.columns:
        s = cpi[col].dropna()
        if s.empty:
            rep.add("error", "empty", f"{col}: no data")
            continue
        if (s <= 0).any():
            rep.add("error", "non_positive", f"{col}: non-positive index values")
        expected = pd.date_range(s.index.min(), s.index.max(), freq="ME")
        missing = expected.difference(s.index)
        if len(missing):
            rep.add("warn", "gap", f"{col}: {len(missing)} missing months, e.g. {_fmt_dates(missing)}")
        mom = s.pct_change(fill_method=None).dropna()
        jumps = mom[mom.abs() > max_mom]
        if len(jumps):
            rep.add("warn", "large_move", f"{col}: month-on-month change above {max_mom:.0%} on {_fmt_dates(jumps.index)}")
    if not rep.issues:
        rep.add("info", "clean", "no gaps or jumps")
    return rep


def summary_stats(df: pd.DataFrame) -> pd.DataFrame:
    """Per-column n, mean, std, min, max, skew, excess kurtosis, and geometric mean (decimal returns)."""
    rows = {}
    for c in df.columns:
        s = df[c].dropna()
        rows[c] = {
            "n": len(s),
            "mean": s.mean(),
            "std": s.std(ddof=1),
            "min": s.min(),
            "max": s.max(),
            "skew": s.skew(),
            "excess_kurtosis": s.kurt(),
            "geo_mean": float(np.expm1(np.log1p(s).mean())) if (s > -1).all() else np.nan,
        }
    return pd.DataFrame(rows).T

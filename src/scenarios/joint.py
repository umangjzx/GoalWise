"""Joint monthly dataset of asset returns and inflation used to fit the scenario generators.

Columns are ``equity, debt, gold`` (monthly total returns) followed by ``infl_<series>``
(month-on-month CPI change). Only months where every column is available are kept, so the
sample starts when the youngest series (gold proxy, Sep 2000) begins and ends when the
shortest CPI series ends.

Backtests pass ``train_end`` so a generator is fitted only on data up to the plan start.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd

from src.data.pipeline import ASSETS, Dataset

ASSET_COLS = list(ASSETS)


def impute_spread(
    general: pd.Series, sub: pd.Series, seed: int = 0, block: int = 12, max_abs_spread: float = 0.04
) -> tuple[pd.Series, int]:
    """Monthly inflation of a sub-index on every month of ``general``: observed where available, else
    ``general + spread`` with the spread drawn from the observed history in ``block``-month runs.

    ``spread = sub - general`` (month-on-month). Months with ``|spread| > max_abs_spread`` are treated as
    index artefacts and kept out of the draw pool (e.g. the Jun 2013 jump in the housing index). Imputed
    spreads are independent of the asset returns, a deliberate simplification. Returns ``(series, n_imputed)``.
    """
    obs = sub.reindex(general.index)
    spread = (obs - general).dropna()
    if spread.empty:
        raise ValueError(f"{sub.name}: no overlap with the general index; cannot estimate a spread")
    pool = spread[spread.abs() <= max_abs_spread].to_numpy()
    rng = np.random.default_rng(seed)
    out = obs.copy()
    miss = out.isna().to_numpy()
    i = 0
    while i < len(out):
        if not miss[i]:
            i += 1
            continue
        j = i
        while j < len(out) and miss[j]:
            j += 1
        need = j - i
        draws = []
        while len(draws) < need:
            start = int(rng.integers(len(pool)))
            draws.extend(pool[(start + np.arange(block)) % len(pool)])
        out.iloc[i:j] = general.iloc[i:j].to_numpy() + np.array(draws[:need])
        i = j
    return out.rename(sub.name), int(miss.sum())


def build_joint_monthly(
    ds: Dataset,
    inflation_series: Sequence[str] = ("general",),
    train_start: str | pd.Timestamp | None = None,
    train_end: str | pd.Timestamp | None = None,
    subindex: str = "strict",
    seed: int = 0,
) -> pd.DataFrame:
    """Monthly ``[equity, debt, gold, infl_*]`` on the months where all are observed.

    ``subindex="strict"`` keeps only months where every requested CPI series exists (the sample then starts
    with the youngest sub-index). ``subindex="spread"`` keeps the long sample defined by assets and the
    general index and fills each missing sub-index month with ``general + spread`` (see :func:`impute_spread`).
    """
    missing = [s for s in inflation_series if s not in ds.cpi_monthly.columns]
    if missing:
        raise ValueError(f"CPI series not available: {missing}. Available: {list(ds.cpi_monthly.columns)}")
    if subindex not in ("strict", "spread"):
        raise ValueError("subindex must be 'strict' or 'spread'")
    infl = ds.cpi_monthly[list(inflation_series)].pct_change(fill_method=None)
    if subindex == "spread" and "general" in infl:
        base = infl["general"].dropna()
        for k, c in enumerate(c for c in infl.columns if c != "general"):
            infl[c] = impute_spread(base, infl[c], seed=seed + k)[0].reindex(infl.index)
    infl.columns = [f"infl_{c}" for c in infl.columns]
    df = ds.monthly_returns[ASSET_COLS].join(infl, how="inner").dropna()
    if train_start is not None:
        df = df[df.index >= pd.Timestamp(train_start) + pd.offsets.MonthEnd(0)]
    if train_end is not None:
        df = df[df.index <= pd.Timestamp(train_end) + pd.offsets.MonthEnd(0)]
    if df.empty:
        raise ValueError("No months left after applying train_start / train_end")
    return df


def augment_debt_proxy(
    df: pd.DataFrame, ds: Dataset, seed: int = 0
) -> tuple[pd.DataFrame, float]:
    """Restore the volatility the carry-only debt proxy lacks.

    In months where debt comes from the proxy, add independent normal noise with variance
    ``var(fund) - var(proxy)`` measured on their overlap. Returns ``(new_df, noise_sd)``.
    This is a modelling choice, not data; it keeps resampled pre-fund months from making
    debt look safer than the fund really was.
    """
    if "debt" not in ds.proxy_returns or "debt" not in ds.fund_returns:
        return df, 0.0
    both = pd.concat([ds.fund_returns["debt"], ds.proxy_returns["debt"]], axis=1, join="inner", keys=["f", "p"]).dropna()
    gap = float(both["f"].var(ddof=1) - both["p"].var(ddof=1))
    sd = float(np.sqrt(max(gap, 0.0)))
    out = df.copy()
    is_proxy = ds.source["debt"].reindex(out.index).eq("proxy")
    rng = np.random.default_rng(seed)
    out.loc[is_proxy, "debt"] += rng.normal(0.0, sd, int(is_proxy.sum()))
    return out, sd

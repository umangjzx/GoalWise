"""Data access for the backtest: look-ahead-free truncation, realised annual paths, generator fitting."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from src.data.pipeline import ASSETS, Dataset
from src.scenarios.bootstrap import BlockBootstrap, bayes_stein_means, shift_to_arithmetic_means
from src.scenarios.generators import BootstrapGenerator
from src.scenarios.joint import augment_debt_proxy, build_joint_monthly

SERIES = ("general", "education", "health", "housing")


def truncate_dataset(ds: Dataset, asof: str | pd.Timestamp) -> Dataset:
    """Copy of ``ds`` containing only months up to ``asof`` (month-end), so nothing after it can leak into a fit."""
    end = pd.Timestamp(asof) + pd.offsets.MonthEnd(0)

    def cut(x):
        return x.loc[:end] if hasattr(x, "loc") else x

    return replace(ds, monthly_returns=cut(ds.monthly_returns), source=cut(ds.source), fund_returns=cut(ds.fund_returns),
                   proxy_returns=cut(ds.proxy_returns), cpi_monthly=cut(ds.cpi_monthly))


def realised_paths(ds: Dataset) -> pd.DataFrame:
    """Annual (financial-year) realised outcomes indexed by FY start year: asset returns and inflation.

    Sub-index inflation is only published from FY2013; before that it falls back to general inflation.
    """
    infl = ds.fy_inflation.copy()
    for c in SERIES:
        if c not in infl:
            infl[c] = np.nan
        if c != "general":
            infl[c] = infl[c].fillna(infl["general"])
    return pd.concat([ds.fy_returns[list(ASSETS)], infl[list(SERIES)]], axis=1).dropna()


def usable_subindices(ds_t: Dataset, min_months: int = 36) -> list[str]:
    cpi = ds_t.cpi_monthly
    return [c for c in SERIES[1:] if c in cpi and cpi[c].dropna().size >= min_months]


def fit_generator(
    ds: Dataset, asof: str | pd.Timestamp, sc_cfg: dict, goal_specific: bool = True,
    target_annual: dict[str, float] | None = None, seed: int = 0, prior_weight: float = 1.0,
    bayes_stein: bool = False,
) -> tuple[BootstrapGenerator, list[str]]:
    """Fit the block-bootstrap generator on data up to ``asof`` only. Returns it and the inflation series used.

    Sub-index inflation is included only when the training window already holds at least 36 months of it
    (spread-over-general imputation for the earlier months, as in Stage 2); otherwise general inflation only.
    ``bayes_stein`` replaces the historical mean asset returns by their Bayes-Stein estimates from the same window.
    """
    ds_t = truncate_dataset(ds, asof)
    series = ["general"] + (usable_subindices(ds_t) if goal_specific else [])
    J = build_joint_monthly(ds_t, series, sc_cfg.get("train_start"), subindex="spread", seed=seed)
    if sc_cfg.get("augment_debt_noise", True):
        J, _ = augment_debt_proxy(J, ds_t, seed=seed)
    if bayes_stein:
        if target_annual:
            raise ValueError("bayes_stein and target_annual both set the mean returns; use one")
        J = shift_to_arithmetic_means(J, bayes_stein_means(J, list(ASSETS))[0])
    boot = BlockBootstrap.from_frame(J, sc_cfg.get("block_months", 12), target_annual=target_annual, prior_weight=prior_weight)
    return BootstrapGenerator(boot), series

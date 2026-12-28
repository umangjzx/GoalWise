"""Circular block bootstrap of monthly joint data, compounded to annual scenarios.

Resampling monthly blocks keeps within-block dependence (cross-asset and inflation
co-movement, short-run persistence). With ``block_months=12`` every simulated year is one
historical 12-month window (any start month) and years are independent of each other.
Annual returns are compounded from the resampled months, so the monthly sample (~300
observations) is used instead of the ~25 annual ones.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


def compound_annual(monthly: np.ndarray) -> np.ndarray:
    """``(P, 12H, d)`` monthly simple rates -> ``(P, H, d)`` annual compounded rates."""
    P, M, d = monthly.shape
    if M % 12:
        raise ValueError("number of months must be a multiple of 12")
    return np.prod(1.0 + monthly.reshape(P, M // 12, 12, d), axis=2) - 1.0


def rolling_annual(df: pd.DataFrame) -> pd.DataFrame:
    """Overlapping 12-month compounded windows of a monthly frame (historical annual benchmark)."""
    g = np.log1p(df)
    return np.expm1(g.rolling(12).sum()).dropna()


def mean_shift(df: pd.DataFrame, target_annual: dict[str, float], weight: float = 1.0) -> pd.DataFrame:
    """Shift monthly rates additively so the geometric annual mean of each named column moves to a target.

    Use it to impose a forward-looking return assumption instead of the historical mean. ``weight`` is the share of
    the target in the result: 1 imposes it, 0 leaves the history alone, 0.5 lands halfway between the sample's own
    geometric mean and the target (shrinkage towards a prior).
    """
    if not 0.0 <= weight <= 1.0:
        raise ValueError("weight must be between 0 and 1")
    out = df.copy()
    for col, tgt in target_annual.items():
        hist_m = float(np.expm1(np.log1p(df[col]).mean()))
        goal_m = (1.0 + (1.0 - weight) * ((1.0 + hist_m) ** 12 - 1.0) + weight * tgt) ** (1.0 / 12.0) - 1.0
        out[col] = df[col] + (goal_m - hist_m)
    return out


def _annual_windows(df: pd.DataFrame) -> np.ndarray:
    """Every circular 12-month window compounded to a year, ``(N, d)``: the exact distribution of a one-year draw
    from the block bootstrap with 12-month blocks."""
    X = df.to_numpy(float)
    N = len(X)
    return np.prod(1.0 + X[(np.arange(N)[:, None] + np.arange(12)[None, :]) % N], axis=1) - 1.0


def bayes_stein_means(df: pd.DataFrame, cols: list[str]) -> tuple[dict[str, float], float]:
    """Bayes-Stein estimate (Jorion, 1986) of the arithmetic mean annual return of ``cols``, and the shrinkage weight.

    The sample means are pulled towards the mean return of the minimum-variance mix by
    ``w = (n + 2) / ((n + 2) + T d' S^-1 d)`` (``n`` assets, ``T`` years of data, ``S`` the annual covariance, ``d``
    the gap between the sample means and that common value). Everything comes from ``df``, so there is no outside assumption.
    """
    A = _annual_windows(df[list(cols)])
    n, T = len(cols), len(df) / 12.0
    mu, inv, one = A.mean(0), np.linalg.inv(np.cov(A.T)), np.ones(len(cols))
    common = float(one @ inv @ mu / (one @ inv @ one))
    d = mu - common
    w = float((n + 2) / ((n + 2) + T * d @ inv @ d))
    return dict(zip(cols, (1.0 - w) * mu + w * common)), w


def shift_to_arithmetic_means(df: pd.DataFrame, target: dict[str, float], iters: int = 25) -> pd.DataFrame:
    """Add a constant to each named monthly column so its arithmetic mean annual return equals ``target``."""
    out = df.copy()
    for col, tgt in target.items():
        for _ in range(iters):
            gap = tgt - float(_annual_windows(out[[col]]).mean())
            if abs(gap) < 1e-10:
                break
            out[col] = out[col] + gap / 12.0
    return out


@dataclass
class BlockBootstrap:
    data: np.ndarray            # (N, d) monthly simple returns / inflation rates
    names: list[str]
    block_months: int = 12

    @classmethod
    def from_frame(cls, df: pd.DataFrame, block_months: int = 12, target_annual: dict[str, float] | None = None,
                   prior_weight: float = 1.0) -> "BlockBootstrap":
        if target_annual:
            df = mean_shift(df, target_annual, prior_weight)
        if block_months < 1 or block_months > len(df):
            raise ValueError("block_months must be between 1 and the sample length")
        return cls(df.to_numpy(float), list(df.columns), block_months)

    def simulate_monthly(self, n_paths: int, n_months: int, rng: np.random.Generator) -> np.ndarray:
        N, b = len(self.data), self.block_months
        n_blocks = -(-n_months // b)
        starts = rng.integers(0, N, size=(n_paths, n_blocks))
        idx = (starts[:, :, None] + np.arange(b)[None, None, :]) % N        # circular
        idx = idx.reshape(n_paths, n_blocks * b)[:, :n_months]
        return self.data[idx]

    def simulate_annual(self, n_paths: int, horizon: int, rng: np.random.Generator) -> np.ndarray:
        """``(n_paths, horizon, d)`` annual compounded rates."""
        return compound_annual(self.simulate_monthly(n_paths, 12 * horizon, rng))

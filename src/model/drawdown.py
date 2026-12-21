"""Retirement drawdown check: does a corpus last until death?

The planning model treats a retirement goal as a corpus to hold on the day withdrawals start: the withdrawal times
``retirement_factor`` (the present value, at the first withdrawal, of inflation-linked withdrawals weighted by survival
from the life table). That is an *average* over lifetimes and returns. This module checks it by simulation: draw a
death age from the life table and a path of annual returns and inflation from the same block bootstrap the plan uses,
withdraw a constant real amount at the start of every year the person is alive, and count how often the money runs out
first. Everything is in real terms (rupees of the retirement year, deflated by general CPI), so a withdrawal of 5 lakh
stays 5 lakh.

Assumptions, all visible in the output: the retirement portfolio is held at fixed weights and rebalanced every year;
withdrawals are in advance (the first one is at the start of the first retirement year, as in ``retirement_factor``);
no pension, annuity or other income; no tax on withdrawals; no bequest motive; the person's death age is drawn from
the all-persons life table, so it ignores sex and health.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from src.data.lifetable import LifeTable

DEFAULT_WEIGHTS = {"equity": 0.40, "debt": 0.50, "gold": 0.10}
ASSET_COLS = ("equity", "debt", "gold")


@dataclass
class DrawdownResult:
    corpus: float                       # starting corpus, real rupees
    withdrawal: float                   # yearly withdrawal, real rupees
    age: int                            # age at the first withdrawal
    paths: int
    ruin_prob: float                    # P(money runs out while still alive)
    ruin_age_median: float | None       # median age at which it runs out, among the paths that run out
    median_end_real: float              # median money left at death (real), over all paths
    p10_end_real: float
    mean_years_funded: float
    weights: dict = field(default_factory=dict)


def _real_returns(boot, n_paths: int, years: int, weights: dict, rng: np.random.Generator) -> np.ndarray:
    """``(n_paths, years)`` real portfolio returns for fixed weights, from the bootstrap (one inflation series)."""
    names = list(boot.names)
    if "infl_general" not in names:
        raise ValueError("the bootstrap has no general inflation column")
    A = boot.simulate_annual(n_paths, years, rng)                              # (n, years, d)
    w = np.array([weights.get(a, 0.0) for a in ASSET_COLS], float)
    if abs(w.sum() - 1.0) > 1e-6:
        raise ValueError("retirement weights must sum to 1")
    idx = [names.index(a) for a in ASSET_COLS]
    nominal = A[:, :, idx] @ w                                                 # rebalanced every year
    infl = A[:, :, names.index("infl_general")]
    return (1.0 + nominal) / (1.0 + infl) - 1.0


def simulate_drawdown(
    corpus: float, withdrawal: float, age: int, life: LifeTable, boot, weights: dict | None = None,
    n_paths: int = 4000, seed: int = 2026, _cache: dict | None = None,
) -> DrawdownResult:
    """Simulate ``n_paths`` retirements. Common random numbers: the same seed gives the same death ages and returns,
    so results for different corpora are directly comparable (and monotone in the corpus)."""
    weights = dict(weights or DEFAULT_WEIGHTS)
    if withdrawal <= 0:
        raise ValueError("withdrawal must be positive")
    rng = np.random.default_rng(seed)
    # years alive after the first withdrawal: a person who dies during age ``a`` needs withdrawals k = 0 .. a - age
    death = life.sample_death_age(age, rng, size=n_paths)
    need_years = (death - age + 1).astype(int)
    years = int(need_years.max())
    R = _real_returns(boot, n_paths, years, weights, rng)
    W = np.full(n_paths, float(corpus))
    alive = np.ones(n_paths, bool)
    ruined = np.zeros(n_paths, bool)
    ruin_k = np.full(n_paths, -1)
    funded = np.zeros(n_paths)
    for k in range(years):
        needs = alive & (k < need_years)
        short = needs & (W < withdrawal - 1e-9)
        newly = short & ~ruined
        ruin_k[newly] = k
        ruined |= short
        pay = needs & ~ruined
        funded[pay] += 1
        W = np.where(pay, (W - withdrawal) * (1.0 + R[:, k]), W)
        W = np.where(ruined, 0.0, W)
        alive = alive & (k + 1 < need_years)
    end = np.where(ruined, 0.0, W)
    rk = ruin_k[ruined]
    return DrawdownResult(
        corpus=float(corpus), withdrawal=float(withdrawal), age=int(age), paths=int(n_paths),
        ruin_prob=float(ruined.mean()),
        ruin_age_median=float(age + np.median(rk)) if rk.size else None,
        median_end_real=float(np.median(end)), p10_end_real=float(np.quantile(end, 0.10)),
        mean_years_funded=float(funded.mean()), weights=weights)


def corpus_for_success(
    target_ruin: float, withdrawal: float, age: int, life: LifeTable, boot, weights: dict | None = None,
    n_paths: int = 4000, seed: int = 2026, tol: float = 0.005,
) -> float:
    """Smallest starting corpus (real rupees) with a ruin probability of at most ``target_ruin``, by bisection on the
    corpus (the ruin probability falls as the corpus rises, because the random draws are shared)."""
    lo, hi = 0.0, withdrawal * 80.0
    if simulate_drawdown(hi, withdrawal, age, life, boot, weights, n_paths, seed).ruin_prob > target_ruin:
        return float("inf")
    while (hi - lo) / hi > tol:
        mid = 0.5 * (lo + hi)
        if simulate_drawdown(mid, withdrawal, age, life, boot, weights, n_paths, seed).ruin_prob <= target_ruin:
            hi = mid
        else:
            lo = mid
    return float(hi)


def retirement_check(
    goal_target: float, retirement_factor: float, age_at_retirement: int, life: LifeTable, boot,
    weights: dict | None = None, shares: tuple = (0.6, 0.8, 1.0, 1.2), n_paths: int = 4000, seed: int = 2026,
) -> dict:
    """The table shown with a plan: ruin probability for several corpus levels relative to the model's corpus
    (``target * retirement_factor``), and the corpus needed for 90% and 95% confidence, as a share of it."""
    model_corpus = goal_target * retirement_factor
    rows = []
    for s in shares:
        r = simulate_drawdown(s * model_corpus, goal_target, age_at_retirement, life, boot, weights, n_paths, seed)
        rows.append(dict(corpus_share=float(s), corpus=r.corpus, ruin_prob=r.ruin_prob, ruin_age_median=r.ruin_age_median,
                         median_end_real=r.median_end_real))
    need90 = corpus_for_success(0.10, goal_target, age_at_retirement, life, boot, weights, n_paths, seed)
    need95 = corpus_for_success(0.05, goal_target, age_at_retirement, life, boot, weights, n_paths, seed)
    return dict(
        withdrawal=float(goal_target), age=int(age_at_retirement), model_corpus=float(model_corpus),
        weights=dict(weights or DEFAULT_WEIGHTS), paths=int(n_paths), rows=rows,
        corpus_for_90=float(need90), corpus_for_95=float(need95),
        share_for_90=float(need90 / model_corpus) if model_corpus > 0 else None,
        share_for_95=float(need95 / model_corpus) if model_corpus > 0 else None,
        expected_life_years=float(life.expected_remaining_life(age_at_retirement)))

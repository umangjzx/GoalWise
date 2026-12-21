"""Checks of generated scenarios and trees against historical moments."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .generators import AnnualGenerator
from .tree import ScenarioTree


def annual_moments(df: pd.DataFrame) -> pd.DataFrame:
    """Mean, std, skew, excess kurtosis and 5%/95% quantiles of annual rates, one row per column."""
    return pd.DataFrame(
        {
            "mean": df.mean(),
            "std": df.std(ddof=1),
            "skew": df.skew(),
            "ex_kurt": df.kurt(),
            "q05": df.quantile(0.05),
            "q95": df.quantile(0.95),
        }
    )


def compare_moments(sims: dict[str, pd.DataFrame], hist: pd.DataFrame) -> pd.DataFrame:
    """Long table of moments for the historical benchmark and each simulator, indexed by (source, series)."""
    parts = {"historical": annual_moments(hist)}
    parts.update({k: annual_moments(v) for k, v in sims.items()})
    return pd.concat(parts, names=["source", "series"])


def corr_distance(sim: pd.DataFrame, hist: pd.DataFrame) -> float:
    """Largest absolute difference between the two correlation matrices."""
    return float(np.abs(sim.corr().to_numpy() - hist.corr().to_numpy()).max())


def tree_moment_report(tree: ScenarioTree, generator: AnnualGenerator) -> pd.DataFrame:
    """How closely each stage's child distributions match the generator's conditional moments.

    For every branching stage: the worst absolute error in the conditional means, and the
    relative Frobenius error of the conditional covariances (averaged and worst over parents).
    """
    rows = []
    for t in range(1, tree.n_stages + 1):
        b = tree.branching[t - 1]
        if b < 2:
            continue
        ch, pr = tree.children(t), tree.child_probs(t)
        par_state = tree.state[t - 1]
        mean_err, cov_err = [], []
        for j in range(len(ch)):
            tm, tc = generator.target_moments(int(par_state[j]))
            m = pr[j] @ ch[j]
            D = ch[j] - m
            c = (D * pr[j][:, None]).T @ D
            mean_err.append(np.abs(m - tm).max())
            cov_err.append(np.linalg.norm(c - tc) / np.linalg.norm(tc))
        rows.append(dict(stage=t, branching=b, max_mean_err=float(np.max(mean_err)),
                         mean_cov_err=float(np.mean(cov_err)), worst_cov_err=float(np.max(cov_err))))
    return pd.DataFrame(rows)


def tree_marginals(tree: ScenarioTree) -> pd.DataFrame:
    """Probability-weighted mean and std of each stage's annual rates across the whole tree."""
    rows = []
    for t in range(1, tree.n_stages + 1):
        w = tree.node_prob(t)
        v = tree.values[t]
        m = w @ v
        s = np.sqrt(w @ (v - m) ** 2)
        rows.append({"stage": t, **{f"mean_{n}": m[i] for i, n in enumerate(tree.names)},
                     **{f"std_{n}": s[i] for i, n in enumerate(tree.names)}})
    return pd.DataFrame(rows)

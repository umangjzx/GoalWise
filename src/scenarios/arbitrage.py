"""No-arbitrage check (and minimal repair) for the one-period branches of a scenario tree.

At a node with children ``s = 1..n``, probabilities ``p_s`` and gross asset returns ``R[s, i] = 1 + r_i``,
a *one-period arbitrage* is a zero-cost portfolio ``theta`` (``sum(theta) = 0``, every asset priced at 1)
whose payoff ``R @ theta`` is non-negative in every child and positive in at least one. By the
fundamental theorem of asset pricing none exists iff there are strictly positive state prices ``q`` with
``R.T @ q = 1``. We test with a linear program per node.

With fewer children than assets a node is generically *not* arbitrage-free (3 assets, 2 children: the
assets' return vectors cannot all be priced consistently), so such nodes are reported separately as
under-determined rather than as data errors. Single-child nodes are skipped (they always admit arbitrage).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from .tree import ScenarioTree


def node_arbitrage(R: np.ndarray, p: np.ndarray, tol: float = 1e-9) -> tuple[bool, float]:
    """``(has_arbitrage, max expected payoff of a zero-cost, never-losing long-short portfolio)``."""
    n, m = R.shape
    res = linprog(
        c=-(p @ R),
        A_ub=-R,
        b_ub=np.zeros(n),
        A_eq=np.ones((1, m)),
        b_eq=[0.0],
        bounds=[(-1.0, 1.0)] * m,
        method="highs",
    )
    gain = float(-res.fun) if res.status == 0 else 0.0
    return gain > tol, gain


def has_dominance(R: np.ndarray) -> bool:
    """True if some asset pays at least as much as another in every child and strictly more in one.

    This is the part of arbitrage a *long-only* investor (no short selling, no borrowing) can exploit
    directly: the dominated asset is never worth holding at that node. Pairwise check only.
    """
    m = R.shape[1]
    for i in range(m):
        for j in range(m):
            if i != j and (R[:, i] >= R[:, j]).all() and (R[:, i] > R[:, j]).any():
                return True
    return False


def check_tree(tree: ScenarioTree, tol: float = 1e-9) -> pd.DataFrame:
    """Per-stage arbitrage report over all branching nodes (asset columns only).

    ``share`` is the fraction of nodes admitting a (long-short) arbitrage; ``dominance_share`` the fraction
    where one asset dominates another (the long-only version).
    """
    rows = []
    a = tree.n_assets
    for t in range(1, tree.n_stages + 1):
        b = tree.branching[t - 1]
        if b < 2:
            rows.append(dict(stage=t, branching=b, parents=0, arbitrage=0, share=np.nan, dominance_share=np.nan,
                             max_gain=np.nan, under_determined=False, skipped=True))
            continue
        ch = 1.0 + tree.children(t)[:, :, :a]
        pr = tree.child_probs(t)
        res = [node_arbitrage(ch[j], pr[j], tol) for j in range(len(ch))]
        flags = np.array([r[0] for r in res])
        gains = np.array([r[1] for r in res])
        dom = np.array([has_dominance(ch[j]) for j in range(len(ch))])
        rows.append(
            dict(stage=t, branching=b, parents=len(ch), arbitrage=int(flags.sum()), share=float(flags.mean()),
                 dominance_share=float(dom.mean()), max_gain=float(gains.max()), under_determined=b < a, skipped=False)
        )
    return pd.DataFrame(rows)


def repair_node(
    R: np.ndarray,
    p: np.ndarray,
    c_grid: np.ndarray | None = None,
    gamma_grid: np.ndarray | None = None,
    min_gross: float = 0.05,
    min_price_ratio: float = 1e-3,
) -> tuple[np.ndarray, dict]:
    """Smallest probability-weighted change to gross returns ``R`` that makes the node arbitrage-free.

    Search over positive state prices ``q_s = c * p_s * k_s`` with ``k_s ∝ exp(-gamma * z_s)`` (``z`` = standardised
    return of the first asset, so bad-equity states are priced higher) and project ``R`` onto
    ``{R~ : R~.T @ q = 1}`` in the ``p``-weighted norm. The projection is closed form, so the (c, gamma) grid
    search is cheap. Returns ``(R_repaired, info)``; ``info['repaired']`` is False if no candidate kept every gross
    return above ``min_gross``.
    """
    n, m = R.shape
    c_grid = np.linspace(0.80, 1.0, 21) if c_grid is None else c_grid
    gamma_grid = np.concatenate([[0.0], np.logspace(-1, 2, 40)]) if gamma_grid is None else gamma_grid
    z = R[:, 0] - p @ R[:, 0]
    sd = np.sqrt(p @ z**2)
    z = z / sd if sd > 1e-12 else np.zeros(n)
    k = np.exp(-np.outer(gamma_grid, z))
    k = k / (k * p).sum(1, keepdims=True)
    q = c_grid[:, None, None] * p[None, None, :] * k[None, :, :]            # (C, G, n)
    denom = (q**2 / p).sum(2)                                                # (C, G)
    lam = (1.0 - np.einsum("cgn,nm->cgm", q, R)) / denom[..., None]          # (C, G, m)
    dist = (lam**2).sum(2) * denom
    for flat in np.argsort(dist, axis=None):
        ci, gi = divmod(int(flat), len(gamma_grid))
        if q[ci, gi].min() < min_price_ratio * q[ci, gi].max():
            continue                      # a (near-)zero state price would not be strictly positive
        Rn = R + (q[ci, gi] / p)[:, None] * lam[ci, gi][None, :]
        if Rn.min() >= min_gross:
            return Rn, dict(repaired=True, distance=float(dist[ci, gi]), c=float(c_grid[ci]), gamma=float(gamma_grid[gi]),
                            max_change=float(np.abs(Rn - R).max()))
    return R, dict(repaired=False, distance=np.nan, c=np.nan, gamma=np.nan, max_change=0.0)


def repair_tree(tree: ScenarioTree) -> tuple[ScenarioTree, pd.DataFrame]:
    """Repair every branching node of ``tree``; returns the new tree and per-stage repair statistics."""
    a = tree.n_assets
    new_values = [v.copy() for v in tree.values]
    rows = []
    for t in range(1, tree.n_stages + 1):
        b = tree.branching[t - 1]
        if b < 2:
            continue
        ch = new_values[t].reshape(-1, b, len(tree.names))
        pr = tree.child_probs(t)
        infos = []
        for j in range(len(ch)):
            Rn, info = repair_node(1.0 + ch[j, :, :a], pr[j])
            ch[j, :, :a] = Rn - 1.0
            infos.append(info)
        df = pd.DataFrame(infos)
        rows.append(dict(stage=t, branching=b, parents=len(ch), repaired_share=float(df["repaired"].mean()),
                         mean_max_change=float(df["max_change"].mean()), worst_change=float(df["max_change"].max())))
    out = tree.with_values(new_values)
    out.meta["repaired"] = True
    return out, pd.DataFrame(rows)

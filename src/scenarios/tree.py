"""Scenario tree for the multistage model: structure, moment matching, construction.

Stage 0 is the root (today). Stage ``t`` (1..T) holds the outcomes realised during year ``t``;
``values[t][i]`` is the vector ``[equity, debt, gold, infl_*]`` of annual simple rates on arriving at
node ``i`` of stage ``t``. Children of parent ``j`` occupy ``[j*b_t, (j+1)*b_t)``, so a stage's
values reshape to ``(n_parents, b_t, d)``.

Stages with ``b_t = 1`` are not branching: each node gets one random draw (a Monte Carlo path),
which is how long horizons stay tractable (e.g. branching ``[5,4,3,2,2,1,1,...]``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np
import pandas as pd

from .generators import AnnualGenerator


def match_moments(
    X: np.ndarray, p: np.ndarray, target_mean: np.ndarray, target_cov: np.ndarray, eig_floor: float = 1e-12
) -> np.ndarray:
    """Affinely transform the sample ``X`` (n points, probabilities ``p``) to hit target moments.

    The weighted mean becomes ``target_mean`` exactly. The weighted covariance becomes ``target_cov`` exactly
    when ``n - 1 >= rank(target_cov)``; with fewer points it becomes the best rank-``(n-1)`` approximation
    (the leading principal components of the target). Skewness and kurtosis are not matched.
    """
    n, d = X.shape
    if n == 1:
        return X.copy()
    p = np.asarray(p, float) / np.sum(p)
    Xc = X - p @ X
    w, V = np.linalg.eigh(target_cov)
    o = np.argsort(w)[::-1]
    w, V = w[o], V[:, o]
    k = int(min(n - 1, int((w > eig_floor).sum())))
    Vk, Lk = V[:, :k], w[:k]
    Z = Xc @ Vk / np.sqrt(Lk)
    rng = np.random.default_rng(0)
    for attempt in range(8):
        C = (Z * p[:, None]).T @ Z
        ev, U = np.linalg.eigh(C)
        if ev.min() > 1e-8 * max(ev.max(), 1e-300):
            break
        # degenerate sample (e.g. duplicate bootstrap draws): perturb, re-centre, retry
        Z = Z + 0.05 * (attempt + 1) * rng.standard_normal(Z.shape)
        Z = Z - p @ Z
    else:
        raise np.linalg.LinAlgError("could not build a non-degenerate sample for moment matching")
    Zt = Z @ (U @ np.diag(ev**-0.5) @ U.T)
    return target_mean + (Zt * np.sqrt(Lk)) @ Vk.T


@dataclass
class ScenarioTree:
    names: list[str]
    n_assets: int
    branching: list[int]
    parent: list[np.ndarray]     # parent[t][i] = parent index in stage t-1 (parent[0] unused)
    prob: list[np.ndarray]       # conditional probability given the parent
    values: list[np.ndarray]     # values[t]: (n_t, d) annual rates; values[0] is empty
    state: list[np.ndarray]      # generator state at each node (state[0] = [root_state])
    meta: dict = field(default_factory=dict)

    @property
    def n_stages(self) -> int:
        return len(self.branching)

    def n_nodes(self, t: int) -> int:
        return len(self.prob[t])

    def node_prob(self, t: int) -> np.ndarray:
        """Unconditional probability of each node at stage ``t``."""
        if t == 0:
            return np.ones(1)
        return self.prob[t] * self.node_prob(t - 1)[self.parent[t]]

    def path_values(self, t: int | None = None) -> np.ndarray:
        """``(n_t, t, d)``: annual outcome vectors along the path to each node of stage ``t`` (default: leaves)."""
        t = self.n_stages if t is None else t
        out = np.empty((self.n_nodes(t), t, len(self.names)))
        idx = np.arange(self.n_nodes(t))
        for s in range(t, 0, -1):
            out[:, s - 1, :] = self.values[s][idx]
            idx = self.parent[s][idx]
        return out

    def children(self, t: int) -> np.ndarray:
        """Values of stage ``t`` shaped ``(n_parents, b_t, d)``."""
        b = self.branching[t - 1]
        return self.values[t].reshape(-1, b, len(self.names))

    def child_probs(self, t: int) -> np.ndarray:
        return self.prob[t].reshape(-1, self.branching[t - 1])

    def with_values(self, new_values: list[np.ndarray]) -> "ScenarioTree":
        return ScenarioTree(self.names, self.n_assets, self.branching, self.parent, self.prob, new_values, self.state, dict(self.meta))

    def summary(self) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "stage": range(1, self.n_stages + 1),
                "branching": self.branching,
                "nodes": [self.n_nodes(t) for t in range(1, self.n_stages + 1)],
            }
        )


def build_tree(
    generator: AnnualGenerator,
    branching: Sequence[int],
    rng: np.random.Generator,
    match: bool = True,
    root_state: int | None = None,
) -> ScenarioTree:
    """Sample a scenario tree with the given per-stage branching; optionally moment-match every node's children.

    Children are equally likely. Matching targets are the generator's conditional mean and covariance for the
    parent's state. Nodes with a single child are not matched.
    """
    branching = [int(b) for b in branching]
    if any(b < 1 for b in branching):
        raise ValueError("branching factors must be >= 1")
    d = len(generator.names)
    root = generator.initial_state() if root_state is None else root_state
    parent, prob, values, state = [np.empty(0, int)], [np.ones(1)], [np.empty((0, d))], [np.array([root], dtype=int)]
    for b in branching:
        prev = state[-1]
        n_par = len(prev)
        vals = np.empty((n_par * b, d))
        nxt = np.empty(n_par * b, dtype=int)
        for s in np.unique(prev):
            rows = np.flatnonzero(prev == s)
            X, ns = generator.sample(int(s), len(rows) * b, rng)
            X = X.reshape(len(rows), b, d)
            if match and b >= 2:
                mean, cov = generator.target_moments(int(s))
                p = np.full(b, 1.0 / b)
                X = np.stack([match_moments(X[j], p, mean, cov) for j in range(len(rows))])
            slots = (rows[:, None] * b + np.arange(b)[None, :]).ravel()
            vals[slots] = X.reshape(-1, d)
            nxt[slots] = ns
        parent.append(np.repeat(np.arange(n_par), b))
        prob.append(np.full(n_par * b, 1.0 / b))
        values.append(vals)
        state.append(nxt)
    return ScenarioTree(list(generator.names), 3, branching, parent, prob, values, state, {"matched": match})

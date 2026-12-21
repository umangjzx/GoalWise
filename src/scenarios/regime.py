"""Gaussian hidden-Markov (regime-switching) model for monthly joint returns and inflation.

Fitted by EM (Baum-Welch) in log space with several k-means initialisations. States are
ordered by equity variance so state 0 is the calm regime. Simulation produces monthly
paths that are compounded to annual scenarios, with the regime evolving month by month.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.linalg import solve_triangular
from scipy.special import logsumexp


@dataclass
class RegimeModel:
    names: list[str]
    pi: np.ndarray               # (K,) initial state distribution
    A: np.ndarray                # (K,K) monthly transition matrix, rows sum to 1
    means: np.ndarray            # (K,d) monthly means
    covs: np.ndarray             # (K,d,d) monthly covariances
    loglik: float
    n_obs: int
    gamma: np.ndarray = field(repr=False, default=None)   # (N,K) smoothed state probabilities
    filtered_last: np.ndarray = field(repr=False, default=None)  # (K,) P(state at last month | data)

    @property
    def K(self) -> int:
        return len(self.pi)

    @property
    def n_params(self) -> int:
        K, d = self.K, self.means.shape[1]
        return (K - 1) + K * (K - 1) + K * d + K * d * (d + 1) // 2

    @property
    def bic(self) -> float:
        return -2.0 * self.loglik + self.n_params * np.log(self.n_obs)

    @property
    def aic(self) -> float:
        return -2.0 * self.loglik + 2.0 * self.n_params

    def stationary(self) -> np.ndarray:
        w, v = np.linalg.eig(self.A.T)
        s = np.real(v[:, np.argmin(np.abs(w - 1.0))])
        s = np.abs(s)
        return s / s.sum()

    def expected_duration(self) -> np.ndarray:
        """Expected months a regime lasts once entered."""
        return 1.0 / np.maximum(1.0 - np.diag(self.A), 1e-12)

    @property
    def last_state(self) -> int:
        return int(np.argmax(self.filtered_last))

    def simulate_monthly(
        self,
        n_paths: int,
        n_months: int,
        rng: np.random.Generator,
        start_state: int | np.ndarray | None = None,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Monthly paths ``(P, M, d)``, the state used each month ``(P, M)``, and the state after the last month ``(P,)``.

        ``start_state`` is a state index, an array of indices, or ``None`` to draw from the stationary distribution.
        """
        K, d = self.K, self.means.shape[1]
        if start_state is None:
            s = rng.choice(K, size=n_paths, p=self.stationary())
        else:
            s = np.broadcast_to(np.asarray(start_state, dtype=int), (n_paths,)).copy()
        chols = [np.linalg.cholesky(c) for c in self.covs]
        cumA = np.cumsum(self.A, axis=1)
        X = np.empty((n_paths, n_months, d))
        S = np.empty((n_paths, n_months), dtype=int)
        for m in range(n_months):
            Z = rng.standard_normal((n_paths, d))
            for k in range(K):
                mask = s == k
                if mask.any():
                    X[mask, m] = self.means[k] + Z[mask] @ chols[k].T
            S[:, m] = s
            u = rng.random(n_paths)
            s = np.minimum((u[:, None] > cumA[s]).sum(axis=1), K - 1)
        return np.maximum(X, -0.95), S, s

    def simulate_annual(
        self, n_paths: int, horizon: int, rng: np.random.Generator, start_state=None
    ) -> np.ndarray:
        from .bootstrap import compound_annual

        X, _, _ = self.simulate_monthly(n_paths, 12 * horizon, rng, start_state)
        return compound_annual(X)


# --- EM ----------------------------------------------------------------------------------
def _log_emission(X: np.ndarray, means: np.ndarray, covs: np.ndarray) -> np.ndarray:
    N, d = X.shape
    K = len(means)
    out = np.empty((N, K))
    for k in range(K):
        L = np.linalg.cholesky(covs[k])
        y = solve_triangular(L, (X - means[k]).T, lower=True)
        out[:, k] = -0.5 * (d * np.log(2 * np.pi) + 2 * np.log(np.diag(L)).sum() + (y**2).sum(axis=0))
    return out


def _forward_backward(logB, logpi, logA):
    N, K = logB.shape
    la = np.empty((N, K))
    lb = np.zeros((N, K))
    la[0] = logpi + logB[0]
    for t in range(1, N):
        la[t] = logB[t] + logsumexp(la[t - 1][:, None] + logA, axis=0)
    for t in range(N - 2, -1, -1):
        lb[t] = logsumexp(logA + (logB[t + 1] + lb[t + 1])[None, :], axis=1)
    ll = float(logsumexp(la[-1]))
    gamma = np.exp(la + lb - ll)
    xi = np.exp(la[:-1, :, None] + logA[None] + (logB[1:] + lb[1:])[:, None, :] - ll)
    return ll, gamma, xi, la


def _kmeans_labels(X: np.ndarray, K: int, rng: np.random.Generator, n_iter: int = 50) -> np.ndarray:
    centers = [X[rng.integers(len(X))]]
    for _ in range(1, K):
        d2 = np.min([((X - c) ** 2).sum(1) for c in centers], axis=0)
        centers.append(X[rng.choice(len(X), p=d2 / d2.sum())] if d2.sum() > 0 else X[rng.integers(len(X))])
    C = np.array(centers)
    for _ in range(n_iter):
        lab = np.argmin(((X[:, None, :] - C[None]) ** 2).sum(2), axis=1)
        newC = np.array([X[lab == k].mean(0) if (lab == k).any() else C[k] for k in range(K)])
        if np.allclose(newC, C):
            break
        C = newC
    return lab


def _em_once(Z: np.ndarray, K: int, rng, n_iter: int, tol: float, reg: float):
    N, d = Z.shape
    lab = _kmeans_labels(Z, K, rng)
    gamma = np.full((N, K), 0.05 / max(K - 1, 1))
    gamma[np.arange(N), lab] = 0.95 if K > 1 else 1.0
    pi = np.full(K, 1.0 / K)
    A = np.full((K, K), 1.0 / K)
    prev = -np.inf
    xi = None
    for it in range(n_iter):
        # M-step from current responsibilities
        w = gamma.sum(0)
        means = (gamma.T @ Z) / w[:, None]
        covs = np.empty((K, d, d))
        for k in range(K):
            D = Z - means[k]
            covs[k] = (D * gamma[:, [k]]).T @ D / w[k] + reg * np.eye(d)
        if xi is not None:
            pi = gamma[0] + 1e-12
            A = xi.sum(0) + 1e-6
            A /= A.sum(1, keepdims=True)
        elif K > 1:
            tr = np.ones((K, K))                     # transition counts from hard labels
            for a, b in zip(lab[:-1], lab[1:]):
                tr[a, b] += 1
            A = tr / tr.sum(1, keepdims=True)
        pi = pi / pi.sum()
        # E-step
        logB = _log_emission(Z, means, covs)
        ll, gamma, xi, la = _forward_backward(logB, np.log(pi), np.log(A))
        if ll - prev < tol * abs(ll):
            prev = ll
            break
        prev = ll
    return prev, pi, A, means, covs, gamma, la


def fit_regime_model(
    X: np.ndarray,
    names: list[str],
    n_states: int = 2,
    n_init: int = 6,
    n_iter: int = 300,
    tol: float = 1e-9,
    reg: float = 1e-3,
    seed: int = 0,
) -> RegimeModel:
    """Fit a ``n_states`` Gaussian HMM to monthly data ``X`` (N, d). States are ordered by equity variance.

    ``reg`` is a ridge added to each state's covariance in *standardised* units, which stops a state from
    collapsing onto a handful of points.
    """
    X = np.asarray(X, float)
    mu, sd = X.mean(0), X.std(0, ddof=1)
    Z = (X - mu) / sd
    rng = np.random.default_rng(seed)
    best = None
    for _ in range(n_init):
        r = _em_once(Z, n_states, rng, n_iter, tol, reg)
        if best is None or r[0] > best[0]:
            best = r
    ll, pi, A, means_z, covs_z, gamma, la = best
    means = means_z * sd + mu
    covs = covs_z * np.outer(sd, sd)
    order = np.argsort([c[0, 0] for c in covs])          # state 0 = lowest equity variance
    pi, A = pi[order], A[np.ix_(order, order)]
    means, covs, gamma = means[order], covs[order], gamma[:, order]
    filt = np.exp(la[-1][order] - logsumexp(la[-1]))
    return RegimeModel(list(names), pi, A, means, covs, float(ll), len(X), gamma, filt)

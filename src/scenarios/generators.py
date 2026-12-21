"""One-year-ahead scenario generators with a common interface, used to build scenario trees.

A generator draws annual outcome vectors ``[equity, debt, gold, infl_*]`` (simple rates)
conditional on a discrete *state* (always 0 for the bootstrap; the regime at the start of the
year for the regime model), and reports the conditional mean / covariance that moment matching
should hit. Targets are estimated once by Monte Carlo and cached.
"""
from __future__ import annotations

from typing import Protocol

import numpy as np

from .bootstrap import BlockBootstrap
from .regime import RegimeModel


class AnnualGenerator(Protocol):
    names: list[str]

    def initial_state(self) -> int: ...
    def sample(self, state: int, n: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]: ...
    def target_moments(self, state: int) -> tuple[np.ndarray, np.ndarray]: ...


class BootstrapGenerator:
    """Independent annual draws from the block bootstrap (no state)."""

    def __init__(self, boot: BlockBootstrap, n_target: int = 40000, target_seed: int = 12345):
        self.boot, self.names = boot, boot.names
        self._n_target, self._seed = n_target, target_seed
        self._cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def initial_state(self) -> int:
        return 0

    def sample(self, state: int, n: int, rng: np.random.Generator):
        return self.boot.simulate_annual(n, 1, rng)[:, 0, :], np.zeros(n, dtype=int)

    def target_moments(self, state: int = 0):
        if 0 not in self._cache:
            X = self.sample(0, self._n_target, np.random.default_rng(self._seed))[0]
            self._cache[0] = (X.mean(0), np.cov(X.T))
        return self._cache[0]


class RegimeGenerator:
    """Annual draws from the regime model, conditional on the regime at the start of the year."""

    def __init__(self, model: RegimeModel, n_target: int = 40000, target_seed: int = 12345, root_state: int | None = None):
        self.model, self.names = model, model.names
        self._n_target, self._seed = n_target, target_seed
        self._root = model.last_state if root_state is None else root_state
        self._cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def initial_state(self) -> int:
        return self._root

    def sample(self, state: int, n: int, rng: np.random.Generator):
        from .bootstrap import compound_annual

        X, _, s_next = self.model.simulate_monthly(n, 12, rng, start_state=state)
        return compound_annual(X)[:, 0, :], s_next

    def target_moments(self, state: int):
        if state not in self._cache:
            X = self.sample(state, self._n_target, np.random.default_rng(self._seed + state))[0]
            self._cache[state] = (X.mean(0), np.cov(X.T))
        return self._cache[state]

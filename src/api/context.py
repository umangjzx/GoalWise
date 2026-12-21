"""Scenario context shared by all requests: the fitted bootstrap generator, the life table and data metadata.

The generator is built lazily (it reads the Stage 1 cache and imputes sub-index inflation) and once; building a
tree from it is cheap and seeded per request.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from src.data.lifetable import LifeTable
from src.scenarios.tree import ScenarioTree, build_tree


@dataclass
class ScenarioContext:
    life: LifeTable
    generator_factory: Callable[[], tuple[Any, dict]]       # -> (generator, metadata)
    config: dict = field(default_factory=dict)
    blend_factory: Callable[[float], tuple[Any, dict]] | None = None   # weight of the long-run assumption -> (generator, extra metadata)
    view_weights: dict = field(default_factory=lambda: {"blended": 0.5, "longrun": 1.0})
    _gen: Any = None
    _meta: dict | None = None
    _views: dict = field(default_factory=dict, repr=False)      # view -> (generator, metadata)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _ensure(self) -> None:
        with self._lock:
            if self._gen is None:
                self._gen, self._meta = self.generator_factory()

    @property
    def meta(self) -> dict:
        self._ensure()
        return dict(self._meta or {})

    def effective_view(self, view: str) -> str:
        """The return view actually used: a deployment without a long-run assumption falls back to the historical sample."""
        return view if view == "historical" or (self.blend_factory is not None and view in self.view_weights) else "historical"

    def _view(self, view: str):
        self._ensure()
        with self._lock:
            if view not in self._views:
                self._views[view] = self.blend_factory(float(self.view_weights[view]))
            return self._views[view]

    def bootstrap(self, view: str = "historical"):
        """The block bootstrap behind the generator (``None`` for generators without one, e.g. in tests)."""
        view = self.effective_view(view)
        gen = self._gen if view == "historical" else self._view(view)[0]
        return getattr(gen, "boot", None)

    def meta_for(self, view: str = "historical") -> dict:
        """Data metadata, plus the return assumption when the view is not the plain historical sample."""
        used = self.effective_view(view)
        out = self.meta
        if used != "historical":
            out.update(self._view(used)[1])
        out["return_view"] = used
        if used != view:
            out["return_view_requested"] = view
        return out

    def tree(self, branching: list[int], seed: int, view: str = "historical") -> ScenarioTree:
        view = self.effective_view(view)
        gen = None
        self._ensure()
        gen = self._gen if view == "historical" else self._view(view)[0]
        with self._lock:                                      # the generator is not assumed thread-safe
            return build_tree(gen, list(branching), np.random.default_rng(seed), match=True)


def from_config(cfg: dict | None = None) -> ScenarioContext:
    """Context built from ``config.yaml`` (offline: needs the Stage 1 cache)."""
    from src.data.config import load_config, resolve
    from src.data.lifetable import read_life_table
    from src.data.pipeline import build_dataset
    from src.scenarios.bootstrap import BlockBootstrap
    from src.scenarios.generators import BootstrapGenerator
    from src.scenarios.joint import augment_debt_proxy, build_joint_monthly

    cfg = cfg or load_config()
    sc = cfg["scenarios"]
    life = read_life_table(resolve(cfg, cfg["lifetable"]["csv"]), "total", cfg["lifetable"]["max_age"])

    cache: dict = {}

    def joint():
        if "J" not in cache:
            ds = build_dataset(cfg, allow_download=False)
            J = build_joint_monthly(ds, sc["inflation_series"], sc.get("train_start"),
                                    subindex=sc.get("subindex_mode", "strict"), seed=sc["tree"]["seed"])
            if sc.get("augment_debt_noise"):
                J, _ = augment_debt_proxy(J, ds, seed=sc["regime"]["seed"])
            cache["J"] = J
        return cache["J"]

    def blend_factory(w: float):
        prior = sc.get("prior_annual_mean")
        if not prior:
            raise ValueError("config.yaml has no scenarios.prior_annual_mean")
        gen = BootstrapGenerator(BlockBootstrap.from_frame(joint(), sc["block_months"], target_annual=prior, prior_weight=w))
        text = ", ".join(f"{a} {v * 100:.0f}%" for a, v in prior.items())
        mix = (f"long-run assumption only ({text} a year)" if w >= 1.0 else
               f"{round((1 - w) * 100)}% historical sample, {round(w * 100)}% long-run assumption ({text} a year)")
        return gen, dict(return_assumption=mix)

    def factory():
        J = joint()
        gen = BootstrapGenerator(BlockBootstrap.from_frame(J, sc["block_months"]))
        meta = dict(data_start=f"{J.index.min():%Y-%m}", data_end=f"{J.index.max():%Y-%m}", months=int(len(J)),
                    block_months=int(sc["block_months"]), inflation_series=list(sc["inflation_series"]),
                    generator="block bootstrap of historical months (whole years)")
        return gen, meta

    return ScenarioContext(life=life, generator_factory=factory, config=cfg, blend_factory=blend_factory,
                           view_weights={"blended": float(sc.get("blend_weight", 0.5)), "longrun": 1.0})

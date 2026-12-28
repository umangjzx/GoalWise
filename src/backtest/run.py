"""Backtest runner: strategy registry, one-path worker, parallel driver.

Every (strategy, start year, event draw) is an independent path; paths of different strategies that share a
start year and a draw see exactly the same random-goal events (common random numbers).
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from src.data.config import load_config, resolve
from src.data.lifetable import read_life_table
from src.data.pipeline import build_dataset
from src.model.io import load_case
from src.model.goals import ModelParams

from .data import realised_paths
from .engine import draw_event_years, run_path
from .policies import FixedMix, GlidePath, ReservedMix, RollingSP, SIPPlan, SIPReplan

_G: dict = {}          # per-process globals (dataset, realised paths, household, goals, config)


def _init(root: str | None = None) -> None:
    import logging
    import warnings

    warnings.filterwarnings("ignore")
    logging.getLogger("pyomo").setLevel(logging.ERROR)
    cfg = load_config()
    ds = build_dataset(cfg, allow_download=False)
    life = read_life_table(resolve(cfg, cfg["lifetable"]["csv"]), "total", cfg["lifetable"]["max_age"])
    # GOALWISE_BACKTEST_CASE (set before the worker pool starts) swaps the household without touching config.yaml
    case = os.environ.get("GOALWISE_BACKTEST_CASE") or resolve(cfg, cfg["backtest"]["case"])
    hh, goals, params = load_case(case, life)
    _G.update(cfg=cfg, ds=ds, R=realised_paths(ds), hh=hh, goals=goals, params=params)


def make_policy(spec: dict):
    """Build a policy from a small picklable spec: ``{"kind": ..., **options}``."""
    kind, bt = spec["kind"], _G["cfg"]["backtest"]
    if kind == "fixed":
        return FixedMix(0.6, 0.4)
    if kind == "reserved":
        return ReservedMix()
    if kind == "glide":
        return GlidePath()
    if kind == "sip":
        return SIPPlan()
    if kind == "sip_replan":
        return SIPReplan()
    if kind == "sp":
        params: ModelParams = _G["params"]
        if "cvar_limit" in spec:
            params = replace(params, default_cvar_limit=spec["cvar_limit"])
        if "alpha" in spec:
            params = replace(params, alpha=spec["alpha"])
        if "wealth_tiebreak" in spec:
            params = replace(params, wealth_tiebreak=spec["wealth_tiebreak"])
        if "growth_tol" in spec:                      # goals first, then growth: second solve, goal objective held within this share
            params = replace(params, growth_stage=True, growth_tol=spec["growth_tol"])
        target = bt["prior_means"] if spec.get("prior_means") or "prior_weight" in spec else None
        return RollingSP(_G["ds"], _G["cfg"]["scenarios"], branching=spec.get("branching", bt["branching"]), params=params, name=spec["name"],
                         goal_specific=spec.get("goal_specific", True), planning_priorities=spec.get("planning_priorities"),
                         target_annual=target, prior_weight=spec.get("prior_weight", 1.0), time_limit=bt["time_limit"], mip_gap=bt["mip_gap"], seed=bt["seed"],
                         due_now_strict=spec.get("due_now_strict", False), bayes_stein=spec.get("bayes_stein", False),
                         retry_time_limit=spec.get("retry_time_limit"), cache=_G.get("cache"))
    raise ValueError(kind)


def run_task(task: dict) -> dict:
    spec, start, draw, K = task["spec"], task["start"], task["draw"], task["K"]
    goals = [g for g in _G["goals"]]
    rng = np.random.default_rng(start * 1000 + draw)
    events = draw_event_years(goals, K, rng)
    pol = make_policy(spec)
    res = run_path(_G["R"], start, K, _G["hh"], goals, pol, events, _G["params"].tax)
    res.strategy = spec["name"]
    extra = dict(failures=getattr(pol, "failures", 0), relaxed=getattr(pol, "relaxed", 0), solve_seconds=getattr(pol, "solve_seconds", 0.0),
                 bills=getattr(pol, "bills", []))
    return dict(task=task, result=res, events=events, **extra)


def run_many(tasks: list[dict], workers: int | None = None) -> list[dict]:
    workers = workers or max(1, min((os.cpu_count() or 2) - 2, 16))
    if workers == 1:
        _init()
        return [run_task(t) for t in tasks]
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as ex:
        return list(ex.map(run_task, tasks, chunksize=1))


def collect(outs: list[dict], group: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Long tables: one row per (path, goal) and one per path."""
    gl, pl = [], []
    for o in outs:
        r, t = o["result"], o["task"]
        base = dict(group=group, strategy=r.strategy, start=r.start, draw=t["draw"], K=r.K)
        g = r.goals.reset_index().assign(**base)
        gl.append(g)
        eq, de, go = r.weights[:r.K].mean(0)
        pl.append(dict(**base, terminal_wealth=r.terminal_wealth, terminal_net=r.terminal_net,
                       terminal_real=r.terminal_real, turnover=r.turnover, tax_paid=r.tax_paid, contributed=r.contributed,
                       eq=eq, debt=de, gold=go, failures=o["failures"], relaxed=o["relaxed"], solve_seconds=o["solve_seconds"],
                       min_wealth=float(r.wealth.min())))
    return pd.concat(gl, ignore_index=True), pd.DataFrame(pl)

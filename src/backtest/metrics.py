"""Backtest metrics: per-goal funding success, CVaR of shortfall, terminal wealth, turnover, paired comparisons."""
from __future__ import annotations

import numpy as np
import pandas as pd

FULL = 1.0 - 1e-6


def cvar(x: np.ndarray, alpha: float = 0.9) -> float:
    """Mean of the worst ``1 - alpha`` share of ``x`` (larger = worse), with fractional weight on the boundary."""
    x = np.sort(np.asarray(x, float))[::-1]
    if len(x) == 0:
        return float("nan")
    k = (1.0 - alpha) * len(x)
    n = int(np.floor(k))
    tot = x[:n].sum() + (k - n) * (x[n] if n < len(x) else 0.0)
    return float(tot / k)


def goal_table(gl: pd.DataFrame, alpha: float = 0.9) -> pd.DataFrame:
    """Per strategy and goal: success rate (given the goal was needed), mean funded fraction, CVaR of the shortfall
    fraction (over needed paths), mean shortfall in rupees."""
    rows = []
    for (strat, goal), g in gl.groupby(["strategy", "goal"], sort=False):
        need = g[g["needed"]]
        rows.append(dict(
            strategy=strat, goal=goal, type=g["type"].iloc[0], priority=g["priority"].iloc[0], paths=len(need),
            success_rate=float((need["funded"] >= FULL).mean()) if len(need) else np.nan,
            mean_funded=float(need["funded"].mean()) if len(need) else np.nan,
            cvar_shortfall=cvar(need["shortfall_frac"].to_numpy(), alpha) if len(need) else np.nan,
            mean_shortfall_rupees=float(need["shortfall_rupees"].mean()) if len(need) else np.nan,
        ))
    return pd.DataFrame(rows)


def path_scores(gl: pd.DataFrame) -> pd.DataFrame:
    """Per path: priority-weighted funding score (0-1; goals not needed count as fully funded), whether every
    high-priority goal was fully funded, and the worst high-priority shortfall."""
    def one(g):
        w = g["priority"].to_numpy()
        hp = g[g["high_priority"]]
        return pd.Series(dict(
            score=float((w * g["funded"]).sum() / w.sum()),
            weighted_shortfall=float((w * g["shortfall_frac"]).sum() / w.sum()),
            hp_all_funded=float(((hp["funded"] >= FULL) | ~hp["needed"]).all()) if len(hp) else np.nan,
            hp_worst_shortfall=float(hp["shortfall_frac"].max()) if len(hp) else np.nan,
        ))
    return gl.groupby(["strategy", "start", "draw"], sort=False).apply(one, include_groups=False).reset_index()


def strategy_table(gl: pd.DataFrame, pl: pd.DataFrame, alpha: float = 0.9) -> pd.DataFrame:
    sc = path_scores(gl)
    m = sc.merge(pl, on=["strategy", "start", "draw"])
    out = m.groupby("strategy", sort=False).agg(
        paths=("score", "size"), score=("score", "mean"), hp_all_funded=("hp_all_funded", "mean"),
        weighted_shortfall=("weighted_shortfall", "mean"),
        terminal_real_mean=("terminal_real", "mean"), terminal_real_median=("terminal_real", "median"),
        terminal_real_p05=("terminal_real", lambda x: float(np.quantile(x, 0.05))),
        turnover=("turnover", "mean"), tax_paid=("tax_paid", "mean"), equity=("eq", "mean"), debt=("debt", "mean"),
        gold=("gold", "mean"),
    )
    cv = m.groupby("strategy", sort=False)["weighted_shortfall"].apply(lambda x: cvar(x.to_numpy(), alpha))
    out["cvar_weighted_shortfall"] = cv
    return out.reset_index()


def by_start(gl: pd.DataFrame, pl: pd.DataFrame) -> pd.DataFrame:
    sc = path_scores(gl).merge(pl, on=["strategy", "start", "draw"])
    return sc.groupby(["strategy", "start"], sort=False).agg(
        score=("score", "mean"), hp_all_funded=("hp_all_funded", "mean"), terminal_real=("terminal_real", "mean"),
        min_wealth=("min_wealth", "mean")).reset_index()


def paired_vs(gl: pd.DataFrame, a: str, others: list[str]) -> pd.DataFrame:
    """Score of strategy ``a`` minus each other strategy on identical (start, draw) paths: mean difference, share
    of paths ``a`` wins, and the standard error across *start years* (paths within a start share outcomes and
    overlapping windows are strongly dependent, so the effective sample is the number of starts)."""
    sc = path_scores(gl)
    piv = sc.pivot_table(index=["start", "draw"], columns="strategy", values="score")
    rows = []
    for b in others:
        if a not in piv or b not in piv:
            continue
        d = (piv[a] - piv[b]).dropna()
        per_start = d.groupby(level="start").mean()
        rows.append(dict(strategy=a, versus=b, mean_diff=float(d.mean()), win_rate=float((d > 1e-9).mean()),
                         tie_rate=float((d.abs() <= 1e-9).mean()),
                         se_across_starts=float(per_start.std(ddof=1) / np.sqrt(len(per_start))) if len(per_start) > 1 else np.nan,
                         starts=len(per_start)))
    return pd.DataFrame(rows)

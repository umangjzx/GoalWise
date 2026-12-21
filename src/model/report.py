"""Read-outs of a :class:`~src.model.stochastic.Solution`: first-stage plan, per-goal funding statistics,
"which goal gives way first" and the postponement plan."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .goals import ASSETS, GoalType
from .stochastic import Solution


def first_stage(sol: Solution) -> dict:
    """Today's decision: total invested, the wealth assigned to each goal account and its asset mix, overall split.
    (The split of *new money* across goals at the root is not separately identified: only the resulting holdings are.)"""
    goals = [g.name for g in sol.goals]
    x0 = pd.DataFrame(sol.x[0], index=goals, columns=list(ASSETS))
    by_goal = pd.DataFrame({
        "wealth_after_trades": x0.sum(1).to_numpy(),
        **{f"{a}_share": (x0[a] / x0.sum(1).replace(0, np.nan)).fillna(0.0).to_numpy() for a in ASSETS},
    }, index=goals)
    tot = x0.sum(0)
    return {
        "invest_now": float(sol.c[0].sum()),
        "surplus_available": sol.household.surplus_at(0),
        "holdings_by_goal": x0,
        "by_goal": by_goal,
        "asset_split": (tot / tot.sum()).to_dict() if tot.sum() > 0 else {a: 0.0 for a in ASSETS},
        "root_tax": sol.root_tax,
    }


def _cvar(values: np.ndarray, prob: np.ndarray, alpha: float) -> float:
    """CVaR_alpha of a discrete loss distribution (mean of the worst ``1 - alpha`` probability mass)."""
    order = np.argsort(-values)
    v, p = values[order], prob[order]
    tail = 1.0 - alpha
    cum = np.cumsum(p)
    take = np.clip(tail - (cum - p), 0.0, p)
    return float((take * v).sum() / tail)


def goal_statistics(sol: Solution) -> pd.DataFrame:
    """Per goal: probability of full funding, expected / CVaR shortfall (fraction and rupees)."""
    dt, tol = sol.dt, sol.params.tol * 100
    leaves = dt.leaves
    pl = dt.prob[leaves]
    L = sol.loss()
    rows = []
    for gi, sc in enumerate(sol.schedules):
        g = sc.goal
        needed = sc.due_path[leaves] > 0
        ref = np.zeros(len(leaves))                              # rupee amount at stake on each leaf's path
        for li, leaf in enumerate(leaves):
            path = dt.path(int(leaf))
            ref[li] = max(sc.due[path].max(), sc.loss_credit[leaf] if sc.loss_credit is not None else 0.0)
        funded = L[:, gi] <= tol
        p_needed = float(pl[needed].sum())
        rows.append(dict(
            goal=g.name, type=g.type.value, priority=g.priority,
            p_needed=p_needed,
            p_fully_funded=float((pl * (funded | ~needed)).sum()),
            p_funded_given_needed=float(pl[needed & funded].sum() / p_needed) if p_needed > 0 else np.nan,
            exp_shortfall_frac=float((pl * L[:, gi]).sum()),
            cvar_shortfall_frac=_cvar(L[:, gi], pl, sol.params.alpha),
            exp_shortfall_rupees=float((pl * L[:, gi] * ref).sum()),
            cvar_limit=(g.cvar_limit if g.cvar_limit is not None else
                        (sol.params.default_cvar_limit if g.high_priority else np.nan)),
            cvar_violation=float(sol.cvar_excess[gi]),
            beyond_tree=not sc.in_tree_final,
        ))
    return pd.DataFrame(rows).set_index("goal")


def give_way_first(sol: Solution, tail: float | None = None) -> pd.DataFrame:
    """Rank goals by how much they suffer in the worst scenarios.

    The tail is the worst ``tail`` probability mass of leaves ranked by total priority-weighted shortfall
    (default ``1 - alpha``). Goals are ordered by mean shortfall fraction in that tail (largest first = gives way
    first); ties go to the lower-priority goal.
    """
    tail = (1.0 - sol.params.alpha) if tail is None else tail
    leaves = sol.dt.leaves
    pl = sol.dt.prob[leaves]
    L = sol.loss()
    w = np.array([g.priority for g in sol.goals])
    badness = (L * w).sum(1)
    order = np.argsort(-badness)
    cum = np.cumsum(pl[order])
    take = np.clip(tail - (cum - pl[order]), 0.0, pl[order])
    tw = np.zeros(len(leaves)); tw[order] = take
    tw = tw / tw.sum()
    tail_mean = (tw[:, None] * L).sum(0)
    p_short = (tw[:, None] * (L > sol.params.tol * 100)).sum(0)
    df = pd.DataFrame({
        "priority": w, "tail_mean_shortfall": tail_mean, "tail_p_not_fully_funded": p_short,
        "overall_mean_shortfall": (pl[:, None] * L).sum(0),
    }, index=[g.name for g in sol.goals])
    df["tail_over_overall"] = df["tail_mean_shortfall"] - df["overall_mean_shortfall"]
    df = df.sort_values(["tail_mean_shortfall", "priority"], ascending=[False, True])
    df.insert(0, "gives_way_order", range(1, len(df) + 1))
    return df


def postponement_plan(sol: Solution) -> pd.DataFrame:
    """For each FLEXIBLE goal: probability it is paid in each eligible year and its mean delay."""
    dt = sol.dt
    rows = []
    for gi, sc in enumerate(sol.schedules):
        if not sc.flexible:
            continue
        g = sc.goal
        for t in range(g.year, g.year + g.max_postpone + 1):
            if t > dt.T:
                break
            nodes = dt.stage_nodes[t]
            rows.append(dict(goal=g.name, year=t, delay=t - g.year,
                             p_paid_this_year=float((dt.prob[nodes] * sol.y[nodes, gi]).sum())))
    out = pd.DataFrame(rows)
    if not out.empty:
        out["p_paid_by_then"] = out.groupby("goal")["p_paid_this_year"].cumsum()
    return out


def wealth_fan(sol: Solution, qs=(0.05, 0.25, 0.5, 0.75, 0.95)) -> pd.DataFrame:
    """Quantiles of total wealth after trading, by year."""
    dt = sol.dt
    rows = []
    for t in range(dt.T + 1):
        nodes = dt.stage_nodes[t]
        w = sol.x[nodes].sum((1, 2))
        order = np.argsort(w)
        cum = np.cumsum(dt.prob[nodes][order])
        row = {"year": t, "mean": float((dt.prob[nodes] * w).sum())}
        for q in qs:
            row[f"q{int(q * 100):02d}"] = float(w[order][min(np.searchsorted(cum, q), len(w) - 1)])
        rows.append(row)
    return pd.DataFrame(rows).set_index("year")


def summary(sol: Solution) -> dict:
    return {
        "first_stage": first_stage(sol),
        "goals": goal_statistics(sol),
        "give_way": give_way_first(sol),
        "postponement": postponement_plan(sol),
        "wealth_fan": wealth_fan(sol),
        "objective": sol.objective,
        "status": sol.status,
        "size": dict(nodes=sol.dt.n, variables=sol.n_vars, constraints=sol.n_cons, binaries=sol.n_binary,
                     seconds=round(sol.seconds, 2)),
    }

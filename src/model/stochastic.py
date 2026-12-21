"""Multistage stochastic programme for priority-based multi-goal investing (Pyomo + HiGHS).

Notation. Nodes ``n`` of the decision tree, goals ``g``, assets ``a`` = (equity, debt, gold).

Decisions per node: ``x[n,g,a]`` rupees held in goal ``g``'s sub-portfolio after trading; ``c[n,g]`` new money
added; ``m[n,g]`` transfer between sub-portfolios; ``f[n,g]`` fraction of the amount due that is paid
(``w = due * f``); ``y[n,g]`` binary "pay the flexible goal now"; ``s[n,g,a]`` rupees sold (drives tax).

Wealth balance (``R`` = gross asset returns on arrival at ``n``, ``par`` = parent):
    sum_a x[n,g,a] = sum_a R[n,a] x[par,g,a] - w[n,g] - tax[n,g] + c[n,g] + m[n,g]
    s[n,g,a] >= R[n,a] x[par,g,a] - x[n,g,a],      tax[n,g] = sum_a tau_a * gain_share[n,a] * s[n,g,a]
with ``gain_share = max(0, 1 - 1/P[n,a])`` (``P`` = price index since the root, i.e. all money is deemed bought
at the root: a conservative upper bound on the tax of newer lots). Non-negative ``x`` means no short selling or
borrowing; ``sum_g c <= surplus``; ``sum_g m = 0``. Non-anticipativity is implied because every variable is
indexed by a tree node.

Shortfall fraction of goal ``g`` on the path to leaf ``l``:
    L[l,g] = due_path[l,g] - sum_{n on path} f[n,g] - qL[l,g]      (0 <= L <= 1)
where ``qL`` is the funded fraction of a need that falls beyond the tree (wealth at the leaf over the leaf-time
need). High-priority goals carry a Rockafellar-Uryasev constraint ``CVaR_alpha(L[.,g]) <= kappa_g`` (soft, with a
penalty on the violation). Objective: expected priority-weighted funded fractions minus shortfall, postponement
and CVaR-violation penalties.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace

import numpy as np
import logging

import pyomo.environ as pe

logging.getLogger("pyomo.core").setLevel(logging.ERROR)     # silence 1e-9 round-off warnings when loading solutions

from .dtree import DecisionTree, GoalSchedule
from .goals import Household, ModelParams, ASSETS

NA = len(ASSETS)


@dataclass
class Solution:
    status: str
    objective: float
    dt: DecisionTree
    schedules: list[GoalSchedule]
    household: Household
    params: ModelParams
    x: np.ndarray                  # (n, G, 3)
    c: np.ndarray                  # (n, G)
    m: np.ndarray                  # (n, G)
    f: np.ndarray                  # (n, G) fraction of the amount due that is paid
    y: np.ndarray                  # (n, G) postponement binaries (1 = pay flexible goal at this node)
    qL: np.ndarray                 # (n, G) beyond-tree funded fraction at leaves
    qR: np.ndarray                 # (n, G) reserve credit fraction at leaves
    tax: np.ndarray                # (n, G)
    root_tax: float
    cvar_excess: np.ndarray        # (G,)
    seconds: float = 0.0
    n_vars: int = 0
    n_cons: int = 0
    n_binary: int = 0
    mip_gap: float | None = None
    emergency_short: np.ndarray | None = None   # (n,) rupees of the emergency reserve not held at each node (None = no reserve)
    growth_stage_used: bool = False             # True when the second (growth) solve ran and its answer was kept

    @property
    def goals(self):
        return [s.goal for s in self.schedules]

    def loss(self) -> np.ndarray:
        """``(n_leaves, G)`` shortfall fractions."""
        dt = self.dt
        L = np.zeros((len(dt.leaves), len(self.schedules)))
        for li, leaf in enumerate(dt.leaves):
            path = dt.path(leaf)
            for gi, sch in enumerate(self.schedules):
                L[li, gi] = sch.due_path[leaf] - self.f[path, gi].sum() - self.qL[leaf, gi]
        return np.clip(L, 0.0, 1.0)


def build_model(
    dt: DecisionTree,
    schedules: list[GoalSchedule],
    household: Household,
    params: ModelParams,
    fixed_first_stage: dict | None = None,
):
    """Return the Pyomo model. ``fixed_first_stage = {"x0": (G,3) array, "c0": (G,) array}`` fixes the root decisions
    (used for the EEV in the value of the stochastic solution)."""
    G = len(schedules)
    n = dt.n
    bad = household.first_negative_year(dt.T)
    if bad is not None:
        raise ValueError(f"loans and contributions exceed the money available in year {bad}; "
                         "lower them or raise the surplus")
    tau = params.tax.vector()
    gain = np.maximum(0.0, 1.0 - 1.0 / dt.P)                       # (n, 3)
    leaves = dt.leaves
    M = pe.ConcreteModel()

    # ------------------------------------------------------------------ variables
    M.x = pe.Var(range(n), range(G), range(NA), domain=pe.NonNegativeReals)
    M.s = pe.Var(range(1, n), range(G), range(NA), domain=pe.NonNegativeReals)
    M.c = pe.Var(range(n), range(G), domain=pe.NonNegativeReals)
    if params.allow_transfers:
        M.mp = pe.Var(range(1, n), range(G), domain=pe.NonNegativeReals)   # money moved into goal g
        M.mn = pe.Var(range(1, n), range(G), domain=pe.NonNegativeReals)   # money moved out of goal g
    M.s0 = pe.Var(range(NA), domain=pe.NonNegativeReals)

    pay_idx = [(i, g) for g, sc in enumerate(schedules) for i in np.flatnonzero(sc.elig)]
    M.f = pe.Var(pay_idx, bounds=(0.0, 1.0))
    flex_idx = [(i, g) for g, sc in enumerate(schedules) if sc.flexible for i in np.flatnonzero(sc.elig)]
    M.y = pe.Var(flex_idx, domain=pe.Binary if params.binary_postponement else pe.UnitInterval)
    qL_idx = [(int(l), g) for g, sc in enumerate(schedules) if sc.loss_credit is not None for l in leaves]
    M.qL = pe.Var(qL_idx, bounds=(0.0, 1.0))
    qR_idx = [(int(l), g) for g, sc in enumerate(schedules)
              if sc.reserve_credit is not None and sc.reserve_weight > 0 for l in leaves if sc.reserve_credit[l] > 0]
    M.qR = pe.Var(qR_idx, bounds=(0.0, 1.0))

    cv_goals = [g for g, sc in enumerate(schedules) if sc.goal.high_priority or sc.goal.cvar_limit is not None]
    M.eta = pe.Var(cv_goals, domain=pe.Reals)
    M.excess = pe.Var(cv_goals, domain=pe.NonNegativeReals)
    M.u = pe.Var([(int(l), g) for g in cv_goals for l in leaves], domain=pe.NonNegativeReals)

    M.cons = pe.ConstraintList()

    def add(rel):
        """Add a constraint; relations that contain no variable collapse to a bool and are checked, not added."""
        if isinstance(rel, (bool, np.bool_)):
            if not rel:
                raise ValueError("model is trivially infeasible (a constant constraint is violated)")
            return
        M.cons.add(rel)
    fset = set(pay_idx)

    def wdue(i, g):          # amount paid out of goal g at node i (lump goals only)
        sc = schedules[g]
        return sc.due[i] * M.f[i, g] if (sc.kind == "lump" and (i, g) in fset) else 0.0

    # ------------------------------------------------------------------ root
    H0 = np.asarray(household.initial_wealth, float)
    if household.initial_basis is None:
        gain0 = np.zeros(NA)
    else:
        B0 = np.asarray(household.initial_basis, float)
        gain0 = np.where(H0 > 0, np.maximum(0.0, 1.0 - B0 / np.where(H0 > 0, H0, 1.0)), 0.0)
    for a in range(NA):
        add(M.s0[a] >= H0[a] - pe.quicksum(M.x[0, g, a] for g in range(G)))
    root_tax = pe.quicksum(float(tau[a] * gain0[a]) * M.s0[a] for a in range(NA))
    add(pe.quicksum(M.x[0, g, a] for g in range(G) for a in range(NA))
               == float(H0.sum()) - root_tax + pe.quicksum(M.c[0, g] for g in range(G))
               - pe.quicksum(wdue(0, g) for g in range(G)))
    for g, sc in enumerate(schedules):
        if sc.kind == "corpus" and (0, g) in fset:
            add(pe.quicksum(M.x[0, g, a] for a in range(NA)) >= sc.due[0] * M.f[0, g])
    add(pe.quicksum(M.c[0, g] for g in range(G)) <= household.surplus_at(0))
    for g in range(G):
        add(M.x[0, g, 0] <= params.equity_cap * pe.quicksum(M.x[0, g, a] for a in range(NA)))
    if fixed_first_stage is not None:
        for g in range(G):
            M.c[0, g].fix(float(fixed_first_stage["c0"][g]))
            for a in range(NA):
                M.x[0, g, a].fix(float(fixed_first_stage["x0"][g][a]))

    # ------------------------------------------------------------------ node constraints
    for i in range(1, n):
        p = int(dt.parent[i])
        t = int(dt.stage[i])
        for g in range(G):
            sc = schedules[g]
            arrive = [float(dt.R[i, a]) * M.x[p, g, a] for a in range(NA)]
            tax = pe.quicksum(float(tau[a] * gain[i, a]) * M.s[i, g, a] for a in range(NA))
            trans = (M.mp[i, g] - M.mn[i, g]) if params.allow_transfers else 0.0
            add(pe.quicksum(M.x[i, g, a] for a in range(NA))
                       == pe.quicksum(arrive) - wdue(i, g) - tax + M.c[i, g] + trans)
            for a in range(NA):
                add(M.s[i, g, a] >= arrive[a] - M.x[i, g, a])
            add(M.x[i, g, 0] <= params.equity_cap * pe.quicksum(M.x[i, g, a] for a in range(NA)))
            if sc.kind == "corpus" and (i, g) in fset:
                add(pe.quicksum(M.x[i, g, a] for a in range(NA)) >= sc.due[i] * M.f[i, g])
        add(pe.quicksum(M.c[i, g] for g in range(G)) <= household.surplus_at(t))
        if params.allow_transfers:
            add(pe.quicksum(M.mp[i, g] - M.mn[i, g] for g in range(G)) == 0)

    # ------------------------------------------------------------------ emergency reserve (debt, inflation-indexed)
    if household.emergency_reserve > 0:
        infl = dt.cum_infl["general"]
        M.es = pe.Var(range(n), domain=pe.NonNegativeReals)            # rupees of reserve not held at node i
        for i in range(n):
            need = float(household.emergency_reserve * infl[i])
            add(pe.quicksum(M.x[i, g, 1] for g in range(G)) + M.es[i] >= need)

    # ------------------------------------------------------------------ postponement logic
    for g, sc in enumerate(schedules):
        if not sc.flexible:
            continue
        for i in np.flatnonzero(sc.elig):
            add(M.f[i, g] <= M.y[i, g])
            anc = [j for j in dt.path(int(i)) if (j, g) in M.y]
            add(pe.quicksum(M.y[j, g] for j in anc) <= 1)

    # ------------------------------------------------------------------ shortfall fractions, terminal credit
    def paid_on_path(leaf, g):
        return pe.quicksum(M.f[j, g] for j in dt.path(int(leaf)) if (j, g) in fset)

    def loss_expr(leaf, g):
        sc = schedules[g]
        e = float(sc.due_path[leaf]) - paid_on_path(leaf, g)
        if (int(leaf), g) in M.qL:
            e = e - M.qL[int(leaf), g]
        return e

    for g, sc in enumerate(schedules):
        for leaf in leaves:
            leaf = int(leaf)
            if (leaf, g) in M.qL:
                add(M.qL[leaf, g] * float(sc.loss_credit[leaf]) <= pe.quicksum(M.x[leaf, g, a] for a in range(NA)))
                if sc.flexible:
                    ys = pe.quicksum(M.y[j, g] for j in dt.path(leaf) if (j, g) in M.y)
                    add(M.qL[leaf, g] <= 1 - ys)
                elif sc.elig.any():                                     # fixed/corpus with elig nodes: credit only if unpaid
                    add(M.qL[leaf, g] <= 1 - paid_on_path(leaf, g))
            if (leaf, g) in M.qR:
                add(M.qR[leaf, g] * float(sc.reserve_credit[leaf]) <= pe.quicksum(M.x[leaf, g, a] for a in range(NA)))
            add(loss_expr(leaf, g) >= 0)
            add(loss_expr(leaf, g) <= 1)

    # ------------------------------------------------------------------ CVaR (Rockafellar-Uryasev), soft
    for g in cv_goals:
        sc = schedules[g]
        kappa = sc.goal.cvar_limit if sc.goal.cvar_limit is not None else params.default_cvar_limit
        for leaf in leaves:
            leaf = int(leaf)
            add(M.u[leaf, g] >= loss_expr(leaf, g) - M.eta[g])
        add(M.eta[g] + (1.0 / (1.0 - params.alpha)) * pe.quicksum(
            float(dt.prob[int(l)]) * M.u[int(l), g] for l in leaves) <= kappa + M.excess[g])

    # ------------------------------------------------------------------ objective
    terms = []
    for g, sc in enumerate(schedules):
        w = sc.goal.priority
        for leaf in leaves:
            leaf = int(leaf)
            pl = float(dt.prob[leaf])
            term = paid_on_path(leaf, g) - params.shortfall_penalty * loss_expr(leaf, g)
            if (leaf, g) in M.qL:
                term = term + params.terminal_weight * M.qL[leaf, g]
            if (leaf, g) in M.qR:
                term = term + params.terminal_weight * sc.reserve_weight * M.qR[leaf, g]
            terms.append(w * pl * term)
        if sc.flexible:
            for i in np.flatnonzero(sc.elig):
                delay = int(dt.stage[i]) - sc.goal.year
                if delay > 0:
                    terms.append(-w * sc.goal.postpone_penalty * delay * float(dt.prob[i]) * M.y[int(i), g])
    for g in cv_goals:
        terms.append(-params.cvar_slack_penalty * schedules[g].goal.priority * M.excess[g])
    if household.emergency_reserve > 0:
        top = max([sc.goal.priority for sc in schedules] + [1.0])
        for i in range(n):
            need = float(household.emergency_reserve * dt.cum_infl["general"][i])
            terms.append(-params.emergency_penalty * top / (dt.T + 1) * float(dt.prob[i]) * M.es[i] / need)
    M.goal_obj = pe.quicksum(terms)                      # everything that is about the goals and their risk
    # expected wealth left at the leaves, per unit of all the money available (about 0 to a few), less a small cost for moving money
    total_money = float(sum(household.surplus_at(t) for t in range(dt.T + 1)) + np.sum(household.initial_wealth))
    wterms = []
    if total_money > 0:
        for leaf in leaves:
            wterms.append(float(dt.prob[int(leaf)]) / total_money * pe.quicksum(M.x[int(leaf), g, a] for g in range(G) for a in range(NA)))
        if params.allow_transfers:
            for i in range(1, n):
                wterms.append(-params.transfer_cost * float(dt.prob[i]) / total_money * pe.quicksum(M.mp[i, g] + M.mn[i, g] for g in range(G)))
    M.wealth_obj = pe.quicksum(wterms)
    M.obj = pe.Objective(expr=M.goal_obj + params.wealth_tiebreak * M.wealth_obj, sense=pe.maximize)
    return M


def _arr(var, shape, index_iter):
    out = np.zeros(shape)
    for idx in index_iter:
        out[idx] = pe.value(var[idx], exception=False) or 0.0
    return out


def solve(
    dt: DecisionTree,
    schedules: list[GoalSchedule],
    household: Household,
    params: ModelParams | None = None,
    fixed_first_stage: dict | None = None,
    time_limit: float = 300.0,
    mip_gap: float = 1e-2,
    solver: str = "appsi_highs",
    verbose: bool = False,
) -> Solution:
    params = params or ModelParams()
    t0 = time.time()
    U = float(params.money_unit)
    sched_s = [_scaled_schedule(sc, U) for sc in schedules]
    hh_s = household.scaled(U)
    fixed_s = None if fixed_first_stage is None else {"x0": np.asarray(fixed_first_stage["x0"]) / U,
                                                       "c0": np.asarray(fixed_first_stage["c0"]) / U}
    M = build_model(dt, sched_s, hh_s, params, fixed_s)
    opt = pe.SolverFactory(solver)
    opt.options["time_limit"] = time_limit
    opt.options["mip_rel_gap"] = mip_gap
    try:
        res = opt.solve(M, tee=verbose)
    except Exception as exc:                      # no feasible solution loaded
        raise RuntimeError(f"HiGHS returned no usable solution: {exc}") from exc
    status = str(res.solver.termination_condition)
    gap = _final_gap(res)
    grew = False
    if params.growth_stage and fixed_first_stage is None:          # (a solve with no usable solution has already raised)
        grew = _growth_stage(M, opt, params, time_limit)
    n, G = dt.n, len(schedules)
    x = np.zeros((n, G, NA)); c = np.zeros((n, G)); m = np.zeros((n, G)); f = np.zeros((n, G))
    y = np.zeros((n, G)); qL = np.zeros((n, G)); qR = np.zeros((n, G)); tax = np.zeros((n, G))
    tau = params.tax.vector()
    gain = np.maximum(0.0, 1.0 - 1.0 / dt.P)
    for i in range(n):
        for g in range(G):
            c[i, g] = pe.value(M.c[i, g])
            for a in range(NA):
                x[i, g, a] = pe.value(M.x[i, g, a])
            if i >= 1:
                if params.allow_transfers:
                    m[i, g] = pe.value(M.mp[i, g]) - pe.value(M.mn[i, g])
                for a in range(NA):
                    tax[i, g] += tau[a] * gain[i, a] * max(pe.value(M.s[i, g, a]), 0.0)
    for (i, g) in M.f:
        f[i, g] = pe.value(M.f[i, g])
    for (i, g) in M.y:
        y[i, g] = round(pe.value(M.y[i, g])) if params.binary_postponement else pe.value(M.y[i, g])
    for (i, g) in M.qL:
        qL[i, g] = pe.value(M.qL[i, g])
    for (i, g) in M.qR:
        qR[i, g] = pe.value(M.qR[i, g])
    H0 = np.asarray(household.initial_wealth, float)
    gain0 = np.zeros(NA) if household.initial_basis is None else np.where(
        H0 > 0, np.maximum(0.0, 1.0 - np.asarray(household.initial_basis, float) / np.where(H0 > 0, H0, 1.0)), 0.0)
    root_tax = float(sum(tau[a] * gain0[a] * pe.value(M.s0[a]) for a in range(NA)))
    x, c, m, tax, root_tax = x * U, c * U, m * U, tax * U, root_tax * U
    excess = np.zeros(G)
    for g in M.excess:
        excess[g] = pe.value(M.excess[g])
    n_bin = len(flex_idx_of(schedules)) if params.binary_postponement else 0
    e_short = None
    if hasattr(M, "es"):
        e_short = np.array([max(pe.value(M.es[i]), 0.0) for i in range(n)]) * U
    return Solution(
        status=status, objective=float(pe.value(M.obj)), dt=dt, schedules=schedules, household=household, params=params,
        x=x, c=c, m=m, f=f, y=y, qL=qL, qR=qR, tax=tax, root_tax=root_tax, cvar_excess=excess,
        seconds=time.time() - t0, n_vars=M.nvariables(), n_cons=M.nconstraints(), n_binary=n_bin, mip_gap=gap,
        emergency_short=e_short, growth_stage_used=grew,
    )


def _growth_stage(M, opt, params: ModelParams, time_limit: float) -> bool:
    """Goals first, then growth. With the postponement choices fixed (so this is an LP) and the goal objective held within
    ``growth_tol`` of what the first solve reached, maximise the expected wealth left at the leaves. Money the goals do not
    need then goes to the assets with the best expected growth instead of wherever the first solve happened to leave it.
    Payments are not allowed to fall below the first solve's in any future, so the growth stage cannot be paid for by shorting a goal. Returns False, and puts the first solution back, if the second solve fails."""
    saved = [(v, v.value) for v in M.component_data_objects(pe.Var)]
    was_fixed = []
    old_lb = []
    try:
        g1 = float(pe.value(M.goal_obj))
        for v in M.f.values():                         # no goal is paid less, in any future, than in the first solve
            if v.value is not None:
                old_lb.append((v, v.lb))
                v.setlb(max(0.0, v.value - 1e-7))
        if params.binary_postponement:
            for v in M.y.values():
                if not v.fixed and v.value is not None:
                    v.fix(float(round(v.value)))
                    was_fixed.append(v)
        M.obj.deactivate()
        M.keep_goals = pe.Constraint(expr=M.goal_obj >= g1 - params.growth_tol * max(abs(g1), 1.0))
        M.growth = pe.Objective(expr=M.wealth_obj, sense=pe.maximize)
        opt.options["time_limit"] = time_limit
        res = opt.solve(M)
        ok = str(res.solver.termination_condition).lower().endswith("optimal")
    except Exception:
        ok = False
    for v in was_fixed:
        v.unfix()
    for v, lb in old_lb:
        v.setlb(lb)
    if not ok:
        for v, val in saved:
            v.set_value(val, skip_validation=True)
    return ok


def _final_gap(res) -> float | None:
    """Relative gap between the best solution and the best bound, when the solver interface reports both."""
    try:
        best = getattr(res, "best_feasible_objective", None)
        bound = getattr(res, "best_objective_bound", None)
        if best is None or bound is None or not (math.isfinite(best) and math.isfinite(bound)):
            return None
        return float(abs(best - bound) / max(abs(best), 1e-9))
    except Exception:
        return None


def _scaled_schedule(sc: GoalSchedule, U: float) -> GoalSchedule:
    return replace(sc, due=sc.due / U,
                   loss_credit=None if sc.loss_credit is None else sc.loss_credit / U,
                   reserve_credit=None if sc.reserve_credit is None else sc.reserve_credit / U)


def flex_idx_of(schedules: list[GoalSchedule]) -> list[tuple[int, int]]:
    return [(int(i), g) for g, sc in enumerate(schedules) if sc.flexible for i in np.flatnonzero(sc.elig)]

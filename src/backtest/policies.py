"""Strategies compared in the backtest: fixed 60/40, age-based glide path, per-goal SIP plans, rolling SP."""
from __future__ import annotations

import logging
from dataclasses import replace

import numpy as np
import pandas as pd

from src.model.dtree import build_decision_tree, build_schedules
from src.model.goals import ASSETS, Goal, GoalType, Household, ModelParams
from src.model.stochastic import solve
from src.scenarios.tree import build_tree

from .data import fit_generator
from .engine import Context, Decision, GoalState, Holdings, NA

log = logging.getLogger(__name__)
POOL = "pool"


def _w(eq: float, debt: float, gold: float = 0.0) -> np.ndarray:
    return np.array([eq, debt, gold], float)


def _initial_pool(household: Household) -> Holdings:
    v = np.asarray(household.initial_wealth, float)
    b = v.copy() if household.initial_basis is None else np.asarray(household.initial_basis, float).copy()
    return Holdings(v.copy(), b)


class Policy:
    name = "policy"

    def reset(self) -> None:
        pass

    def init_accounts(self, household: Household, goals: list[Goal]):
        return {POOL: _initial_pool(household)}, {g.name: POOL for g in goals}

    def decide(self, ctx: Context) -> Decision:        # pragma: no cover - interface
        raise NotImplementedError


class FixedMix(Policy):
    """Constant weights, all surplus invested, rebalanced every year."""

    def __init__(self, equity: float = 0.6, debt: float = 0.4, gold: float = 0.0, name: str | None = None):
        self.w = _w(equity, debt, gold)
        self.name = name or f"Fixed {int(round(equity * 100))}/{int(round(debt * 100))}"

    def decide(self, ctx: Context) -> Decision:
        return Decision({POOL: ctx.surplus}, {POOL: self.w})


class ReservedMix(FixedMix):
    """The same fixed mix run by a careful family: goals that matter less are paid only from money that the more important
    ones do not need (docs/engine-test-plan-2.md). No simulation, only today's costs, wealth and SIP-calculator arithmetic.

    High-priority goals are paid when due, as far as the money goes. Any other lump-sum goal waits for, or in its last year is
    limited to, the free money: what is available now minus the amount to hold back for every unsettled goal that is
    high-priority or has a higher priority number. That amount is the largest, over those goals' due dates, of the needs due by
    then less the savings still to come by then, both in present value. One full RANDOM bill is held back until it happens.
    """

    INFLATION, RETURN = 0.06, 0.08

    def __init__(self, name: str = "60/40, important first"):
        super().__init__(0.6, 0.4, name=name)

    def hold_back(self, ctx: Context, st: GoalState) -> float:
        k, needs = ctx.k, []                                             # (years from now, present value)
        for o in ctx.states:
            g = o.goal
            if o is st or o.settled or not (g.high_priority or g.priority > st.goal.priority):
                continue
            if g.type == GoalType.RANDOM:
                needs.append((0, ctx.amount_due(o)))
            else:
                n = max(g.year - k, 0)
                amount = ctx.corpus(o) if g.type == GoalType.RETIREMENT else ctx.amount_due(o)
                needs.append((n, amount * ((1 + self.INFLATION) / (1 + self.RETURN)) ** n))
        worst = 0.0
        for n, _ in needs:
            saved = sum(ctx.household.surplus_at(k + j) / (1 + self.RETURN) ** j for j in range(1, n + 1))
            worst = max(worst, sum(v for m, v in needs if m <= n) - saved)
        return worst

    def decide(self, ctx: Context) -> Decision:
        d = super().decide(ctx)
        have = ctx.accounts[POOL].net_liquid(ctx.tau) + ctx.surplus
        due = [st for st in ctx.states if st.due_now(ctx.k) and not st.goal.high_priority]
        for st in sorted(due, key=lambda s: -s.goal.priority):
            D = ctx.amount_due(st)
            f = 1.0 if D <= 0 else float(np.clip((have - self.hold_back(ctx, st)) / D, 0.0, 1.0))
            if f < 1.0 - 1e-9 and not st.last_chance(ctx.k):
                d.postpone.add(st.goal.name)
                continue
            d.pay[st.goal.name] = f
            have -= f * D
        return d


class GlidePath(Policy):
    """Equity share = (100 - age)/100 clipped to [20%, 80%] (the rest in debt); age = start age + years elapsed."""

    name = "Age glide path"

    def __init__(self, lo: float = 0.2, hi: float = 0.8):
        self.lo, self.hi = lo, hi

    def decide(self, ctx: Context) -> Decision:
        eq = float(np.clip((100 - (ctx.household.age + ctx.k)) / 100.0, self.lo, self.hi))
        return Decision({POOL: ctx.surplus}, {POOL: _w(eq, 1.0 - eq)})


class SIPPlan(Policy):
    """Separate SIP-calculator plan per goal.

    Each goal gets its own account. At the start, the SIP that reaches ``target * (1 + assumed_inflation)^n``
    in ``n`` years at an *assumed* return (by horizon) is computed with the household's step-up; existing wealth
    is split across goals in proportion to the present value of their needs. If the SIPs exceed the surplus they
    are scaled down pro rata (the rest of the plan is not made up). Each account is invested by remaining
    horizon: long 60/40, medium 30/70, short all debt.
    """

    name = "Per-goal SIP plans"

    def __init__(self, assumed_inflation: float = 0.06, returns: tuple[float, float, float] = (0.10, 0.08, 0.065),
                 emergency_years: int = 3):
        self.pi = assumed_inflation
        self.returns = returns
        self.emergency_years = emergency_years
        self.sip: dict[str, float] = {}
        self.horizon: dict[str, int] = {}

    def _assumed_return(self, n: int) -> float:
        return self.returns[0] if n >= 7 else self.returns[1] if n >= 3 else self.returns[2]

    @staticmethod
    def _weights(remaining: int) -> np.ndarray:
        return _w(0.6, 0.4) if remaining >= 7 else _w(0.3, 0.7) if remaining >= 3 else _w(0.0, 1.0)

    def init_accounts(self, household: Household, goals: list[Goal]):
        g_ = household.step_up
        fv, n_, r_ = {}, {}, {}
        for g in goals:
            n = g.year if g.type != GoalType.RANDOM else self.emergency_years
            n = max(int(n), 1)
            scale = g.retirement_factor if g.type == GoalType.RETIREMENT else 1.0
            fv[g.name] = g.target * scale * (1 + self.pi) ** n
            n_[g.name], r_[g.name] = n, self._assumed_return(n)
        pv = {k: fv[k] / (1 + r_[k]) ** n_[k] for k in fv}
        tot_pv = sum(pv.values()) or 1.0
        w0 = np.asarray(household.initial_wealth, float)
        accounts, sip_raw = {}, {}
        for g in goals:
            k = g.name
            share = pv[k] / tot_pv
            h = Holdings()
            w = self._weights(n_[k])
            h.buy(w * float(w0.sum()) * share)
            accounts[k] = h
            need = max(0.0, fv[k] - float(w0.sum()) * share * (1 + r_[k]) ** n_[k])
            ann = sum((1 + g_) ** j * (1 + r_[k]) ** (n_[k] - j) for j in range(n_[k]))
            sip_raw[k] = need / ann
        scale = min(1.0, max(household.surplus_at(0), 0.0) / max(sum(sip_raw.values()), 1e-9))
        self.sip = {k: v * scale for k, v in sip_raw.items()}
        self.horizon = n_
        return accounts, {g.name: g.name for g in goals}

    def decide(self, ctx: Context) -> Decision:
        contrib, weights = {}, {}
        growth = (1 + ctx.household.step_up) ** ctx.k
        done = {st.goal.name for st in ctx.states if st.settled}
        for a in ctx.accounts:
            n = self.horizon[a]
            contrib[a] = self.sip[a] * growth if (ctx.k < n and a not in done) else 0.0
            weights[a] = self._weights(max(n - ctx.k, 0))
        return Decision(contrib, weights)


class SIPReplan(SIPPlan):
    """SIP plans re-computed every year (a diligent SIP-calculator user).

    Same per-goal accounts, assumed returns/inflation and horizon-based glide as :class:`SIPPlan`, but each year the
    SIP of every unsettled goal is recomputed from its *current* account value and remaining horizon, and the whole
    current surplus is shared pro rata when the required SIPs exceed it. Money freed by finished goals therefore
    flows to the goals still ahead, which the one-shot plan never does.
    """

    name = "Per-goal SIP (annual re-plan)"

    def decide(self, ctx: Context) -> Decision:
        k, step = ctx.k, ctx.household.step_up
        raw, weights = {}, {}
        for st in ctx.states:
            g, a = st.goal, ctx.account_of[st.goal.name]
            if st.settled:
                raw[a] = 0.0
                weights[a] = self._weights(0)
                continue
            n = self.emergency_years if g.type == GoalType.RANDOM else max(g.year - k, 0)
            weights[a] = self._weights(n)
            if n == 0:
                raw[a] = 0.0
                continue
            scale = g.retirement_factor if g.type == GoalType.RETIREMENT else 1.0
            r = self._assumed_return(n)
            fv = g.target * ctx.cum_infl[g.inflation] * scale * (1 + self.pi) ** n
            need = max(0.0, fv - ctx.accounts[a].total * (1 + r) ** n)
            ann = sum((1 + step) ** j * (1 + r) ** (n - j) for j in range(n))
            raw[a] = need / ann
        tot = sum(raw.values())
        s = min(1.0, ctx.surplus / tot) if tot > 1e-9 else 0.0
        return Decision({a: v * s for a, v in raw.items()}, weights)


class RollingSP(Policy):
    """Rolling-horizon stochastic programme: every year refit the scenario generator on data up to that date,
    solve the multistage model on a short tree, and apply only the first-stage decision (and the payments due now).
    """

    def __init__(self, ds, sc_cfg: dict, branching=(4, 3, 3), params: ModelParams | None = None, name: str = "Rolling SP",
                 goal_specific: bool = True, planning_priorities: str | None = None, target_annual: dict | None = None,
                 prior_weight: float = 1.0, time_limit: float = 30.0, mip_gap: float = 0.02, seed: int = 2026,
                 due_now_strict: bool = False, bayes_stein: bool = False,
                 retry_time_limit: float | None = None, cache: dict | None = None):
        self.ds, self.sc_cfg = ds, sc_cfg
        self.branching = list(branching)
        self.params = params or ModelParams()
        self.name = name
        self.goal_specific = goal_specific
        self.planning_priorities = planning_priorities
        self.target_annual = target_annual
        self.prior_weight = prior_weight
        self.kw = dict(time_limit=time_limit, mip_gap=mip_gap)
        self.seed = seed
        self.due_now_strict = due_now_strict     # a high-priority goal due this year gets a 0% shortfall limit
        self.bayes_stein = bayes_stein           # mean returns by Bayes-Stein shrinkage of the data so far
        self.retry_time_limit = retry_time_limit # seconds for the continuous-postponement retry (None = time_limit)
        self.cache = cache                       # solves shared between paths whose inputs are exactly the same (None = off)
        self.bills: list[dict] = []              # high-priority goals due at a decision: amount, money available, share paid
        self.failures = 0
        self.relaxed = 0           # years solved with continuous postponement because the exact solve found nothing
        self.solve_seconds = 0.0

    def reset(self) -> None:
        self.bills = []
        self.failures = 0
        self.relaxed = 0
        self.solve_seconds = 0.0

    # ---- map the engine's goal states to the model's goals as seen at time k
    def _plan_goals(self, ctx: Context) -> list[Goal]:
        out = []
        k = ctx.k
        for st in ctx.states:
            if st.settled:
                continue
            g = st.goal
            tgt = g.target * ctx.cum_infl[g.inflation]           # today's cost in current rupees
            kw = dict(target=tgt)
            if not self.goal_specific:
                kw["inflation"] = "general"
            if self.planning_priorities == "equal":
                kw["priority"] = 1.0
            if g.type == GoalType.FIXED:
                out.append(replace(g, year=g.year - k, **kw))
            elif g.type == GoalType.FLEXIBLE:
                if k < g.year:
                    out.append(replace(g, year=g.year - k, **kw))
                else:
                    out.append(replace(g, year=0, max_postpone=st.window_end() - k, **kw))
            elif g.type == GoalType.RANDOM:
                if st.event_year == k:                           # the event happens now
                    out.append(replace(g, type=GoalType.FIXED, year=0, annual_prob=None, **kw))
                else:
                    out.append(replace(g, **kw))
            else:                                                 # RETIREMENT
                out.append(replace(g, year=g.year - k, **kw))
        if self.due_now_strict:
            out = [replace(g, cvar_limit=0.0) if g.high_priority and g.type == GoalType.FIXED and g.year == 0 else g for g in out]
        return out

    def decide(self, ctx: Context) -> Decision:
        k = ctx.k
        if k >= ctx.K:
            return Decision({POOL: ctx.surplus}, {POOL: _w(0.0, 1.0)})
        if ctx.household.emergency_reserve > 0:
            raise NotImplementedError("the rolling backtest does not support an emergency reserve (it is a planning "
                                      "constraint that the other strategies would not share, so scores would not be comparable)")
        goals = self._plan_goals(ctx)
        pool = ctx.accounts[POOL]
        # every cash flow re-timed to "years from now"; with no cash flows this is the old surplus-times-step-up rule
        hh = replace(ctx.household.shifted(k), initial_wealth=tuple(pool.value), initial_basis=tuple(pool.basis))
        R = ctx.K - k
        branching = self.branching[: max(1, min(R, len(self.branching)))]
        asof = pd.Timestamp(f"{ctx.start + k}-03-31")
        key = None
        if self.cache is not None:
            key = repr((asof, self.seed, k, branching, goals, hh, [list(map(float, h)) for h in (pool.value, pool.basis)], self.params,
                        self.goal_specific, self.target_annual, self.prior_weight, self.bayes_stein, self.kw, self.retry_time_limit))
        try:
            if key is not None and key in self.cache:
                sol, was_relaxed = self.cache[key]
                if sol is None:
                    raise RuntimeError("the same problem already failed")
                self.relaxed += was_relaxed
                return self._apply(ctx, goals, sol)
            gen, _ = fit_generator(self.ds, asof, self.sc_cfg, self.goal_specific, self.target_annual, seed=self.seed + k,
                                    prior_weight=self.prior_weight, bayes_stein=self.bayes_stein)
            tree = build_tree(gen, branching, np.random.default_rng(self.seed + 31 * k), match=True)
            dt = build_decision_tree(tree, goals)
            was_relaxed = 0
            try:
                sol = solve(dt, build_schedules(dt, goals, self.params, hh), hh, self.params, **self.kw)
            except Exception as exc:
                # No feasible integer solution within the time limit. Relax the postponement binaries (an LP, so it is
                # solved exactly and fast) before giving up: a goal may then be paid in instalments, which is close to
                # the integer plan and far better than ignoring the optimiser.
                log.warning("exact solve failed at year %d (%s); retrying with continuous postponement", k, str(exc)[:80])
                relaxed = replace(self.params, binary_postponement=False)
                kw = dict(self.kw, time_limit=self.retry_time_limit or self.kw["time_limit"])
                sol = solve(dt, build_schedules(dt, goals, relaxed, hh), hh, relaxed, **kw)
                was_relaxed = 1
            self.relaxed += was_relaxed
            if key is not None:
                self.cache[key] = (sol, was_relaxed)
        except Exception as exc:                                  # fall back to a neutral 60/40 + default settlement
            log.warning("optimiser failed at year %d (%s); using 60/40", k, exc)
            self.failures += 1
            if key is not None:
                self.cache[key] = (None, 0)
            return Decision({POOL: ctx.surplus}, {POOL: _w(0.6, 0.4)})
        self.solve_seconds += sol.seconds
        return self._apply(ctx, goals, sol)

    def _apply(self, ctx: Context, goals: list[Goal], sol) -> Decision:
        """First-stage decision of a solved plan, and the payments due now."""
        k, pool = ctx.k, ctx.accounts[POOL]
        tot = sol.x[0].sum(0)
        weights = tot / tot.sum() if tot.sum() > 1e-9 else _w(0.0, 1.0)
        invest = float(sol.c[0].sum())
        pay, postpone = {}, set()
        names = [g.name for g in goals]
        for gi, g in enumerate(goals):
            due_now = sol.schedules[gi].elig[0]
            if not due_now:
                continue
            f = float(sol.f[0, gi])
            flexible = sol.schedules[gi].flexible
            if flexible and sol.y[0, gi] < 0.5:
                postpone.add(g.name)
            else:
                pay[g.name] = f
        for st in ctx.states:
            if st.goal.high_priority and st.goal.name in pay:
                self.bills.append(dict(goal=st.goal.name, year=k, due=ctx.amount_due(st), paid_share=pay[st.goal.name],
                                       available=pool.net_liquid(ctx.tau) + ctx.surplus))
        return Decision({POOL: min(invest, ctx.surplus)}, {POOL: weights}, pay, postpone)

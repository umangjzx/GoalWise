"""Turn a :class:`PlanRequest` into model objects, solve it and shape the result as JSON-friendly data."""
from __future__ import annotations

import json
import math
import time
from typing import Any, Callable

import numpy as np
import pandas as pd

from src.model.drawdown import retirement_check
from src.model.goals import ASSETS, FixedAccount, GoalType, Household, IncomeChange, Loan, ModelParams
from src.model.io import goal_from_dict
from src.model.plan import optimise, value_of_stochastic_solution
from src.model.report import summary

from .context import ScenarioContext
from .schemas import PlanRequest

def inr_plain(x: float) -> str:
    """Rupees as a short readable string for messages (lakh / crore)."""
    x = float(x)
    if x >= 1e7:
        return f"Rs {x / 1e7:.2f} crore"
    if x >= 1e5:
        return f"Rs {x / 1e5:.2f} lakh"
    return f"Rs {x:,.0f}"


def cashflow_summary(hh: Household, goals: list, sol) -> dict[str, Any]:
    """What the loans, accounts, income changes and emergency reserve do to the plan, for the results page and exports."""
    horizon = min(40, max([int(g.year or 0) + int(g.max_postpone) for g in goals] + [1]))
    years = list(range(horizon + 1))
    plain = Household(surplus=hh.surplus, step_up=hh.step_up)
    out: dict[str, Any] = dict(
        years=years,
        usual_surplus=[_num(plain.surplus_at(t)) for t in years],
        investable=[_num(hh.surplus_at(t)) for t in years],
        loans=[dict(name=ln.name, per_year=_num(ln.emi), years=ln.years) for ln in hh.loans],
        accounts=[dict(name=a.name, payout=_num(a.payout()), payout_year=a.years, balance=_num(a.balance()),
                       from_surplus=a.from_surplus, payout_share=a.payout_share) for a in hh.accounts],
        income_changes=[dict(from_year=c.from_year, to_year=c.to_year, factor=c.factor) for c in hh.income_changes],
        emergency=None,
    )
    warnings: list[str] = []
    beyond = [a.name for a in hh.accounts if a.years > sol.dt.T]
    if beyond:
        warnings.append(f"Payouts from {', '.join(beyond)} arrive after the {sol.dt.T}-year scenario tree: the contributions reduce what you can "
                        "invest in the first years, but the payout is only counted through the terminal credit for later goals.")
    if hh.emergency_reserve > 0:
        short = sol.emergency_short if sol.emergency_short is not None else np.zeros(sol.dt.n)
        infl = sol.dt.cum_infl["general"]
        need = hh.emergency_reserve * infl
        cover = np.clip(1.0 - short / need, 0.0, 1.0)
        held_now = float(sol.x[0, :, 1].sum())
        out["emergency"] = dict(reserve=_num(hh.emergency_reserve), held_now=_num(held_now),
                                covered_now=bool(cover[0] > 0.999), worst_cover=_num(cover.min()),
                                mean_cover=_num(float((sol.dt.prob * cover).sum() / sol.dt.prob.sum())))
        if cover[0] <= 0.999:
            warnings.append(f"Your emergency fund of {inr_plain(hh.emergency_reserve)} cannot be fully held in debt today "
                            f"(only {cover[0] * 100:.0f}% is covered): you do not have enough money yet.")
        elif cover.min() < 0.95:
            warnings.append(f"In some futures the emergency fund is only {cover.min() * 100:.0f}% covered later on, because "
                            "goals fall due while markets are weak.")
    out["warnings"] = warnings
    return out


SMALL_TREE_LEAVES = 100     # below this the first-stage asset split is visibly seed-dependent (measured, see README)

DISCLAIMER = (
    "This is a planning and decision-support tool built for academic research. It is not investment, tax or legal "
    "advice and is not a recommendation to buy or sell any security. Results come from simulations on historical "
    "Indian market data and simplified assumptions; they are not forecasts and the future can differ materially."
)


def build_case(req: PlanRequest, ctx: ScenarioContext) -> tuple[Household, list, ModelParams]:
    """Validate and convert a request (raises ValueError with a readable message)."""
    h = req.household
    wealth = tuple(getattr(h.initial_wealth, a) for a in ASSETS)
    basis = tuple(getattr(h.initial_basis, a) for a in ASSETS) if h.initial_basis is not None else None
    hh = Household(
        surplus=h.surplus, step_up=h.step_up, initial_wealth=wealth, initial_basis=basis, age=h.age,
        income_changes=tuple(IncomeChange(c.from_year, c.factor, c.to_year) for c in h.income_changes),
        loans=tuple(Loan(x.name, 12.0 * x.monthly_emi, x.years_left) for x in h.loans),
        accounts=tuple(FixedAccount(a.name, a.yearly_contribution, a.rate, a.years_to_payout, a.payout_share,
                                    a.from_surplus, a.growth) for a in h.accounts),
        emergency_reserve=h.emergency_months * h.monthly_expenses)
    horizon = max([int(g.year or 0) + int(g.max_postpone) for g in req.goals] + [1])
    bad = hh.first_negative_year(min(horizon, 40))
    if bad is not None:
        raise ValueError(f"Loan payments and account contributions exceed the money you can invest in year {bad} "
                         f"(about {inr_plain(-hh.surplus_at(bad))} short). Lower them, raise the surplus, or mark an "
                         "account's contribution as already deducted from your pay.")
    goals = []
    for g in req.goals:
        d = g.model_dump(exclude_none=True)
        if g.type == "RETIREMENT" and "retire_age" not in d:
            d["retire_age"] = max(h.age + int(g.year or 0), 40)
        if g.type == "RETIREMENT" and d["retire_age"] > ctx.life.max_age:
            raise ValueError(f"{g.name}: retire_age must be at most {ctx.life.max_age}")
        if g.high_priority and g.type == "FIXED" and g.year == 0 and g.cvar_limit is None:
            d["cvar_limit"] = 0.0        # a protected cost due now gets no shortfall tolerance (docs/engine-test-2-results.md)
        goals.append(goal_from_dict(d, ctx.life, h.age, req.settings.retirement_real_gap))
    s = req.settings
    params = ModelParams(alpha=s.alpha, default_cvar_limit=s.default_cvar_limit, equity_cap=s.equity_cap,
                         binary_postponement=s.binary_postponement)
    return hh, goals, params


def records(df: pd.DataFrame, index_name: str | None = None) -> list[dict]:
    """DataFrame -> list of JSON records (NaN/inf become null)."""
    if df is None or len(df) == 0:
        return []
    d = df.reset_index() if index_name is None else df.rename_axis(index_name).reset_index()
    d = d.replace([np.inf, -np.inf], np.nan)
    return json.loads(d.to_json(orient="records"))


def _num(x: Any) -> float | None:
    x = float(x)
    return x if math.isfinite(x) else None


RETIREMENT_PATHS = 2000     # simulated retirements per retirement goal
STABLE_SPREAD = 0.10        # an asset share that moves by less than this across seeds counts as stable


def stability_check(ctx: ScenarioContext, goals: list, hh: Household, params: ModelParams, s, sol0, S0: dict,
                    say: Callable[[str], None]) -> dict:
    """Re-solve on trees drawn with other seeds and report how much today's decision moves."""
    runs = [(s.seed, S0["first_stage"]["asset_split"], S0["goals"]["p_fully_funded"])]
    kw = dict(time_limit=s.time_limit, mip_gap=s.mip_gap)
    for k in range(1, s.stability_seeds + 1):
        say(f"Checking stability: solve {k + 1} of {s.stability_seeds + 1}")
        seed = s.seed + 1000 * k
        sol = optimise(ctx.tree(s.branching, seed, s.return_view), goals, hh, params, **kw)
        S = summary(sol)
        runs.append((seed, S["first_stage"]["asset_split"], S["goals"]["p_fully_funded"]))
    split = {}
    for a in ASSETS:
        v = [float(r[1][a]) for r in runs]
        split[a] = dict(values=v, min=min(v), max=max(v), mean=float(np.mean(v)), spread=max(v) - min(v))
    prob = {g: dict(min=float(min(r[2][g] for r in runs)), max=float(max(r[2][g] for r in runs))) for g in runs[0][2].index}
    widest = max(v["spread"] for v in split.values())
    verdict = "stable" if widest <= STABLE_SPREAD else "varies"
    leaves = int(np.prod(s.branching))
    msg = (f"Across {len(runs)} solves with different random seeds, today's asset split moved by up to {widest * 100:.0f} percentage "
           f"points ({leaves} futures). Treat the split as a range, not a point, or use more futures." if verdict == "varies" else
           f"Across {len(runs)} solves with different random seeds, today's asset split moved by at most {widest * 100:.0f} percentage points.")
    return dict(runs=len(runs), seeds=[r[0] for r in runs], asset_split=split, p_fully_funded=prob, widest_spread=widest,
                threshold=STABLE_SPREAD, verdict=verdict, message=msg)


def solve_plan(req: PlanRequest, ctx: ScenarioContext, report: Callable[[str], None] | None = None) -> dict:
    """Solve a request. ``report(phase)`` is called as the work moves through its phases (shown to the user)."""
    say = report or (lambda _: None)
    t0 = time.time()
    hh, goals, params = build_case(req, ctx)
    s = req.settings
    say("Building scenarios from historical data" if s.return_view == "historical" else "Building scenarios from historical data and long-run return assumptions")
    tree = ctx.tree(s.branching, s.seed, s.return_view)
    kw = dict(time_limit=s.time_limit, mip_gap=s.mip_gap)
    say("Optimising your plan")
    sol = optimise(tree, goals, hh, params, **kw)
    say("Preparing results")
    S = summary(sol)
    fs = S["first_stage"]

    by_goal = fs["by_goal"].join(fs["holdings_by_goal"].rename(columns={a: f"{a}_value" for a in ASSETS}))
    out: dict[str, Any] = dict(
        status=sol.status,
        objective=_num(sol.objective),
        size=S["size"],
        first_stage=dict(invest_now=_num(fs["invest_now"]), surplus_available=_num(fs["surplus_available"]),
                         root_tax=_num(fs["root_tax"]), asset_split={k: _num(v) for k, v in fs["asset_split"].items()},
                         by_goal=records(by_goal, "goal")),
        goals=records(S["goals"], "goal"),
        give_way=records(S["give_way"], "goal"),
        postponement=records(S["postponement"]),
        wealth_fan=records(S["wealth_fan"], "year"),
        solver=dict(status=sol.status, gap=_num(sol.mip_gap) if sol.mip_gap is not None else None, seconds=round(sol.seconds, 2),
                    time_limit=s.time_limit, requested_gap=s.mip_gap),
    )
    warnings = []
    if hh.has_cashflows:
        out["cashflow"] = cashflow_summary(hh, goals, sol)
        warnings.extend(out["cashflow"].pop("warnings"))
    if ctx.life.is_placeholder and any(g.type == GoalType.RETIREMENT for g in goals):
        warnings.append("The life table is a synthetic placeholder: the retirement corpus is illustrative only.")
    beyond = [g.name for g in goals if g.type != GoalType.RANDOM and g.year is not None and g.year > tree.n_stages]
    if beyond:
        warnings.append(f"{', '.join(beyond)} fall beyond the {tree.n_stages}-year scenario tree and are valued with a "
                        "terminal credit rather than simulated year by year.")
    leaves = int(np.prod(s.branching))
    if leaves < SMALL_TREE_LEAVES:
        warnings.append(f"Only {leaves} simulated futures: with so few, the suggested asset split can change noticeably if the random "
                        f"seed changes. Use at least {SMALL_TREE_LEAVES} futures (for example 6, 5, 4) for a steadier answer.")
    if "optimal" not in sol.status.lower():
        warnings.append(f"The solver stopped with status '{sol.status}' (time limit or gap); the plan may be slightly sub-optimal.")
    if hh.surplus <= 0 and sum(hh.initial_wealth) <= 0:
        warnings.append("No surplus and no existing wealth: nothing can be invested.")

    if s.stability_seeds:
        out["stability"] = stability_check(ctx, goals, hh, params, s, sol, S, say)
        if out["stability"]["verdict"] != "stable":
            warnings.append(out["stability"]["message"])

    if s.compute_vss:
        say("Comparing with a plan that ignores uncertainty")
        v = value_of_stochastic_solution(tree, goals, hh, params, sp=sol, **kw)
        out["vss"] = dict(rp=_num(v.sp.objective), eev=_num(v.eev.objective), ev=_num(v.ev.objective),
                          vss=_num(v.vss), vss_relative=_num(v.vss_relative),
                          ev_asset_split=dict(zip(ASSETS, (float(x) for x in v.ev.x[0].sum(0) / max(v.ev.x[0].sum(), 1e-12)))))
    ret_goals = [g for g in goals if g.type == GoalType.RETIREMENT and g.retirement_factor]
    boot = ctx.bootstrap(s.return_view) if (s.retirement_check and ret_goals) else None
    if boot is not None:
        say("Simulating retirement")
        checks = []
        for g in ret_goals:
            chk = retirement_check(g.target, g.retirement_factor, hh.age + int(g.year), ctx.life, boot, n_paths=RETIREMENT_PATHS, seed=s.seed)
            checks.append(dict(goal=g.name, **chk))
        out["retirement_check"] = checks
        for c in checks:
            if c["share_for_90"] is not None and c["share_for_90"] > 1.0:
                warnings.append(f"{c['goal']}: the corpus this goal aims for is an average. If you retired with exactly that, the money would run out "
                                f"before death in {c['rows'][2]['ruin_prob'] * 100:.0f}% of simulated lives; about "
                                f"{c['share_for_90'] * 100:.0f}% of it gives 90% confidence.")
    out["warnings"] = warnings
    out["meta"] = dict(ctx.meta_for(s.return_view), branching=list(s.branching), leaves=int(np.prod(s.branching)),
                       life_table_placeholder=bool(ctx.life.is_placeholder), wall_seconds=round(time.time() - t0, 1),
                       disclaimer=DISCLAIMER)
    return out

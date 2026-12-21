from dataclasses import replace

import numpy as np
import pytest

from src.data.lifetable import LifeTable
from src.model.dtree import build_decision_tree, build_schedules, expected_value_tree
from src.model.goals import (Goal, GoalType, Household, ModelParams, TaxRates, hazard_from_lifetable,
                             retirement_factor)
from src.model.plan import optimise, shift_goals, value_of_stochastic_solution
from src.model.report import _cvar, give_way_first, goal_statistics, postponement_plan, summary
from src.model.stochastic import solve
from src.scenarios.tree import ScenarioTree

NAMES = ["equity", "debt", "gold", "infl_general"]


def toy_tree(T, child_returns, infl=0.0):
    """Every node has len(child_returns) equally likely children with the given [equity, debt, gold] rates."""
    b = len(child_returns)
    parent, prob, values, state = [np.empty(0, int)], [np.ones(1)], [np.empty((0, 4))], [np.zeros(1, int)]
    nodes = 1
    for _ in range(T):
        parent.append(np.repeat(np.arange(nodes), b))
        prob.append(np.full(nodes * b, 1.0 / b))
        values.append(np.array([list(child_returns[k % b]) + [infl] for k in range(nodes * b)]))
        state.append(np.zeros(nodes * b, int))
        nodes *= b
    return ScenarioTree(NAMES, 3, [b] * T, parent, prob, values, state)


NO_TIEBREAK = ModelParams(wealth_tiebreak=0.0, tax=TaxRates(0, 0, 0))


def check_invariants(sol, tol=1e-2):
    """Wealth balance, budget, no short selling, transfers net to zero, f in [0, 1]."""
    dt, hh, G = sol.dt, sol.household, len(sol.schedules)
    assert sol.x.min() >= -tol
    for i in range(1, dt.n):
        p = dt.parent[i]
        for g, sc in enumerate(sol.schedules):
            lhs = sol.x[i, g].sum()
            w = sc.due[i] * sol.f[i, g] if sc.kind == "lump" else 0.0
            rhs = (dt.R[i] * sol.x[p, g]).sum() - w - sol.tax[i, g] + sol.c[i, g] + sol.m[i, g]
            assert lhs == pytest.approx(rhs, abs=max(tol, 1e-7 * abs(rhs)))
        assert sol.c[i].sum() <= hh.surplus_at(int(dt.stage[i])) + tol
        assert sol.m[i].sum() == pytest.approx(0.0, abs=tol)
    assert sol.c[0].sum() <= hh.surplus_at(0) + tol
    assert sol.f.min() >= -tol and sol.f.max() <= 1 + tol


# ------------------------------------------------------------------------------------------------ inputs
def test_goal_validation():
    with pytest.raises(ValueError):
        Goal("x", 1.0, GoalType.FIXED)                                  # needs a year
    with pytest.raises(ValueError):
        Goal("x", 1.0, GoalType.RANDOM)                                 # needs a probability
    with pytest.raises(ValueError):
        Goal("x", 1.0, GoalType.FIXED, year=3, max_postpone=2)          # only FLEXIBLE can be postponed
    with pytest.raises(ValueError):
        Goal("x", 1.0, GoalType.FIXED, year=3, inflation="nope")
    with pytest.raises(ValueError):
        Goal("x", 1.0, GoalType.RETIREMENT, year=10)                    # needs retirement_factor


def test_retirement_factor_and_hazard_from_life_table():
    qx = np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)])
    lt = LifeTable("total", qx)
    f_pos = retirement_factor(lt, 60, 0.0)
    assert f_pos == pytest.approx(lt.expected_remaining_life(60) + 1.0, rel=0.05)        # undiscounted ~ life expectancy
    assert retirement_factor(lt, 60, 0.03) < f_pos                                       # discounting shrinks it
    assert retirement_factor(lt, 75, 0.0) < f_pos                                        # older retiree needs less
    h = hazard_from_lifetable(lt, 50, 5)
    assert np.allclose(h, qx[50:55])                                                     # conditional hazard = qx


# ------------------------------------------------------------------------------------------------ decision tree
def test_event_expansion_probabilities():
    tree = toy_tree(2, [(0.1, 0.05, 0.0), (-0.1, 0.05, 0.0)])
    goals = [Goal("emergency", 100_000, GoalType.RANDOM, annual_prob=0.1)]
    dt = build_decision_tree(tree, goals)
    for t in range(3):
        assert dt.prob[dt.stage_nodes[t]].sum() == pytest.approx(1.0)
    leaves = dt.leaves
    assert dt.prob[leaves][dt.occ_ever[leaves, 0]].sum() == pytest.approx(1 - 0.9**2)
    assert dt.n > tree.n_nodes(1) + tree.n_nodes(2) + 1                                   # events add nodes
    # the event never occurs twice along a path
    for leaf in leaves:
        assert dt.occ_now[dt.path(int(leaf)), 0].sum() <= 1


def test_expected_value_tree_is_the_mean_path():
    tree = toy_tree(2, [(0.30, 0.05, 0.0), (-0.10, 0.05, 0.0)])
    ev = expected_value_tree(tree)
    assert ev.branching == [1, 1]
    assert ev.values[1][0][0] == pytest.approx(0.10) and ev.values[2][0][1] == pytest.approx(0.05)


# ------------------------------------------------------------------------------------------------ optimisation
def test_deterministic_goal_is_funded_and_accounting_balances():
    tree = toy_tree(2, [(0.0, 0.06, 0.0)], infl=0.05)
    goals = [Goal("edu", 1_000_000, GoalType.FIXED, year=2, high_priority=True)]
    sol = optimise(tree, goals, Household(surplus=400_000, step_up=0.0), NO_TIEBREAK)
    assert sol.status.lower().startswith("optimal") or "optimal" in sol.status.lower()
    assert sol.loss()[0, 0] == pytest.approx(0.0, abs=1e-6)
    check_invariants(sol)
    # due at year 2: 1e6 * 1.05^2
    assert goal_statistics(sol).loc["edu", "p_fully_funded"] == pytest.approx(1.0)


def test_capital_gains_tax_on_redemption_matches_hand_calculation():
    # debt +10% in year 1; 400k now + 400k at t=1; goal of 1,000,000 due at t=1 cannot be fully funded.
    tree = toy_tree(1, [(0.0, 0.10, 0.0)])
    goals = [Goal("g", 1_000_000, GoalType.FIXED, year=1)]
    hh = Household(surplus=400_000, step_up=0.0)
    free = optimise(tree, goals, hh, ModelParams(wealth_tiebreak=0.0, tax=TaxRates(0, 0, 0)))
    taxed = optimise(tree, goals, hh, ModelParams(wealth_tiebreak=0.0, tax=TaxRates(0.0, 0.30, 0.0)))
    assert free.f[1, 0] == pytest.approx(0.84)
    gain_share = 1 - 1 / 1.10
    assert taxed.f[1, 0] == pytest.approx((840_000 - 0.30 * gain_share * 440_000) / 1_000_000, abs=1e-6)
    check_invariants(taxed)


def test_flexible_goal_is_postponed_when_that_funds_it_fully():
    tree = toy_tree(2, [(0.0, 0.0, 0.0)])
    goal = Goal("home", 1_200_000, GoalType.FLEXIBLE, year=1, max_postpone=1, postpone_penalty=0.10)
    sol = optimise(tree, [goal], Household(surplus=500_000, step_up=0.0), NO_TIEBREAK)
    dt = sol.dt
    y1, y2 = sol.y[dt.stage_nodes[1], 0], sol.y[dt.stage_nodes[2], 0]
    assert y1.sum() == 0 and y2.sum() == 1 and sol.f[dt.stage_nodes[2], 0].sum() == pytest.approx(1.0)
    plan = postponement_plan(sol)
    assert plan.set_index("year").loc[2, "p_paid_by_then"] == pytest.approx(1.0)
    assert sol.objective == pytest.approx(1.0 - 0.10, abs=1e-6)                           # funded, one year late
    check_invariants(sol)


def test_flexible_goal_not_postponed_if_penalty_is_prohibitive_and_money_is_short():
    tree = toy_tree(2, [(0.0, 0.0, 0.0)])
    goal = Goal("home", 1_200_000, GoalType.FLEXIBLE, year=1, max_postpone=1, postpone_penalty=5.0)
    sol = optimise(tree, [goal], Household(surplus=500_000, step_up=0.0), NO_TIEBREAK)
    dt = sol.dt
    assert sol.y[dt.stage_nodes[1], 0].sum() == 1                                          # pay what we can at once
    assert sol.f[dt.stage_nodes[1], 0].max() == pytest.approx(1_000_000 / 1_200_000)


def test_cvar_constraint_limits_risk_taking():
    # equity +60% / -20%, debt +5%; goal 3.0m cannot be fully funded safely (safe funding 68%, equity gamble 73% on average)
    tree = toy_tree(1, [(0.60, 0.05, 0.0), (-0.20, 0.05, 0.0)])
    hh = Household(surplus=1_000_000, step_up=0.0)
    free = Goal("g", 3_000_000, GoalType.FIXED, year=1)
    capped = Goal("g", 3_000_000, GoalType.FIXED, year=1, high_priority=True, cvar_limit=0.35)
    p = ModelParams(wealth_tiebreak=0.0, tax=TaxRates(0, 0, 0), cvar_slack_penalty=1e4)
    s_free = optimise(tree, [free], hh, p)
    s_cap = optimise(tree, [capped], hh, p)
    eq = lambda s: s.x[0, 0, 0]
    assert eq(s_free) == pytest.approx(1_000_000, rel=1e-6)                 # unconstrained: all-in on equity
    assert eq(s_cap) == pytest.approx(400_000, rel=1e-4)                    # derived: x_e <= 0.4m keeps tail loss <= 0.35
    stats = goal_statistics(s_cap)
    assert stats.loc["g", "cvar_shortfall_frac"] <= 0.35 + 1e-6
    assert stats.loc["g", "cvar_violation"] == pytest.approx(0.0, abs=1e-6)
    assert goal_statistics(s_free).loc["g", "cvar_shortfall_frac"] == pytest.approx(0.4, abs=1e-6)


def test_priority_decides_which_beyond_tree_goal_is_funded_first():
    tree = toy_tree(1, [(0.0, 0.06, 0.0)])
    hi = Goal("hi", 5_000_000, GoalType.FIXED, year=8, priority=3.0)
    lo = Goal("lo", 5_000_000, GoalType.FIXED, year=8, priority=1.0)
    sol = optimise(tree, [hi, lo], Household(surplus=300_000, step_up=0.0), ModelParams(wealth_tiebreak=0.0))
    leaf = sol.dt.leaves[0]
    assert sol.qL[leaf, 0] > sol.qL[leaf, 1]
    stats = goal_statistics(sol)
    assert stats.loc["hi", "exp_shortfall_frac"] < stats.loc["lo", "exp_shortfall_frac"]
    order = give_way_first(sol)
    assert order.index[0] == "lo" and order.loc["lo", "gives_way_order"] == 1


def test_transfers_never_hurt():
    tree = toy_tree(2, [(0.15, 0.06, 0.05), (-0.05, 0.06, 0.05)], infl=0.04)
    goals = [Goal("a", 600_000, GoalType.FIXED, year=1, priority=2.0), Goal("b", 900_000, GoalType.FIXED, year=2)]
    hh = Household(surplus=350_000, step_up=0.0)
    on = optimise(tree, goals, hh, ModelParams(allow_transfers=True))
    off = optimise(tree, goals, hh, ModelParams(allow_transfers=False))
    assert on.objective >= off.objective - 1e-7
    check_invariants(on)


def test_random_goal_event_branching_and_reserve():
    tree = toy_tree(2, [(0.05, 0.06, 0.0), (-0.02, 0.06, 0.0)])
    goals = [Goal("medical", 200_000, GoalType.RANDOM, inflation="general", annual_prob=0.1, priority=2.0,
                  high_priority=True, cvar_limit=0.0)]
    sol = optimise(tree, goals, Household(surplus=300_000, step_up=0.0), ModelParams(alpha=0.9))
    check_invariants(sol)
    stats = goal_statistics(sol)
    assert stats.loc["medical", "p_needed"] == pytest.approx(1 - 0.81)
    assert stats.loc["medical", "p_fully_funded"] == pytest.approx(1.0)


def test_retirement_goal_within_tree_needs_a_corpus():
    tree = toy_tree(2, [(0.0, 0.0, 0.0)])
    ret = Goal("retire", 50_000, GoalType.RETIREMENT, year=2, retirement_factor=10.0)       # corpus 500,000
    sol = optimise(tree, [ret], Household(surplus=300_000, step_up=0.0), NO_TIEBREAK)
    assert sol.f[sol.dt.stage_nodes[2], 0].max() == pytest.approx(1.0)
    assert sol.x[sol.dt.stage_nodes[2], 0].sum(1).max() >= 500_000 - 1e-3


def test_vss_is_nonnegative_and_zero_without_uncertainty():
    goals = [Goal("g", 3_000_000, GoalType.FIXED, year=1, high_priority=True, cvar_limit=0.35)]
    hh = Household(surplus=1_000_000, step_up=0.0)
    p = ModelParams(wealth_tiebreak=0.0, tax=TaxRates(0, 0, 0), cvar_slack_penalty=1e4)
    r = value_of_stochastic_solution(toy_tree(1, [(0.60, 0.05, 0.0), (-0.20, 0.05, 0.0)]), goals, hh, p)
    assert r.vss >= -1e-7 and r.eev.objective <= r.sp.objective + 1e-7
    assert r.vss > 1e-3                                                                      # mean-return plan ignores the downside
    r0 = value_of_stochastic_solution(toy_tree(1, [(0.05, 0.05, 0.0)]), goals, hh, p)
    assert r0.vss == pytest.approx(0.0, abs=1e-7)


def test_equity_cap_is_respected():
    tree = toy_tree(1, [(0.50, 0.05, 0.0), (0.20, 0.05, 0.0)])
    goals = [Goal("g", 100_000, GoalType.FIXED, year=1)]
    sol = optimise(tree, goals, Household(surplus=1_000_000, step_up=0.0), ModelParams(equity_cap=0.4, wealth_tiebreak=0.5))
    assert sol.x[0, 0, 0] <= 0.4 * sol.x[0, 0].sum() + 1e-6


def test_initial_wealth_with_unrealised_gains_is_taxed_when_sold():
    tree = toy_tree(1, [(0.0, 0.0, 0.0)])
    goals = [Goal("g", 100_000, GoalType.FIXED, year=1)]
    hh = Household(surplus=0.0, step_up=0.0, initial_wealth=(200_000, 0.0, 0.0), initial_basis=(100_000, 0.0, 0.0))
    # force everything out of equity
    sol = optimise(tree, goals, hh, ModelParams(equity_cap=0.0, tax=TaxRates(0.125, 0.3, 0.125)))
    assert sol.root_tax == pytest.approx(0.125 * 0.5 * 200_000)
    assert sol.x[0].sum() == pytest.approx(200_000 - sol.root_tax)


def test_shift_goals_rolls_the_horizon():
    gs = [Goal("a", 1.0, GoalType.FIXED, year=3), Goal("b", 1.0, GoalType.FIXED, year=1),
          Goal("r", 1.0, GoalType.RANDOM, annual_prob=[0.1, 0.2, 0.3])]
    out = shift_goals(gs, 2)
    assert [g.name for g in out] == ["a", "r"] and out[0].year == 1 and out[1].annual_prob == [0.3]


def test_cvar_helper():
    v = np.array([0.0, 0.2, 1.0, 0.5])
    p = np.array([0.4, 0.3, 0.1, 0.2])
    assert _cvar(v, p, 0.9) == pytest.approx(1.0)                      # worst 10% = the 1.0 outcome
    assert _cvar(v, p, 0.7) == pytest.approx((0.1 * 1.0 + 0.2 * 0.5) / 0.3)


def test_matched_bootstrap_tree_end_to_end(joint):
    """Smoke test on a real-style scenario tree: solves, accounting balances, report runs."""
    from src.scenarios.bootstrap import BlockBootstrap
    from src.scenarios.generators import BootstrapGenerator
    from src.scenarios.tree import build_tree

    gen = BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=6000)
    tree = build_tree(gen, [3, 3, 3], np.random.default_rng(5), match=True)
    goals = [
        Goal("education", 1_500_000, GoalType.FIXED, year=3, priority=3.0, high_priority=True),
        Goal("home", 2_500_000, GoalType.FLEXIBLE, year=2, max_postpone=1, priority=2.0),
        Goal("medical", 300_000, GoalType.RANDOM, annual_prob=0.05, priority=2.5, high_priority=True),
        Goal("retire", 600_000, GoalType.RETIREMENT, year=20, retirement_factor=12.0, priority=1.0),
    ]
    sol = optimise(tree, goals, Household(surplus=800_000, step_up=0.05), ModelParams())
    check_invariants(sol)
    out = summary(sol)
    assert set(out["goals"].index) == {g.name for g in goals}
    assert out["goals"]["p_fully_funded"].between(0, 1).all()
    assert out["first_stage"]["invest_now"] <= 800_000 + 1e-3


def test_terminal_need_is_reduced_by_future_saving():
    tree = toy_tree(1, [(0.0, 0.0, 0.0)])
    goals = [Goal("far", 5_000_000, GoalType.FIXED, year=6)]
    hh = Household(surplus=500_000, step_up=0.0)
    dt = build_decision_tree(tree, goals)
    leaf = dt.leaves[0]
    none = build_schedules(dt, goals, ModelParams(terminal_savings_credit=0.0, terminal_return=0.0,
                                                  expected_inflation={k: 0.0 for k in ("general", "education", "health", "housing")}), hh)
    half = build_schedules(dt, goals, ModelParams(terminal_savings_credit=0.5, terminal_return=0.0,
                                                  expected_inflation={k: 0.0 for k in ("general", "education", "health", "housing")}), hh)
    assert none[0].loss_credit[leaf] == pytest.approx(5_000_000)
    # future surplus after the 1-year tree: years 2..6 -> 5 x 500k = 2.5m; half counts = 1.25m; need 5m -> coverage 25%
    assert half[0].loss_credit[leaf] == pytest.approx(5_000_000 * 0.75)


def test_goal_due_now_is_paid_at_the_root():
    tree = toy_tree(1, [(0.0, 0.0, 0.0)])
    goals = [Goal("now", 500_000, GoalType.FIXED, year=0, priority=2.0)]
    hh = Household(surplus=0.0, step_up=0.0, initial_wealth=(0.0, 1_000_000.0, 0.0))
    sol = optimise(tree, goals, hh, NO_TIEBREAK)
    assert sol.f[0, 0] == pytest.approx(1.0)
    assert sol.x[0].sum() == pytest.approx(500_000)
    assert sol.loss()[0, 0] == pytest.approx(0.0, abs=1e-6)


def test_flexible_goal_due_now_can_wait_when_money_arrives_later():
    tree = toy_tree(1, [(0.0, 0.0, 0.0)])
    goals = [Goal("home", 1_200_000, GoalType.FLEXIBLE, year=0, max_postpone=1, postpone_penalty=0.1)]
    hh = Household(surplus=500_000, step_up=0.0, initial_wealth=(0.0, 400_000.0, 0.0))
    sol = optimise(tree, goals, hh, NO_TIEBREAK)
    assert sol.y[0, 0] == 0 and sol.y[1, 0] == 1 and sol.f[1, 0] == pytest.approx(1.0)      # 400k+500k+500k at t=1
    check_invariants(sol)


# ------------------------------------------------------------------------------------------------ richer cash flows
from src.model.goals import FixedAccount, IncomeChange, Loan       # noqa: E402


def test_cashflow_helpers_by_hand():
    hh = Household(surplus=1_000_000, step_up=0.10,
                   income_changes=(IncomeChange(2, 0.5, 4),), loans=(Loan("car", 120_000, 3),),
                   accounts=(FixedAccount("PPF", 100_000, 0.0, 2), FixedAccount("EPF", 50_000, 0.0, 2, from_surplus=False)))
    assert hh.surplus_at(0) == pytest.approx(1_000_000 - 120_000 - 100_000)
    assert hh.surplus_at(1) == pytest.approx(1_100_000 - 120_000 - 100_000)
    assert hh.surplus_at(2) == pytest.approx(1_210_000 * 0.5 - 120_000 + 200_000 + 100_000)       # halved, payouts of PPF and EPF
    assert hh.surplus_at(3) == pytest.approx(1_331_000 * 0.5)                                    # loan paid off
    assert hh.surplus_at(4) == pytest.approx(1_464_100)                                          # income back to normal
    assert hh.first_negative_year(6) is None
    assert Household(surplus=100_000, loans=(Loan("big", 150_000, 2),)).first_negative_year(5) == 0
    acc = FixedAccount("NPS", 100_000, 0.10, 2, payout_share=0.6)
    assert acc.balance() == pytest.approx(100_000 * 1.1 ** 2 + 100_000 * 1.1)
    assert acc.payout() == pytest.approx(0.6 * acc.balance())
    s = hh.scaled(1e5)
    assert s.surplus_at(2) == pytest.approx(hh.surplus_at(2) / 1e5)


def test_loan_and_income_change_shrink_what_can_be_invested():
    tree = toy_tree(2, [(0.0, 0.0, 0.0)])
    goals = [Goal("g", 900_000, GoalType.FIXED, year=2)]
    base = optimise(tree, goals, Household(surplus=400_000, step_up=0.0), NO_TIEBREAK)
    loan = optimise(tree, goals, Household(surplus=400_000, step_up=0.0, loans=(Loan("l", 100_000, 3),)), NO_TIEBREAK)
    cut = optimise(tree, goals, Household(surplus=400_000, step_up=0.0, income_changes=(IncomeChange(1, 0.0, 2),)), NO_TIEBREAK)
    assert base.f[2, 0] == pytest.approx(1.0)                           # 3 x 400k = 1.2m >= 900k
    assert loan.f[2, 0] == pytest.approx(900_000 / 900_000)             # 3 x 300k = 900k, just enough
    assert cut.f[2, 0] == pytest.approx(800_000 / 900_000)              # no saving in year 1: 400k + 0 + 400k
    for sol in (base, loan, cut):
        check_invariants(sol)
    assert cut.c[1].sum() == pytest.approx(0.0, abs=1e-6)


def test_account_payout_funds_a_goal():
    tree = toy_tree(2, [(0.0, 0.0, 0.0)])
    goals = [Goal("g", 1_000_000, GoalType.FIXED, year=2)]
    hh = Household(surplus=300_000, step_up=0.0)
    without = optimise(tree, goals, hh, NO_TIEBREAK)
    ppf = Household(surplus=300_000, step_up=0.0, accounts=(FixedAccount("PPF", 100_000, 0.0, 2, from_surplus=False),))
    with_ppf = optimise(tree, goals, ppf, NO_TIEBREAK)
    assert without.f[2, 0] == pytest.approx(0.9)                        # 3 x 300k
    assert with_ppf.f[2, 0] == pytest.approx(1.0)                       # + 200k payout at year 2
    check_invariants(with_ppf)


def test_cashflows_that_exceed_the_surplus_are_rejected():
    tree = toy_tree(1, [(0.0, 0.0, 0.0)])
    goals = [Goal("g", 100_000, GoalType.FIXED, year=1)]
    with pytest.raises(ValueError, match="year 0"):
        optimise(tree, goals, Household(surplus=100_000, loans=(Loan("l", 150_000, 2),)), NO_TIEBREAK)


def test_emergency_reserve_is_held_in_debt_and_goes_short_when_it_cannot_be():
    # equity beats debt, so without a reserve the optimiser holds no debt
    tree = toy_tree(2, [(0.30, 0.02, 0.0), (0.30, 0.02, 0.0)], infl=0.0)
    goals = [Goal("g", 2_000_000, GoalType.FIXED, year=2)]
    hh = Household(surplus=600_000, step_up=0.0, initial_wealth=(500_000.0, 0.0, 0.0))
    free = optimise(tree, goals, hh, NO_TIEBREAK)
    held = optimise(tree, goals, Household(**{**hh.__dict__, "emergency_reserve": 300_000.0}), NO_TIEBREAK)
    assert free.x[0, :, 1].sum() == pytest.approx(0.0, abs=1.0)
    assert held.x[0, :, 1].sum() >= 300_000 - 1.0
    assert held.emergency_short.max() == pytest.approx(0.0, abs=1.0)
    assert held.x[0, :, 0].sum() < free.x[0, :, 0].sum()                 # less equity
    check_invariants(held)
    # a reserve larger than everything the household has cannot be met: shortfall is reported, nothing crashes
    huge = optimise(tree, goals, Household(**{**hh.__dict__, "emergency_reserve": 50_000_000.0}), NO_TIEBREAK)
    assert huge.emergency_short[0] > 0


def test_cashflow_plan_is_scale_invariant():
    tree = toy_tree(2, [(0.10, 0.04, 0.02), (-0.05, 0.03, 0.01)], infl=0.04)
    def goals_for(k):
        return [Goal("g", 1_000_000 * k, GoalType.FIXED, year=2, high_priority=True)]

    def hh(k):
        return Household(surplus=300_000 * k, step_up=0.05, initial_wealth=(100_000.0 * k, 0.0, 0.0),
                         loans=(Loan("l", 40_000 * k, 2),), accounts=(FixedAccount("P", 30_000 * k, 0.07, 2),),
                         emergency_reserve=100_000 * k, income_changes=(IncomeChange(1, 0.8),))
    a, b = optimise(tree, goals_for(1), hh(1), NO_TIEBREAK), optimise(tree, goals_for(10), hh(10), NO_TIEBREAK)
    assert np.allclose(a.f, b.f, atol=1e-5)
    assert np.allclose(a.x * 10, b.x, rtol=1e-4, atol=1.0)


# ---------------------------------------------------------------------------------------------- re-timed households
def _rich_household():
    from src.model.goals import FixedAccount, IncomeChange, Loan
    return Household(
        surplus=900_000, step_up=0.06, age=40,
        income_changes=(IncomeChange(2, 0.5, 4), IncomeChange(6, 1.2), IncomeChange(1, 0.9, 3)),
        loans=(Loan("car", 120_000, 5), Loan("home", 200_000, 9)),
        accounts=(FixedAccount("PPF", 100_000, 0.071, 8, 1.0, True, 0.05), FixedAccount("EPF", 80_000, 0.082, 6, 1.0, False, 0.04),
                  FixedAccount("NPS", 50_000, 0.09, 10, 0.6, True, 0.0, opening_balance=300_000)))


def test_shifted_household_reproduces_the_original_cash_flows():
    h = _rich_household()
    for k in range(0, 12):
        hk = h.shifted(k)
        for t in range(0, 12):
            assert hk.surplus_at(t) == pytest.approx(h.surplus_at(k + t), rel=1e-9, abs=1e-6), (k, t)


def test_shifted_account_carries_the_balance_and_pays_out_once():
    from src.model.goals import FixedAccount
    a = FixedAccount("PPF", 100_000, 0.07, 5, 1.0, True, 0.03)
    for k in range(0, 5):
        assert a.shifted(k).payout() == pytest.approx(a.payout(), rel=1e-12)       # same money arrives, just sooner
    assert a.shifted(5).years == 0 and a.shifted(5).payout() == pytest.approx(a.payout())
    assert a.shifted(6) is None


def test_scaled_household_keeps_opening_balance_in_step():
    h = _rich_household().scaled(1e5)
    assert h.surplus_at(3) == pytest.approx(_rich_household().surplus_at(3) / 1e5)


# ------------------------------------------------------------------------------------------------ goals first, then growth
def _expected_leaf_wealth(sol):
    leaves = sol.dt.leaves
    return float((sol.dt.prob[leaves] * sol.x[leaves].sum((1, 2))).sum())


def test_growth_stage_puts_money_the_goals_do_not_need_into_the_best_asset():
    """The goal is covered in every future, so the first solve is indifferent to the mix; the growth stage is not."""
    tree = toy_tree(2, [(0.30, 0.05, 0.02), (0.05, 0.05, 0.02)])
    goals = [Goal("g", 100_000, GoalType.FIXED, year=2)]
    hh = Household(surplus=0.0, step_up=0.0, initial_wealth=(0.0, 1_000_000, 0.0))
    base = optimise(tree, goals, hh, replace(NO_TIEBREAK))
    grown = optimise(tree, goals, hh, replace(NO_TIEBREAK, growth_stage=True))
    assert not base.growth_stage_used and grown.growth_stage_used
    assert grown.x[0].sum(0)[0] / grown.x[0].sum() > 0.99                       # all in equity, the highest expected return
    assert _expected_leaf_wealth(grown) >= _expected_leaf_wealth(base) - 1e-6
    assert grown.loss().max() == pytest.approx(0.0, abs=1e-6)                   # and the goal is still met in every future
    check_invariants(grown)


def test_growth_stage_does_not_buy_wealth_with_goal_risk():
    """A goal that needs nearly everything: equity would add wealth in good futures but shortfall in bad ones."""
    tree = toy_tree(1, [(0.40, 0.05, 0.0), (-0.40, 0.05, 0.0)])
    goals = [Goal("g", 1_000_000, GoalType.FIXED, year=1, priority=2.0)]
    hh = Household(surplus=0.0, step_up=0.0, initial_wealth=(0.0, 1_000_000, 0.0))
    base = optimise(tree, goals, hh, replace(NO_TIEBREAK))
    grown = optimise(tree, goals, hh, replace(NO_TIEBREAK, growth_stage=True, growth_tol=5e-4))
    assert grown.growth_stage_used
    assert grown.loss().mean() <= base.loss().mean() + 1e-3                     # expected shortfall is not made worse
    assert grown.x[0].sum(0)[0] / grown.x[0].sum() <= base.x[0].sum(0)[0] / base.x[0].sum() + 0.05


def test_growth_stage_is_off_by_default_and_skipped_when_the_first_stage_is_fixed():
    assert ModelParams().growth_stage is False
    tree = toy_tree(1, [(0.30, 0.05, 0.02), (0.05, 0.05, 0.02)])
    goals = [Goal("g", 100_000, GoalType.FIXED, year=1)]
    hh = Household(surplus=0.0, step_up=0.0, initial_wealth=(0.0, 1_000_000, 0.0))
    p = replace(NO_TIEBREAK, growth_stage=True)
    first = optimise(tree, goals, hh, p)
    again = optimise(tree, goals, hh, p, fixed_first_stage={"x0": first.x[0], "c0": first.c[0]})
    assert first.growth_stage_used and not again.growth_stage_used

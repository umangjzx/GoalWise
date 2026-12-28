import numpy as np
import pandas as pd
import pytest

from src.backtest.engine import Decision, Holdings, draw_event_years, run_path
from src.backtest.policies import FixedMix, GlidePath, POOL, SIPPlan
from src.model.goals import Goal, GoalType, Household, TaxRates

TAU = np.array([0.125, 0.30, 0.125])


def realised(T=12, eq=0.10, debt=0.06, gold=0.05, infl=0.05):
    idx = pd.Index(range(2000, 2000 + T), name="fy_start")
    df = pd.DataFrame({"equity": eq, "debt": debt, "gold": gold, "general": infl, "education": infl,
                       "health": infl, "housing": infl}, index=idx)
    return df


# ---------------------------------------------------------------------------------------------- holdings
def test_sell_realises_tax_on_gains_with_average_cost():
    h = Holdings(np.array([200.0, 0, 0]), np.array([100.0, 0, 0]))          # 50% of the value is gain
    net, tax = h.sell(np.array([100.0, 0, 0]), TAU)
    assert tax == pytest.approx(0.125 * 0.5 * 100) and net == pytest.approx(100 - tax)
    assert h.value[0] == pytest.approx(100) and h.basis[0] == pytest.approx(50)     # basis falls pro rata


def test_liquidate_for_raises_the_requested_net_amount():
    h = Holdings(np.array([100.0, 100.0, 0]), np.array([50.0, 50.0, 0]))
    net, tax, gross = h.liquidate_for(60.0, TAU)
    assert net == pytest.approx(60.0) and gross > 60.0 and tax == pytest.approx(gross - 60.0)
    net2, _, _ = h.liquidate_for(1e9, TAU)                                    # more than available: sells everything
    assert h.total == pytest.approx(0.0, abs=1e-9) and net2 > 0


def test_rebalance_hits_weights_after_tax():
    h = Holdings(np.array([100.0, 0.0, 0.0]), np.array([50.0, 0.0, 0.0]))
    gross, tax = h.rebalance(np.array([0.5, 0.5, 0.0]), TAU)
    assert tax > 0 and gross > 0
    assert h.value[0] / h.total == pytest.approx(0.5, abs=1e-6)
    assert h.total == pytest.approx(100 - tax, abs=1e-6)


def test_rebalance_invests_new_cash_without_selling():
    h = Holdings(np.array([60.0, 40.0, 0.0]), np.array([60.0, 40.0, 0.0]))
    gross, tax = h.rebalance(np.array([0.6, 0.4, 0.0]), TAU, new_cash=100.0)
    assert gross == pytest.approx(0.0) and tax == pytest.approx(0.0)
    assert h.value.tolist() == pytest.approx([120.0, 80.0, 0.0])


# ---------------------------------------------------------------------------------------------- engine
def test_events_are_drawn_once_and_reproducibly():
    g = [Goal("m", 1.0, GoalType.RANDOM, annual_prob=0.2)]
    a = [draw_event_years(g, 10, np.random.default_rng(s))["m"] for s in range(200)]
    b = [draw_event_years(g, 10, np.random.default_rng(s))["m"] for s in range(200)]
    assert a == b
    hit = np.mean([x is not None for x in a])
    assert abs(hit - (1 - 0.8**10)) < 0.08


def test_fixed_mix_run_funds_a_goal_and_conserves_money():
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0.0, 0.0, 0.0), age=40)
    goals = [Goal("g", 300.0, GoalType.FIXED, year=3, priority=1.0)]
    res = run_path(realised(), 2000, 4, hh, goals, FixedMix(0.0, 1.0), {}, TaxRates(0, 0, 0))
    # contributions of 100 at t=0..3, debt returns 6%; due 300 * 1.05^3 = 347.29 at t=3
    have = sum(100 * 1.06 ** (3 - j) for j in range(4))
    assert have > 347.29
    assert res.goals.loc["g", "funded"] == pytest.approx(1.0)
    assert res.goals.loc["g", "paid_year"] == 3
    assert res.wealth[3] == pytest.approx(have - 300 * 1.05**3, rel=1e-9)
    assert res.contributed == pytest.approx(500.0)       # surplus at t = 0..4


def test_unaffordable_goal_is_partially_paid_and_shortfall_recorded():
    hh = Household(surplus=50.0, step_up=0.0, initial_wealth=(0, 0, 0), age=40)
    goals = [Goal("g", 1000.0, GoalType.FIXED, year=2)]
    res = run_path(realised(infl=0.0), 2000, 3, hh, goals, FixedMix(0.0, 1.0), {}, TaxRates(0, 0, 0))
    f = res.goals.loc["g", "funded"]
    assert 0 < f < 0.2 and res.goals.loc["g", "shortfall_rupees"] == pytest.approx((1 - f) * 1000.0)


def test_flexible_goal_is_postponed_by_the_default_rule_until_affordable():
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0, 0, 0), age=40)
    goals = [Goal("home", 250.0, GoalType.FLEXIBLE, year=1, max_postpone=2, priority=1.0)]
    res = run_path(realised(infl=0.0, debt=0.0), 2000, 4, hh, goals, FixedMix(0.0, 1.0), {}, TaxRates(0, 0, 0))
    # money: t=1: 200, t=2: 300 (>=250) -> paid at year 2
    assert res.goals.loc["home", "paid_year"] == 2 and res.goals.loc["home", "funded"] == pytest.approx(1.0)


def test_random_goal_is_only_due_in_its_event_year_and_unneeded_otherwise():
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0, 0, 0), age=40)
    goals = [Goal("med", 150.0, GoalType.RANDOM, annual_prob=0.1)]
    never = run_path(realised(infl=0.0), 2000, 3, hh, goals, FixedMix(0.0, 1.0), {"med": None}, TaxRates(0, 0, 0))
    assert not never.goals.loc["med", "needed"] and never.goals.loc["med", "funded"] == 1.0
    hit = run_path(realised(infl=0.0, debt=0.0), 2000, 3, hh, goals, FixedMix(0.0, 1.0), {"med": 2}, TaxRates(0, 0, 0))
    assert hit.goals.loc["med", "needed"] and hit.goals.loc["med", "paid_year"] == 2 and hit.goals.loc["med", "funded"] == 1.0


def test_retirement_corpus_is_checked_not_consumed():
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0, 0, 0), age=40)
    goals = [Goal("ret", 10.0, GoalType.RETIREMENT, year=3, retirement_factor=20.0)]       # corpus 200 (infl 0)
    res = run_path(realised(infl=0.0, debt=0.0), 2000, 3, hh, goals, FixedMix(0.0, 1.0), {}, TaxRates(0, 0, 0))
    assert res.goals.loc["ret", "funded"] == pytest.approx(1.0) and res.wealth[3] == pytest.approx(400.0)


def test_goals_after_the_window_are_not_evaluated():
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0, 0, 0), age=40)
    goals = [Goal("far", 10.0, GoalType.FIXED, year=9), Goal("near", 10.0, GoalType.FIXED, year=1)]
    res = run_path(realised(), 2000, 3, hh, goals, FixedMix(), {}, TaxRates(0, 0, 0))
    assert list(res.goals.index) == ["near"]


def test_glide_path_lowers_equity_with_age_and_sip_plan_runs():
    hh = Household(surplus=500.0, step_up=0.05, initial_wealth=(100.0, 100.0, 0.0), age=50)
    goals = [Goal("edu", 400.0, GoalType.FIXED, year=3, priority=2.0), Goal("home", 600.0, GoalType.FLEXIBLE, year=5, max_postpone=1)]
    res = run_path(realised(), 2000, 6, hh, goals, GlidePath(), {}, TaxRates())
    assert res.weights[0, 0] > res.weights[5, 0]
    sip = run_path(realised(), 2000, 6, hh, goals, SIPPlan(), {}, TaxRates())
    assert sip.goals["funded"].between(0, 1).all()
    assert sip.terminal_wealth >= 0


def test_sip_replan_redirects_freed_savings():
    from src.backtest.policies import SIPReplan
    hh = Household(surplus=300.0, step_up=0.0, initial_wealth=(0.0, 0.0, 0.0), age=40)
    goals = [Goal("early", 300.0, GoalType.FIXED, year=1, priority=1.0), Goal("late", 3000.0, GoalType.FIXED, year=8, priority=1.0)]
    one_shot = run_path(realised(), 2000, 9, hh, goals, SIPPlan(), {}, TaxRates(0, 0, 0))
    replan = run_path(realised(), 2000, 9, hh, goals, SIPReplan(), {}, TaxRates(0, 0, 0))
    assert replan.goals["funded"].between(0, 1).all()
    # after 'early' is paid, the re-plan sends the whole surplus to 'late'; the one-shot plan keeps its old split
    assert replan.contributed > one_shot.contributed
    assert replan.goals.loc["late", "funded"] >= one_shot.goals.loc["late", "funded"] - 1e-9


def test_metrics_cvar_and_tables():
    from src.backtest.metrics import cvar, goal_table, paired_vs, path_scores
    assert cvar(np.array([0.0, 0.0, 0.0, 1.0]), 0.75) == pytest.approx(1.0)
    assert cvar(np.array([0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 0.0, 0.0, 0.0, 0.0]), 0.8) == pytest.approx(0.9)
    rows = []
    for strat, f in (("A", 1.0), ("B", 0.5)):
        for d in range(3):
            for goal, pr, hp in (("g1", 2.0, True), ("g2", 1.0, False)):
                rows.append(dict(strategy=strat, start=2010, draw=d, goal=goal, type="FIXED", priority=pr, needed=True,
                                 funded=f, shortfall_frac=1 - f, amount_due=100.0, shortfall_rupees=(1 - f) * 100,
                                 paid_year=1, high_priority=hp))
    gl = pd.DataFrame(rows)
    gt = goal_table(gl).set_index(["strategy", "goal"])
    assert gt.loc[("A", "g1"), "success_rate"] == 1.0 and gt.loc[("B", "g1"), "success_rate"] == 0.0
    sc = path_scores(gl).set_index("strategy")
    assert sc.loc["A", "score"].iloc[0] == pytest.approx(1.0) and sc.loc["B", "score"].iloc[0] == pytest.approx(0.5)
    pv = paired_vs(gl, "A", ["B"]).iloc[0]
    assert pv["mean_diff"] == pytest.approx(0.5) and pv["win_rate"] == 1.0


def test_truncate_dataset_removes_the_future():
    from src.backtest.data import truncate_dataset
    from src.data.pipeline import Dataset
    idx = pd.date_range("2000-01-31", periods=48, freq="ME")
    rets = pd.DataFrame(0.01, index=idx, columns=["equity", "debt", "gold"])
    cpi = pd.DataFrame({"general": np.arange(48.0)}, index=idx)
    src = pd.DataFrame("fund", index=idx, columns=["equity", "debt", "gold"])
    ds = Dataset(rets, src, pd.DataFrame(), pd.DataFrame(), cpi, pd.DataFrame(), pd.DataFrame())
    t = truncate_dataset(ds, "2001-06-15")
    assert t.monthly_returns.index.max() == pd.Timestamp("2001-06-30") and t.cpi_monthly.index.max() == pd.Timestamp("2001-06-30")


# ---------------------------------------------------------------------------------------------- household set
def _household_files():
    from pathlib import Path
    return sorted((Path(__file__).resolve().parents[1] / "data" / "inputs" / "households").glob("*.yaml"))


def test_backtest_households_load_and_fit_the_backtest():
    from src.data.config import load_config, resolve
    from src.data.lifetable import read_life_table
    from src.model.io import load_case
    cfg = load_config()
    life = read_life_table(resolve(cfg, cfg["lifetable"]["csv"]), "total", cfg["lifetable"]["max_age"])
    files = _household_files()
    assert len(files) >= 5
    for f in files:
        hh, goals, _ = load_case(f, life)
        assert not hh.has_cashflows, f.stem                       # the rolling backtest policy rejects cash flows
        assert all((g.year or 0) <= cfg["backtest"]["years"] for g in goals if g.type != GoalType.RANDOM), f.stem
        assert any(g.high_priority for g in goals), f.stem


def test_backtest_case_can_be_overridden_by_environment(monkeypatch):
    from src.backtest import run as bt
    f = _household_files()[0]
    monkeypatch.setenv("GOALWISE_BACKTEST_CASE", str(f))
    monkeypatch.setattr(bt, "build_dataset", lambda cfg, allow_download=False: None)
    monkeypatch.setattr(bt, "realised_paths", lambda ds: None)
    bt._init()
    try:
        from src.model.io import load_case
        from src.data.config import load_config, resolve
        from src.data.lifetable import read_life_table
        cfg = load_config()
        life = read_life_table(resolve(cfg, cfg["lifetable"]["csv"]), "total", cfg["lifetable"]["max_age"])
        hh, goals, _ = load_case(f, life)
        assert bt._G["hh"].age == hh.age and [g.name for g in bt._G["goals"]] == [g.name for g in goals]
    finally:
        bt._G.clear()


# ---------------------------------------------------------------------------------------------- cash flows in the backtest
def test_backtest_contributions_follow_loans_and_account_payouts():
    from src.model.goals import FixedAccount, Loan
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0.0, 0.0, 0.0), age=40,
                   loans=(Loan("car", 30.0, 2),), accounts=(FixedAccount("PPF", 10.0, 0.0, 2, 1.0, True, 0.0),))
    goals = [Goal("g", 1.0, GoalType.FIXED, year=4, priority=1.0)]
    res = run_path(realised(infl=0.0), 2000, 4, hh, goals, FixedMix(0.0, 1.0), {}, TaxRates(0, 0, 0))
    # year 0,1: 100 - 30 loan - 10 contribution = 60; year 2: 100 + 20 payout; year 3, 4: 100
    assert res.contributed == pytest.approx(60 + 60 + 120 + 100 + 100)


def test_strategy_cannot_spend_more_than_the_money_available():
    from src.backtest.engine import Context
    from src.model.goals import Loan

    class Greedy(FixedMix):
        def decide(self, ctx: Context):
            d = super().decide(ctx)
            return Decision({a: 10 * v for a, v in d.contrib.items()}, d.weights)
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0, 0, 0), age=40, loans=(Loan("car", 40.0, 3),))
    goals = [Goal("g", 1.0, GoalType.FIXED, year=3, priority=1.0)]
    res = run_path(realised(infl=0.0), 2000, 3, hh, goals, Greedy(0.0, 1.0), {}, TaxRates(0, 0, 0))
    assert res.contributed == pytest.approx(sum(hh.surplus_at(t) for t in range(4)))


def test_backtest_rejects_a_household_whose_loans_exceed_its_money():
    from src.model.goals import Loan
    hh = Household(surplus=100.0, step_up=0.0, initial_wealth=(0, 0, 0), age=40, loans=(Loan("big", 150.0, 3),))
    goals = [Goal("g", 1.0, GoalType.FIXED, year=3, priority=1.0)]
    with pytest.raises(ValueError, match="exceed the money available"):
        run_path(realised(), 2000, 3, hh, goals, FixedMix(0.0, 1.0), {}, TaxRates(0, 0, 0))


def test_cashflow_households_load_and_can_be_backtested():
    from pathlib import Path
    from src.data.config import load_config, resolve
    from src.data.lifetable import read_life_table
    from src.model.io import load_case
    cfg = load_config()
    life = read_life_table(resolve(cfg, cfg["lifetable"]["csv"]), "total", cfg["lifetable"]["max_age"])
    files = sorted((Path(__file__).resolve().parents[1] / "data" / "inputs" / "households_cashflow").glob("*.yaml"))
    assert len(files) >= 2
    for f in files:
        hh, goals, _ = load_case(f, life)
        assert hh.has_cashflows and hh.emergency_reserve == 0, f.stem      # the backtest supports everything but the reserve
        assert hh.first_negative_year(cfg["backtest"]["years"]) is None, f.stem
        assert all((g.year or 0) <= cfg["backtest"]["years"] for g in goals if g.type != GoalType.RANDOM), f.stem


# ---------------------------------------------------------------------------------------------- engine test (docs/engine-test-plan.md)
def _monthly(seed=0, n=240):
    rng = np.random.default_rng(seed)
    X = rng.normal([0.013, 0.006, 0.012], [0.06, 0.006, 0.045], size=(n, 3))
    return pd.DataFrame(X, columns=["equity", "debt", "gold"])


def test_bayes_stein_pulls_means_together_and_the_shift_hits_them_without_changing_risk():
    from src.scenarios.bootstrap import _annual_windows, bayes_stein_means, shift_to_arithmetic_means
    df = _monthly()
    cols = list(df.columns)
    raw = _annual_windows(df).mean(0)
    est, w = bayes_stein_means(df, cols)
    post = np.array([est[c] for c in cols])
    assert 0.0 < w < 1.0
    assert np.ptp(post) == pytest.approx((1 - w) * np.ptp(raw))               # the spread shrinks by exactly 1 - w
    out = shift_to_arithmetic_means(df, est)
    assert _annual_windows(out).mean(0) == pytest.approx(post, abs=1e-8)
    assert out.std().to_numpy() == pytest.approx(df.std().to_numpy())         # volatility and correlation are untouched
    assert out.corr().to_numpy() == pytest.approx(df.corr().to_numpy())


def test_bayes_stein_trusts_a_longer_history_more():
    from src.scenarios.bootstrap import bayes_stein_means
    df = _monthly()
    w1 = bayes_stein_means(df, list(df.columns))[1]
    w4 = bayes_stein_means(pd.concat([df] * 4, ignore_index=True), list(df.columns))[1]
    assert w4 < w1


def _ctx(goals, k, event=None):
    from src.backtest.engine import Context, GoalState
    states = [GoalState(g, event_year=event if g.type == GoalType.RANDOM else None) for g in goals]
    return Context(k=k, start=2010, K=10, accounts={}, states=states, surplus=0.0,
                   cum_infl={s: 1.0 for s in ("general", "education", "health", "housing")}, household=Household(1e5), tau=TAU,
                   realised=realised(), account_of={})


def test_due_now_strict_only_changes_high_priority_bills_in_hand():
    from src.backtest.policies import RollingSP
    goals = [Goal("Medical", 5e5, GoalType.RANDOM, annual_prob=0.05, high_priority=True),
             Goal("School", 1e6, GoalType.FIXED, year=3, high_priority=True, cvar_limit=0.4),
             Goal("Trip", 1e5, GoalType.FIXED, year=5)]
    lim = lambda strict, k, ev=None: {g.name: g.cvar_limit for g in RollingSP(None, {}, due_now_strict=strict)._plan_goals(_ctx(goals, k, ev))}
    assert lim(True, 1, ev=1) == {"Medical": 0.0, "School": 0.4, "Trip": None}   # the bill is in hand; the rest keep their limits
    assert lim(True, 1, ev=5)["Medical"] is None                                 # not happened yet
    assert lim(True, 3)["School"] == 0.0                                         # due this year
    assert lim(False, 1, ev=1)["Medical"] is None                                # off by default


# ---------------------------------------------------------------------------------------------- 60/40, important goals first
def _reserved_case(wealth, surplus, goals, k=0, event=None):
    from src.backtest.engine import GoalState
    from src.backtest.policies import ReservedMix
    ctx = _ctx(goals, k)
    ctx.states = [GoalState(g, event_year=event if g.type == GoalType.RANDOM else None) for g in goals]
    ctx.household, ctx.surplus = Household(surplus, step_up=0.0), surplus
    ctx.accounts = {POOL: Holdings(np.array([0.0, wealth, 0.0]), np.array([0.0, wealth, 0.0]))}
    return ReservedMix(), ctx


def test_reserved_mix_holds_back_the_hand_worked_amount():
    home = Goal("Home", 500_000, GoalType.FIXED, year=0, priority=1.0)
    school = Goal("School", 1_000_000, GoalType.FIXED, year=2, priority=3.0, high_priority=True)
    pol, ctx = _reserved_case(900_000, 100_000, [home, school])
    # school: 10 lakh x (1.06 / 1.08)^2 = 963,306; savings to come: 100,000 / 1.08 + 100,000 / 1.08^2 = 178,326; hold back 784,979
    held = pol.hold_back(ctx, ctx.states[0])
    assert held == pytest.approx(963_305.9 - 178_326.5, abs=1.0)
    assert pol.decide(ctx).pay["Home"] == pytest.approx((1_000_000 - held) / 500_000)      # 43% of the home


def test_reserved_mix_ignores_less_important_goals_and_keeps_one_medical_bill():
    home = Goal("Home", 500_000, GoalType.FLEXIBLE, year=0, max_postpone=1, priority=2.0)
    trip = Goal("Trip", 900_000, GoalType.FIXED, year=1, priority=1.0)
    med = Goal("Medical", 300_000, GoalType.RANDOM, annual_prob=0.05, priority=1.5, high_priority=True)
    pol, ctx = _reserved_case(700_000, 0.0, [home, trip, med], event=7)
    assert pol.hold_back(ctx, ctx.states[0]) == pytest.approx(300_000)       # the trip matters less; a future event is not peeked at
    assert pol.decide(ctx).postpone == {"Home"}                              # 4 lakh free for a 5 lakh home: wait
    ctx.states[2].settled = True
    assert pol.decide(ctx).pay == {"Home": 1.0}                              # the bill has been and gone


def test_reserved_mix_needs_are_checked_at_every_due_date():
    home = Goal("Home", 100_000, GoalType.FIXED, year=0, priority=1.0)
    near = Goal("Near", 1_000_000, GoalType.FIXED, year=1, priority=3.0)
    far = Goal("Far", 100_000, GoalType.FIXED, year=9, priority=3.0)
    pol, ctx = _reserved_case(0.0, 200_000, [home, near, far])
    assert pol.hold_back(ctx, ctx.states[0]) == pytest.approx(1_000_000 * 1.06 / 1.08 - 200_000 / 1.08)   # later savings cannot pay the near goal


def test_reserved_mix_saves_school_where_plain_60_40_spends_on_the_home():
    from src.backtest.policies import ReservedMix
    goals = [Goal("Home", 1_000_000, GoalType.FLEXIBLE, year=2, max_postpone=1, priority=1.0),
             Goal("School", 1_000_000, GoalType.FIXED, year=4, priority=3.0, high_priority=True)]
    hh = Household(100_000, step_up=0.0, initial_wealth=(0.0, 900_000, 0.0))
    R = realised(eq=0.08, debt=0.08, infl=0.06)
    run = lambda p: run_path(R, 2000, 6, hh, goals, p, {}, TaxRates(0, 0, 0)).goals.funded
    plain, careful = run(FixedMix()), run(ReservedMix())
    assert plain["School"] < 0.6 and careful["School"] > 0.999
    assert careful["Home"] < plain["Home"]

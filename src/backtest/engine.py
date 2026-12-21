"""Simulation engine for the backtest: holdings with average-cost tax, goal settlement, yearly steps.

Every strategy (the rolling stochastic programme and the baselines) is run through the same engine, so they face
identical returns, inflation, random-goal events, tax rules and liquidation mechanics. A strategy is a *policy*
object (see ``policies.py``) that, once per year, receives the state and returns a :class:`Decision`.

Timeline of year ``k`` (``k = 0`` is the plan start): the financial year ``k - 1`` outcomes arrive (``k >= 1``);
the year's surplus is available; goals due now are settled; the portfolio is rebalanced to the policy's target
weights. Selling realises tax on gains with average-cost basis per asset. The engine itself never looks at
future data.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.model.goals import ASSETS, Goal, GoalType, Household, TaxRates

NA = len(ASSETS)


# --------------------------------------------------------------------------------------------- holdings
@dataclass
class Holdings:
    value: np.ndarray = field(default_factory=lambda: np.zeros(NA))
    basis: np.ndarray = field(default_factory=lambda: np.zeros(NA))

    def copy(self) -> "Holdings":
        return Holdings(self.value.copy(), self.basis.copy())

    @property
    def total(self) -> float:
        return float(self.value.sum())

    def grow(self, r: np.ndarray) -> None:
        self.value = self.value * (1.0 + r)

    def gain_share(self) -> np.ndarray:
        return np.where(self.value > 1e-12, np.maximum(0.0, 1.0 - self.basis / np.where(self.value > 1e-12, self.value, 1.0)), 0.0)

    def sell(self, amounts: np.ndarray, tau: np.ndarray) -> tuple[float, float]:
        """Sell ``amounts`` (gross, by asset). Returns ``(net proceeds, tax)``; average-cost basis."""
        amounts = np.minimum(np.maximum(amounts, 0.0), self.value)
        tax = float((tau * self.gain_share() * amounts).sum())
        frac = np.where(self.value > 1e-12, amounts / np.where(self.value > 1e-12, self.value, 1.0), 0.0)
        self.basis = self.basis * (1.0 - frac)
        self.value = self.value - amounts
        return float(amounts.sum()) - tax, tax

    def buy(self, amounts: np.ndarray) -> None:
        self.value = self.value + amounts
        self.basis = self.basis + amounts

    def net_liquid(self, tau: np.ndarray) -> float:
        """Cash obtainable by selling everything, after tax."""
        return float((self.value * (1.0 - tau * self.gain_share())).sum())

    def liquidate_for(self, net_needed: float, tau: np.ndarray) -> tuple[float, float, float]:
        """Sell pro-rata to raise ``net_needed`` after tax. Returns ``(net raised, tax, gross sold)``."""
        if net_needed <= 0 or self.total <= 0:
            return 0.0, 0.0, 0.0
        per_unit = float((self.value * (1.0 - tau * self.gain_share())).sum()) / self.total
        lam = min(1.0, net_needed / (per_unit * self.total)) if per_unit > 0 else 1.0
        gross = lam * self.value
        net, tax = self.sell(gross, tau)
        return net, tax, float(gross.sum())

    def rebalance(self, weights: np.ndarray, tau: np.ndarray, new_cash: float = 0.0, iters: int = 30) -> tuple[float, float]:
        """Trade to ``weights`` (sum <= 1; the rest stays uninvested and is returned as cash by the caller).

        New cash is invested too. Returns ``(gross sold, tax)``. Tax on sales reduces the wealth to be invested,
        so the target is solved by fixed-point iteration.
        """
        w = np.asarray(weights, float)
        total = self.total + new_cash
        if total <= 0:
            return 0.0, 0.0
        gamma = self.gain_share()
        tax_est = 0.0
        for _ in range(iters):
            target = w * (total - tax_est)
            sells = np.maximum(self.value - target, 0.0)
            new_tax = float((tau * gamma * sells).sum())
            if abs(new_tax - tax_est) < 1e-9 * max(total, 1.0):
                tax_est = new_tax
                break
            tax_est = new_tax
        target = w * (total - tax_est)
        sells = np.maximum(self.value - target, 0.0)
        _, tax = self.sell(sells, tau)
        invested_after = self.value.copy()
        buys = np.maximum(target - invested_after, 0.0)
        self.buy(buys)
        return float(sells.sum()), tax


# --------------------------------------------------------------------------------------------- goal state
@dataclass
class GoalState:
    goal: Goal
    funded: float = 0.0              # fraction of the amount paid (final value once settled)
    settled: bool = False
    paid_year: int | None = None
    occurred: int | None = None      # RANDOM: year the event happened (None = not yet / never)
    event_year: int | None = None    # RANDOM: pre-drawn realised year (None = never in the window)
    amount_due: float = 0.0          # rupees due when settled (for shortfall in rupees)
    corpus_check: float | None = None

    @property
    def g(self) -> Goal:
        return self.goal

    def window_end(self) -> int:
        g = self.goal
        return g.year + (g.max_postpone if g.type == GoalType.FLEXIBLE else 0)

    def due_now(self, k: int) -> bool:
        """Is a payment decision required at time ``k``?"""
        g = self.goal
        if self.settled:
            return False
        if g.type == GoalType.FIXED:
            return k == g.year
        if g.type == GoalType.FLEXIBLE:
            return g.year <= k <= self.window_end()
        if g.type == GoalType.RANDOM:
            return self.event_year == k
        return False                                    # RETIREMENT is a corpus check, handled separately

    def last_chance(self, k: int) -> bool:
        return self.goal.type != GoalType.FLEXIBLE or k >= self.window_end()


def draw_event_years(goals: list[Goal], K: int, rng: np.random.Generator) -> dict[str, int | None]:
    """Realised year of each RANDOM goal (at most once, years 1..K), drawn from its yearly probability."""
    out: dict[str, int | None] = {}
    for g in goals:
        if g.type != GoalType.RANDOM:
            continue
        year = None
        for t in range(1, K + 1):
            if rng.random() < g.hazard(t):
                year = t
                break
        out[g.name] = year
    return out


# --------------------------------------------------------------------------------------------- decision
@dataclass
class Decision:
    """Output of a policy for the current year.

    ``contrib``: new money per account (rupees). ``weights``: target asset weights per account.
    ``pay``: for goals due now, the fraction of the amount to pay now (missing key = use the default rule).
    ``postpone``: flexible goals the policy chooses to postpone (only honoured while the window allows).
    """

    contrib: dict[str, float]
    weights: dict[str, np.ndarray]
    pay: dict[str, float] = field(default_factory=dict)
    postpone: set[str] = field(default_factory=set)


@dataclass
class Context:
    k: int
    start: int
    K: int
    accounts: dict[str, Holdings]
    states: list[GoalState]
    surplus: float
    cum_infl: dict[str, float]          # realised cumulative inflation since the start, by series
    household: Household
    tau: np.ndarray
    realised: pd.DataFrame
    account_of: dict[str, str]

    def amount_due(self, st: GoalState) -> float:
        g = st.goal
        scale = 1.0
        return g.target * self.cum_infl[g.inflation] * scale

    def corpus(self, st: GoalState) -> float:
        g = st.goal
        return g.target * self.cum_infl[g.inflation] * g.retirement_factor


@dataclass
class PathResult:
    start: int
    K: int
    strategy: str
    goals: pd.DataFrame                 # per goal: type, priority, funded, due, shortfall_frac, shortfall_rupees, paid_year
    wealth: np.ndarray                  # total wealth at the end of each year 0..K (after trades)
    weights: np.ndarray                 # (K+1, 3) asset weights after trading
    turnover: float                     # mean annual rebalancing sales / wealth
    tax_paid: float
    contributed: float
    terminal_wealth: float
    terminal_net: float                 # after tax if everything were sold
    terminal_real: float                # terminal wealth in start-year rupees (general CPI)
    seconds: float = 0.0


def default_pay(ctx: Context, st: GoalState, account: Holdings, k: int, cash: float = 0.0) -> tuple[float, bool]:
    """Default settlement rule: pay what the goal's account (plus this year's new cash) can afford; postpone a
    flexible goal that cannot be paid in full while its window allows. Returns ``(fraction, postponed)``."""
    D = ctx.amount_due(st)
    avail = account.net_liquid(ctx.tau) + cash
    f = 1.0 if D <= 0 else min(1.0, avail / D)
    if st.goal.type == GoalType.FLEXIBLE and not st.last_chance(k) and f < 1.0 - 1e-9:
        return 0.0, True
    return f, False


def run_path(
    realised: pd.DataFrame,
    start: int,
    K: int,
    household: Household,
    goals: list[Goal],
    policy,
    event_years: dict[str, int | None],
    tax: TaxRates | None = None,
) -> PathResult:
    """Run ``policy`` from FY ``start`` for ``K`` years against the realised outcomes in ``realised``."""
    import time

    t0 = time.time()
    tau = (tax or TaxRates()).vector()
    bad = household.first_negative_year(K)
    if bad is not None:
        raise ValueError(f"loans and contributions exceed the money available in year {bad}: the household cannot be backtested")
    states = [GoalState(g, event_year=event_years.get(g.name)) for g in goals]
    accounts, account_of = policy.init_accounts(household, goals)
    cum = {s: 1.0 for s in ("general", "education", "health", "housing")}
    wealth = np.zeros(K + 1)
    wts = np.zeros((K + 1, NA))
    sold_total, tax_paid, contributed = 0.0, 0.0, 0.0
    policy.reset()
    for k in range(K + 1):
        if k >= 1:
            row = realised.loc[start + k - 1]
            r = row[list(ASSETS)].to_numpy(float)
            for h in accounts.values():
                h.grow(r)
            for s in cum:
                cum[s] *= 1.0 + float(row[s])
        ctx = Context(k=k, start=start, K=K, accounts=accounts, states=states, surplus=household.surplus_at(k),
                      cum_infl=dict(cum), household=household, tau=tau, realised=realised, account_of=account_of)
        dec = policy.decide(ctx)
        # ---- contributions (new money) enter each account as cash; payments use cash first, then sales.
        # A strategy cannot spend more than the money available this year (loans, EPF/PPF/NPS flows and pay changes
        # make that differ from a simple step-up path), so over-asking is scaled back pro rata.
        cash = {a: float(dec.contrib.get(a, 0.0)) for a in accounts}
        asked = sum(cash.values())
        if asked > max(ctx.surplus, 0.0) + 1e-6:
            cash = {a: v * max(ctx.surplus, 0.0) / asked for a, v in cash.items()}
        contributed += sum(cash.values())
        due = [st for st in states if st.due_now(k)]
        due.sort(key=lambda st: -st.goal.priority)
        for st in due:
            acct = account_of[st.goal.name]
            h = accounts[acct]
            D = ctx.amount_due(st)
            if st.goal.name in dec.postpone and not st.last_chance(k):
                continue
            if st.goal.name in dec.pay:
                f = float(np.clip(dec.pay[st.goal.name], 0.0, 1.0))
                postponed = False
                if st.goal.type == GoalType.FLEXIBLE and not st.last_chance(k) and f <= 1e-12:
                    postponed = True
            else:
                f, postponed = default_pay(ctx, st, h, k, cash[acct])
            if postponed:
                continue
            need = f * D
            from_cash = min(cash[acct], need)
            cash[acct] -= from_cash
            net, tx, gross = h.liquidate_for(need - from_cash, tau)
            tax_paid += tx
            realised_pay = from_cash + net
            st.funded = realised_pay / D if D > 0 else 1.0
            st.settled, st.paid_year, st.amount_due = True, k, D
            if st.goal.type == GoalType.RANDOM:
                st.occurred = k
        # ---- retirement corpus checks (not consumed)
        for st in states:
            g = st.goal
            if g.type == GoalType.RETIREMENT and not st.settled and k == g.year:
                C = ctx.corpus(st)
                h = accounts[account_of[g.name]]
                wealth_g = h.net_liquid(tau) + cash[account_of[g.name]]
                st.funded = min(1.0, wealth_g / C) if C > 0 else 1.0
                st.settled, st.paid_year, st.amount_due = True, k, C
        # ---- rebalance each account to its target weights, investing leftover cash
        for a, h in accounts.items():
            w = np.asarray(dec.weights.get(a, np.zeros(NA)), float)
            if k < K:
                gross, tx = h.rebalance(w, tau, new_cash=cash[a])
                sold_total += gross
                tax_paid += tx
            else:
                h.buy(np.array([0.0, cash[a], 0.0]))             # final year: park leftover cash in debt
        total = sum(h.total for h in accounts.values())
        wealth[k] = total
        tot = np.sum([h.value for h in accounts.values()], axis=0)
        wts[k] = tot / total if total > 0 else 0.0
    # annual turnover = rebalancing sales / average wealth / years
    avg_w = float(np.mean(wealth[:K])) if K > 0 else 0.0
    turnover = sold_total / (K * avg_w) if K > 0 and avg_w > 0 else 0.0
    # unsettled goals (never occurred RANDOM goals) count as funded
    rows = []
    for st in states:
        g = st.goal
        if g.type != GoalType.RANDOM and g.year > K:
            continue                                         # goal falls after the evaluated window
        needed = not (g.type == GoalType.RANDOM and st.occurred is None)
        funded = st.funded if st.settled else (1.0 if not needed else 0.0)
        rows.append(dict(goal=g.name, type=g.type.value, priority=g.priority, needed=needed, funded=funded,
                         shortfall_frac=1.0 - funded, amount_due=st.amount_due,
                         shortfall_rupees=(1.0 - funded) * st.amount_due, paid_year=st.paid_year,
                         high_priority=g.high_priority))
    term = float(sum(h.total for h in accounts.values()))
    net = float(sum(h.net_liquid(tau) for h in accounts.values()))
    return PathResult(
        start=start, K=K, strategy=getattr(policy, "name", "policy"), goals=pd.DataFrame(rows).set_index("goal"),
        wealth=wealth, weights=wts, turnover=turnover, tax_paid=tax_paid, contributed=contributed,
        terminal_wealth=term, terminal_net=net, terminal_real=term / cum["general"], seconds=time.time() - t0,
    )

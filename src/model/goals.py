"""Inputs of the optimisation model: goals, household, tax rates and model parameters.

Time convention: decisions are taken at times ``t = 0, 1, ..., T`` (``t = 0`` is today). A goal due in
"year k" is paid at time ``k`` (end of year ``k``, after that year's returns). Money amounts are in rupees;
``target`` is in today's rupees and is inflated with the goal's own CPI series along each scenario path.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Sequence

import numpy as np

from src.data.lifetable import LifeTable

INFLATION_SERIES = ("general", "education", "health", "housing")
ASSETS = ("equity", "debt", "gold")


class GoalType(str, Enum):
    FIXED = "FIXED"            # lump sum due in a given year
    FLEXIBLE = "FLEXIBLE"      # preferred year, may be postponed up to ``max_postpone`` years (penalty)
    RANDOM = "RANDOM"          # lump sum that may occur once, in any year, with a (yearly) probability
    RETIREMENT = "RETIREMENT"  # corpus needed at ``year`` to fund inflation-linked withdrawals until death


@dataclass(frozen=True)
class Goal:
    """One life goal.

    ``target``: lump sum in today's rupees (RETIREMENT: the yearly withdrawal in today's rupees).
    ``year``: years from now when due (FIXED), preferred year (FLEXIBLE) or first withdrawal year (RETIREMENT);
    0 means due now (paid at the root, used when re-optimising a rolling plan).
    ``annual_prob``: RANDOM only; one number (constant yearly probability) or one number per year ``1..T``.
    ``cvar_limit``: for high-priority goals, upper bound on the CVaR of the shortfall *fraction* (0 = never short,
    1 = no limit). ``None`` uses the global default if ``high_priority`` is set, otherwise no constraint.
    """

    name: str
    target: float
    type: GoalType = GoalType.FIXED
    year: int | None = None
    inflation: str = "general"
    priority: float = 1.0
    max_postpone: int = 0
    postpone_penalty: float = 0.10
    annual_prob: float | Sequence[float] | None = None
    high_priority: bool = False
    cvar_limit: float | None = None
    retirement_factor: float | None = None   # RETIREMENT: PV of 1 rupee/yr of withdrawals at the start year

    def __post_init__(self):
        object.__setattr__(self, "type", GoalType(self.type))
        if self.inflation not in INFLATION_SERIES:
            raise ValueError(f"{self.name}: inflation must be one of {INFLATION_SERIES}")
        if self.target < 0 or self.priority < 0:
            raise ValueError(f"{self.name}: target and priority must be non-negative")
        if self.type != GoalType.RANDOM and (self.year is None or self.year < 0):
            raise ValueError(f"{self.name}: {self.type.value} goals need year >= 0 (0 = due now)")
        if self.type == GoalType.RANDOM and self.annual_prob is None:
            raise ValueError(f"{self.name}: RANDOM goals need annual_prob")
        if self.max_postpone and self.type != GoalType.FLEXIBLE:
            raise ValueError(f"{self.name}: only FLEXIBLE goals can be postponed")
        if self.type == GoalType.RETIREMENT and self.retirement_factor is None:
            raise ValueError(f"{self.name}: set retirement_factor (see retirement_factor())")

    def hazard(self, t: int) -> float:
        """Probability a RANDOM goal occurs in year ``t`` (``t >= 1``), if it has not yet."""
        p = self.annual_prob
        if np.isscalar(p):
            return float(p)
        return float(p[t - 1]) if t - 1 < len(p) else 0.0


@dataclass(frozen=True)
class TaxRates:
    """Flat tax on realised gains per asset (configurable). Defaults: equity/gold long-term 12.5%, debt at an
    assumed 30% slab rate. Annual exemptions and loss set-off are ignored."""

    equity: float = 0.125
    debt: float = 0.30
    gold: float = 0.125

    def vector(self) -> np.ndarray:
        return np.array([self.equity, self.debt, self.gold])


@dataclass(frozen=True)
class IncomeChange:
    """The surplus is multiplied by ``factor`` in years ``from_year <= t < to_year`` (``to_year`` None = for good).
    Use it for a career break (factor 0.5 for two years), a pay cut or a promotion (factor 1.3 from year 5 on)."""

    from_year: int
    factor: float
    to_year: int | None = None

    def active(self, t: int) -> bool:
        return t >= self.from_year and (self.to_year is None or t < self.to_year)


@dataclass(frozen=True)
class Loan:
    """A loan paid out of the surplus: ``emi`` rupees a year (EMI x 12) for the next ``years`` years (t = 0 .. years-1)."""

    name: str
    emi: float
    years: int


@dataclass(frozen=True)
class FixedAccount:
    """A contribution-based fixed-rate account (EPF, PPF, NPS ...).

    ``contribution`` rupees go in at the start of each of the next ``years`` years (growing by ``growth`` a year) and
    earn ``rate`` a year. At time ``years`` ``payout_share`` of the balance (1.0 for EPF/PPF; about 0.6 for NPS, whose
    rest must buy an annuity) arrives as cash and joins the surplus of that year. ``from_surplus`` says whether the
    contribution is paid out of the money entered as surplus (voluntary PPF/NPS) or was already deducted before it
    (EPF taken from salary). Payouts are treated as tax-free, as EPF/PPF within limits are; this is an assumption."""

    name: str
    contribution: float
    rate: float
    years: int
    payout_share: float = 1.0
    from_surplus: bool = True
    growth: float = 0.0
    opening_balance: float = 0.0     # already in the account now (used when a plan is re-started part-way through)

    def contribution_at(self, t: int) -> float:
        return float(self.contribution * (1.0 + self.growth) ** t) if 0 <= t < self.years else 0.0

    def balance(self) -> float:
        """Value of the opening balance and all contributions at time ``years``."""
        return float(self.opening_balance * (1.0 + self.rate) ** self.years +
                     sum(self.contribution_at(t) * (1.0 + self.rate) ** (self.years - t) for t in range(self.years)))

    def shifted(self, k: int) -> "FixedAccount | None":
        """The same account seen ``k`` years later (``None`` once it has paid out)."""
        if k <= 0:
            return self
        if k > self.years:
            return None
        opening = self.opening_balance * (1.0 + self.rate) ** k + sum(
            self.contribution_at(t) * (1.0 + self.rate) ** (k - t) for t in range(k))
        return replace(self, contribution=self.contribution * (1.0 + self.growth) ** k, years=self.years - k,
                       opening_balance=float(opening))

    def payout(self) -> float:
        return self.payout_share * self.balance()


@dataclass(frozen=True)
class Household:
    """Household inputs. ``surplus`` is the amount available to invest at time 0, growing by ``step_up`` a year.

    Optional deterministic cash flows adjust that amount year by year (``surplus_at``): ``income_changes``, ``loans``
    and ``accounts`` (EPF/PPF/NPS). ``emergency_reserve`` (in today's rupees) must be held in debt at every node of
    the tree, indexed to general inflation; a shortfall is allowed but heavily penalised."""

    surplus: float
    step_up: float = 0.05
    initial_wealth: Sequence[float] = (0.0, 0.0, 0.0)      # current holdings (equity, debt, gold) in rupees
    initial_basis: Sequence[float] | None = None            # their cost basis; None = no unrealised gains
    age: int = 35
    income_changes: tuple = ()
    loans: tuple = ()
    accounts: tuple = ()
    emergency_reserve: float = 0.0

    def surplus_at(self, t: int) -> float:
        """Rupees available to invest in year ``t`` after income changes, loan payments and account flows."""
        v = self.surplus * (1.0 + self.step_up) ** t
        for ic in self.income_changes:
            if ic.active(t):
                v *= ic.factor
        for ln in self.loans:
            if t < ln.years:
                v -= ln.emi
        for ac in self.accounts:
            if ac.from_surplus:
                v -= ac.contribution_at(t)
            if t == ac.years:
                v += ac.payout()
        return float(v)

    @property
    def has_cashflows(self) -> bool:
        return bool(self.income_changes or self.loans or self.accounts or self.emergency_reserve > 0)

    def first_negative_year(self, horizon: int) -> int | None:
        """First year in ``0..horizon`` in which the loans and contributions exceed the money available."""
        for t in range(horizon + 1):
            if self.surplus_at(t) < -1e-6:
                return t
        return None

    def shifted(self, k: int) -> "Household":
        """The household as it looks ``k`` years from now, with every cash flow re-timed to start at 0, so that
        ``h.shifted(k).surplus_at(t) == h.surplus_at(k + t)``. Wealth is not touched (the caller supplies it); the
        emergency reserve is carried over unchanged (the caller indexes it)."""
        if k <= 0:
            return self
        ics = tuple(replace(ic, from_year=max(0, ic.from_year - k), to_year=None if ic.to_year is None else ic.to_year - k)
                    for ic in self.income_changes if ic.to_year is None or ic.to_year > k)
        loans = tuple(replace(ln, years=ln.years - k) for ln in self.loans if ln.years > k)
        accts = tuple(a for a in (ac.shifted(k) for ac in self.accounts) if a is not None)
        return replace(self, surplus=self.surplus * (1.0 + self.step_up) ** k, income_changes=ics, loans=loans, accounts=accts)

    def scaled(self, u: float) -> "Household":
        """Every rupee amount divided by ``u`` (numerical scaling for the solver)."""
        return replace(
            self, surplus=self.surplus / u,
            initial_wealth=tuple(np.asarray(self.initial_wealth, float) / u),
            initial_basis=None if self.initial_basis is None else tuple(np.asarray(self.initial_basis, float) / u),
            loans=tuple(replace(ln, emi=ln.emi / u) for ln in self.loans),
            accounts=tuple(replace(ac, contribution=ac.contribution / u, opening_balance=ac.opening_balance / u) for ac in self.accounts),
            emergency_reserve=self.emergency_reserve / u)


@dataclass(frozen=True)
class ModelParams:
    """Objective and risk parameters of the stochastic programme."""

    alpha: float = 0.90                  # CVaR confidence level (tail = 1 - alpha)
    default_cvar_limit: float = 0.25     # CVaR bound for high-priority goals without their own limit
    cvar_slack_penalty: float = 50.0     # per unit of limit violation, times the goal's priority
    shortfall_penalty: float = 1.0       # lambda_s: extra penalty per unit shortfall fraction, times priority
    terminal_weight: float = 1.0         # credit for goals due beyond the tree (funded fraction at the leaves)
    terminal_return: float = 0.07        # nominal return used to discount beyond-tree needs back to the leaves
    terminal_savings_credit: float = 0.5  # share of the PV of future surplus counted against beyond-tree needs (0 = ignore future saving)
    expected_inflation: dict = field(default_factory=lambda: {
        "general": 0.055, "education": 0.060, "health": 0.060, "housing": 0.060})   # beyond the tree
    reserve_years: int = 5               # RANDOM goals: reserve credit is weighted by P(event within this many years)
    binary_postponement: bool = True     # False: relax the postponement binaries to [0, 1] (an LP; paying a goal in instalments)
    allow_transfers: bool = True         # allow moving wealth between goal sub-portfolios
    tax: TaxRates = field(default_factory=TaxRates)
    equity_cap: float = 1.0              # maximum share of any goal sub-portfolio in equity
    money_unit: float = 1e5              # the solver works in units of this many rupees (numerical scaling only)
    transfer_cost: float = 0.5           # penalty on moving money between goal accounts, as a multiple of the wealth tie-break
    wealth_tiebreak: float = 1e-3        # tiny reward for expected terminal wealth (per unit of total money available)
    emergency_penalty: float = 10.0      # cost of leaving the emergency reserve unfunded, times the top goal priority
    growth_stage: bool = False           # second solve: with the goal objective held within growth_tol of its best, maximise expected terminal wealth
    growth_tol: float = 5e-4             # share of the goal objective the growth stage may give up (0.05%)
    tol: float = 1e-6


def retirement_factor(
    life: LifeTable, age_at_start: int, real_rate_gap: float, max_years: int | None = None
) -> float:
    """PV, at the first withdrawal, of 1 rupee (today's money) of yearly withdrawals until death.

    ``sum_k S(k) * q**k`` with ``S`` the survival curve from ``age_at_start`` and ``q = (1 + inflation) /
    (1 + return)``, i.e. ``q`` < 1 when the portfolio is expected to beat the goal's inflation. The first
    withdrawal is at the start year (k = 0). The death time is therefore averaged here; Stage 4 simulates actual
    death ages from the life table to evaluate plans.
    """
    curve = life.survival_curve(min(age_at_start, life.max_age))
    k = np.arange(len(curve) - 1 if max_years is None else min(len(curve) - 1, max_years))
    return float(np.sum(curve[k] * (1.0 + real_rate_gap) ** (-k)))


def hazard_from_lifetable(life: LifeTable, age: int, horizon: int) -> list[float]:
    """Conditional yearly death probability ``P(die in year t | alive at the start of year t)`` for
    ``t = 1..horizon`` for a person aged ``age`` now. Use it as a RANDOM goal's ``annual_prob`` for care that
    starts when that person dies: the event tree applies the hazard only while the event has not occurred,
    so the conditional form is the right one."""
    s = life.survival_curve(age)
    out = []
    for t in range(1, horizon + 1):
        alive = s[t - 1] if t - 1 < len(s) else 0.0
        die = (s[t - 1] - s[t]) if t < len(s) else alive
        out.append(float(die / alive) if alive > 0 else 1.0)
    return out

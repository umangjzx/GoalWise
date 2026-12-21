"""Request schemas of the planning API. Money is in rupees; goal targets are in today's rupees.

Limits are deliberate: they keep a single request's scenario tree and solve time bounded on a shared server.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_GOALS = 10
MAX_LEAVES = 150           # product of the branching factors


class Holdings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    equity: float = Field(0.0, ge=0, le=1e11)
    debt: float = Field(0.0, ge=0, le=1e11)
    gold: float = Field(0.0, ge=0, le=1e11)


class IncomeChangeIn(BaseModel):
    """The investable surplus is multiplied by ``factor`` from year ``from_year`` up to (not including) ``to_year``."""
    model_config = ConfigDict(extra="forbid")
    from_year: int = Field(..., ge=1, le=40)
    to_year: int | None = Field(None, ge=2, le=41, description="omit = for good")
    factor: float = Field(..., ge=0, le=3, description="0.5 = half the usual surplus, 1.3 = 30% more")

    @model_validator(mode="after")
    def _order(self):
        if self.to_year is not None and self.to_year <= self.from_year:
            raise ValueError("to_year must be after from_year")
        return self


class LoanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=60)
    monthly_emi: float = Field(..., gt=0, le=1e8)
    years_left: int = Field(..., ge=1, le=40)


class AccountIn(BaseModel):
    """EPF / PPF / NPS or another fixed-rate account that pays out in cash after ``years_to_payout`` years."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=60)
    kind: Literal["EPF", "PPF", "NPS", "OTHER"] = "OTHER"
    yearly_contribution: float = Field(..., ge=0, le=1e9)
    rate: float = Field(..., ge=0, le=0.20, description="assumed yearly return")
    years_to_payout: int = Field(..., ge=1, le=40)
    payout_share: float = Field(1.0, gt=0, le=1, description="share of the balance paid as cash (NPS: about 0.6)")
    from_surplus: bool = Field(True, description="False when the contribution is already deducted before the surplus (EPF)")
    growth: float = Field(0.0, ge=-0.2, le=0.5, description="yearly growth of the contribution")


class HouseholdIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age: int = Field(35, ge=18, le=80)
    surplus: float = Field(..., ge=0, le=1e10, description="investable surplus this year (rupees)")
    step_up: float = Field(0.05, ge=-0.2, le=0.5, description="yearly growth of the surplus")
    initial_wealth: Holdings = Holdings()
    initial_basis: Holdings | None = Field(None, description="cost basis of the holdings; omit = no unrealised gains")
    income_changes: list[IncomeChangeIn] = Field(default_factory=list, max_length=6)
    loans: list[LoanIn] = Field(default_factory=list, max_length=5)
    accounts: list[AccountIn] = Field(default_factory=list, max_length=5)
    emergency_months: float = Field(0.0, ge=0, le=24, description="months of expenses to keep in debt at all times")
    monthly_expenses: float = Field(0.0, ge=0, le=1e8)

    @model_validator(mode="after")
    def _basis_not_above_value(self):
        if self.emergency_months > 0 and self.monthly_expenses <= 0:
            raise ValueError("enter your monthly expenses to size the emergency fund")
        if self.surplus <= 0 and self.initial_wealth.equity + self.initial_wealth.debt + self.initial_wealth.gold <= 0:
            raise ValueError("enter a surplus or existing investments: with neither there is nothing to plan with")
        if self.initial_basis is not None:
            for a in ("equity", "debt", "gold"):
                if getattr(self.initial_basis, a) > getattr(self.initial_wealth, a) * 1.000001 + 1e-9:
                    raise ValueError(f"initial_basis.{a} cannot exceed initial_wealth.{a} (the model has no unrealised losses)")
        return self


class GoalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=60)
    type: Literal["FIXED", "FLEXIBLE", "RANDOM", "RETIREMENT"] = "FIXED"
    target: float = Field(..., gt=0, le=1e11, description="lump sum (RETIREMENT: yearly withdrawal) in today's rupees")
    year: int | None = Field(None, ge=0, le=40, description="years from now (RETIREMENT: first withdrawal year; "
                                                            "may be omitted when retire_age is given)")
    inflation: Literal["general", "education", "health", "housing"] = "general"
    priority: float = Field(1.0, ge=0, le=10)
    max_postpone: int = Field(0, ge=0, le=5)
    postpone_penalty: float = Field(0.10, ge=0, le=1)
    annual_prob: float | None = Field(None, gt=0, le=1, description="RANDOM goals: yearly probability of occurring")
    high_priority: bool = False
    cvar_limit: float | None = Field(None, ge=0, le=1)
    retire_age: int | None = Field(None, ge=40, le=90, description="RETIREMENT goals: age at the first withdrawal")

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v

    @model_validator(mode="after")
    def _by_type(self):
        t = self.type
        if t == "RETIREMENT" and self.year is None and self.retire_age is None:
            raise ValueError("RETIREMENT goals need retire_age (or a year)")
        if t not in ("RANDOM", "RETIREMENT") and self.year is None:
            raise ValueError(f"{t} goals need a year")
        if t == "RANDOM" and self.annual_prob is None:
            raise ValueError("RANDOM goals need annual_prob")
        if self.max_postpone and t != "FLEXIBLE":
            raise ValueError("only FLEXIBLE goals can be postponed")
        return self


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branching: list[int] = Field(default_factory=lambda: [6, 5, 4], description="branches per year of the scenario tree")
    seed: int = Field(2026, ge=0, le=2**31 - 1)
    alpha: float = Field(0.90, ge=0.5, le=0.99, description="CVaR confidence level")
    default_cvar_limit: float = Field(0.25, ge=0, le=1)
    equity_cap: float = Field(1.0, ge=0.1, le=1.0)
    binary_postponement: bool = True
    retirement_real_gap: float = Field(0.014, ge=0.0, le=0.08)
    time_limit: float = Field(60.0, ge=5, le=600)
    mip_gap: float = Field(0.01, ge=0.0005, le=0.1)
    compute_vss: bool = False
    retirement_check: bool = Field(True, description="simulate living off each retirement corpus (death age and returns drawn at random)")
    return_view: Literal["historical", "blended", "longrun"] = Field(
        "blended", description="historical: bootstrap the sample as it is; blended: shift mean returns halfway towards a long-run "
                               "assumption; longrun: use the assumption's mean returns (the sample still supplies the volatility and correlations)")
    stability_seeds: int = Field(0, ge=0, le=4, description="extra solves with other random seeds, to show how much the first-stage split moves")

    @field_validator("branching")
    @classmethod
    def _branching(cls, v: list[int]) -> list[int]:
        if not 1 <= len(v) <= 4:
            raise ValueError("branching needs 1 to 4 stages")
        if any(b < 2 or b > 8 for b in v):
            raise ValueError("each branching factor must be between 2 and 8")
        leaves = 1
        for b in v:
            leaves *= b
        if leaves > MAX_LEAVES:
            raise ValueError(f"the tree has {leaves} leaves; the limit is {MAX_LEAVES}")
        return v


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    household: HouseholdIn
    goals: list[GoalIn] = Field(..., min_length=1, max_length=MAX_GOALS)
    settings: SettingsIn = SettingsIn()

    @model_validator(mode="after")
    def _cross_checks(self):
        names = [g.name.casefold() for g in self.goals]
        if len(set(names)) != len(names):
            raise ValueError("goal names must be unique (ignoring upper/lower case)")
        if all(g.priority <= 0 for g in self.goals):
            raise ValueError("at least one goal needs a priority above 0, otherwise the plan has nothing to protect")
        age = self.household.age
        for g in self.goals:
            if g.type != "RETIREMENT":
                continue
            if g.retire_age is None:                         # derive it from the year
                if age + (g.year or 0) < 40:
                    raise ValueError(f"{g.name}: retirement before age 40 is outside the model; give retire_age")
                g.retire_age = age + (g.year or 0)
            expected = g.retire_age - age
            if expected <= 0:
                raise ValueError(f"{g.name}: retire_age ({g.retire_age}) must be above the household age ({age})")
            if expected > 40:
                raise ValueError(f"{g.name}: retirement {expected} years away is outside the model (at most 40)")
            if g.year is None:
                g.year = expected
            elif g.year != expected:
                raise ValueError(f"{g.name}: year ({g.year}) must equal retire_age - age ({expected}), or be omitted")
        return self


class QuickCheckRequest(BaseModel):
    """"If I invest this much for this long, what might I end up with?" A single-goal check for people just starting out."""
    model_config = ConfigDict(extra="forbid")
    lump: float = Field(0.0, ge=0, le=1e10, description="money you put in today (rupees)")
    monthly: float = Field(0.0, ge=0, le=1e8, description="money you add every month (rupees)")
    years: int = Field(..., ge=1, le=40)
    target: float | None = Field(None, gt=0, le=1e11, description="what you want to have, in today's rupees")
    step_up: float = Field(0.0, ge=-0.2, le=0.5, description="yearly growth of the monthly amount")
    return_view: Literal["historical", "blended", "longrun"] = "blended"
    annual_fee: float = Field(0.005, ge=0, le=0.05, description="yearly fund cost (expense ratio), e.g. 0.005 = 0.5%")
    tax_rate: float = Field(0.0, ge=0, lt=1, description="tax on the gain when you cash out")
    tax_exempt: float = Field(0.0, ge=0, le=1e10, description="gain that is free of tax (rupees)")
    fixed_rate: float | None = Field(None, ge=0, le=0.2, description="adds a guaranteed-rate option such as PPF or an FD")

    @model_validator(mode="after")
    def _something_to_invest(self):
        if self.lump + self.monthly <= 0:
            raise ValueError("enter a lump sum, a monthly amount, or both")
        return self


class FundLookbackRequest(BaseModel):
    """What money put into one real mutual fund would be worth today."""
    model_config = ConfigDict(extra="forbid")
    code: int = Field(..., ge=1, le=10_000_000, description="AMFI scheme code")
    lump: float = Field(0.0, ge=0, le=1e10)
    monthly: float = Field(0.0, ge=0, le=1e8)
    years: int = Field(..., ge=1, le=40)

    @model_validator(mode="after")
    def _something_to_invest(self):
        if self.lump + self.monthly <= 0:
            raise ValueError("enter a lump sum, a monthly amount, or both")
        return self


class EduLoanRequest(BaseModel):
    """Can I afford this education loan, and what does it cost?"""
    model_config = ConfigDict(extra="forbid")
    loan_amount: float = Field(..., gt=0, le=1e9)
    rate: float = Field(..., ge=0, le=0.30, description="yearly interest rate, e.g. 0.105")
    study_years: int = Field(..., ge=1, le=6)
    moratorium_months: int = Field(6, ge=0, le=24, description="months after the course before repayment starts")
    repay_years: int = Field(..., ge=1, le=25)
    pay_interest_during_study: bool = False
    starting_salary: float = Field(..., gt=0, le=1e9, description="yearly take-home pay when repayment starts")
    salary_growth: float = Field(0.07, ge=-0.1, le=0.3)
    extra_monthly: float = Field(0.0, ge=0, le=1e8, description="extra paid every month on top of the EMI")
    tax_rate: float = Field(0.0, ge=0, lt=1, description="your tax rate if you claim the education-loan interest deduction (Section 129 of the Income-tax Act 2025, formerly 80E; old regime)")
    processing_fee: float = Field(0.0, ge=0, le=0.05, description="one-time fee as a share of the loan, e.g. 0.01 = 1%")


class FeedbackRequest(BaseModel):
    """A tester's reaction to one result. Holds no inputs and no personal details."""
    model_config = ConfigDict(extra="forbid")
    page: Literal["quick", "loan", "prepay", "lump", "plan"]
    clear: Literal["yes", "partly", "no"]
    would_act: Literal["yes", "maybe", "no"] | None = None
    comment: str = Field("", max_length=500)


class HoldingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: int = Field(..., ge=1, le=10_000_000, description="AMFI scheme code")
    units: float = Field(..., gt=0, le=1e9)


class HoldingsRequest(BaseModel):
    """Real mutual-fund units the household holds; valued at the latest published prices."""
    model_config = ConfigDict(extra="forbid")
    items: list[HoldingIn] = Field(..., min_length=1, max_length=25)


class AIIntakeRequest(BaseModel):
    """A few sentences about the household, read by the optional local assistant into a draft form."""
    model_config = ConfigDict(extra="forbid")
    text: str = Field(..., min_length=15, max_length=1500)


class AIExplainRequest(BaseModel):
    """Explain a finished plan (by its id; the server holds the result) in plain words."""
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(..., min_length=1, max_length=64)
    language: Literal["en", "hi"] = "en"


class PrepayVsInvestRequest(BaseModel):
    """Put spare money into the loan, or into investments?"""
    model_config = ConfigDict(extra="forbid")
    balance: float = Field(..., gt=0, le=1e10, description="what you still owe on the loan (rupees)")
    rate: float = Field(..., ge=0, le=0.30, description="yearly loan rate, e.g. 0.0875")
    years_left: float = Field(..., ge=1, le=30, description="years left on the loan")
    extra_monthly: float = Field(..., gt=0, le=1e8, description="spare money each month, on top of the EMI")
    mix: Literal["safe", "balanced", "growth", "equity"] = "balanced"
    annual_fee: float = Field(0.005, ge=0, le=0.05)
    gain_tax: float = Field(0.0, ge=0, lt=1, description="tax on the investment gain at the end, e.g. 0.125")
    return_view: Literal["historical", "blended", "longrun"] = "blended"


class LumpVsSipRequest(BaseModel):
    """Invest a sum all at once, or spread it over several months?"""
    model_config = ConfigDict(extra="forbid")
    amount: float = Field(..., gt=0, le=1e10)
    years: int = Field(..., ge=1, le=30)
    mix: Literal["safe", "balanced", "growth", "equity"] = "balanced"
    annual_fee: float = Field(0.005, ge=0, le=0.05)
    return_view: Literal["historical", "blended", "longrun"] = "blended"

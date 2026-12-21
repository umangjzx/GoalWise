"""Education loan check: "Can I afford this loan, what does it really cost, and what if things go worse?"

A plain loan calculation, no simulation. The loan is paid out in equal parts at the start of each study year. Interest is
charged monthly on what has been paid out. During the study years and the moratorium after them you either pay that interest
as you go, or it builds up and is added to the loan when repayment starts (how many banks treat it; ask yours). Repayment is
a fixed monthly instalment (EMI) over ``repay_years``. Your take-home pay is assumed to start when repayment starts.

Burden rule of thumb: total EMIs of 40% of take-home pay or less is the usual ceiling banks use; at 25% or less it is comfortable.
"""
from __future__ import annotations

import numpy as np

COMFORTABLE, STRETCHED = 0.25, 0.40


def _emi(balance: float, monthly_rate: float, months: int) -> float:
    if months <= 0:
        raise ValueError("repayment must last at least one month")
    if monthly_rate == 0:
        return balance / months
    return balance * monthly_rate / (1.0 - (1.0 + monthly_rate) ** -months)


def _schedule(balance: float, monthly_rate: float, months: int, emi: float) -> tuple[int, float]:
    """(months to clear, total paid) when paying ``emi`` a month; stops early once the balance is gone."""
    paid, k = 0.0, 0
    b = balance
    while b > 1e-4 and k < 12 * 60:
        interest = b * monthly_rate
        pay = min(emi, b + interest)
        if pay <= interest + 1e-12:
            raise ValueError("the payment does not cover the interest, so the loan would never clear")
        b = b + interest - pay
        paid += pay
        k += 1
    return k, paid


def _case(principal: float, study_years: int, moratorium_months: int, rate: float, repay_years: int,
          pay_interest_during_study: bool, extra_monthly: float = 0.0) -> dict:
    i = rate / 12.0
    tranche = principal / study_years
    wait = 12 * study_years + moratorium_months
    # interest accrued month by month on what has been paid out so far (simple interest, tranches at the start of each study year)
    outstanding, accrued = 0.0, 0.0
    for m in range(wait):
        if m % 12 == 0 and m // 12 < study_years:
            outstanding += tranche
        accrued += outstanding * i
    balance = principal if pay_interest_during_study else principal + accrued
    emi = _emi(balance, i, 12 * repay_years)
    pays = emi + extra_monthly
    months, paid = _schedule(balance, i, 12 * repay_years, pays)
    return dict(principal=principal, accrued=accrued, balance=balance, emi=emi, months=months, repaid=paid,
                interest_during_study=accrued if pay_interest_during_study else 0.0,
                total_paid=paid + (accrued if pay_interest_during_study else 0.0))


def _burden(emi: float, salary: float, growth: float, years: int) -> list[float]:
    return [12.0 * emi / (salary * (1.0 + growth) ** t) for t in range(years)]


def _tone(b: float) -> str:
    return "comfortable" if b <= COMFORTABLE else "stretched" if b <= STRETCHED else "heavy"


def _levers(loan_amount: float, rate: float, study_years: int, moratorium_months: int, repay_years: int, pay_during: bool,
            salary: float, base: dict) -> dict:
    """What you can change to make the loan fit: borrow less, earn more, repay for longer, or pay the interest while studying.

    The EMI is proportional to the amount borrowed (interest builds on what has been paid out, in proportion), so the largest
    loan at a given burden is the current loan scaled by the pay the burden allows over the current EMI.
    """
    allowed = {name: cap * salary / 12.0 for name, cap in (("comfortable", COMFORTABLE), ("ceiling", STRETCHED))}
    tenures = []
    for years in sorted({5, 7, 10, 12, 15, 20, 25, repay_years}):
        c = _case(loan_amount, study_years, moratorium_months, rate, years, pay_during)
        b0 = 12.0 * c["emi"] / salary
        tenures.append(dict(years=years, emi=c["emi"], first_year_burden=b0, tone=_tone(b0),
                            total_interest=c["total_paid"] - loan_amount, current=years == repay_years))

    def shortest(cap: float) -> int | None:
        for years in range(1, 26):
            if 12.0 * _case(loan_amount, study_years, moratorium_months, rate, years, pay_during)["emi"] / salary <= cap + 1e-12:
                return years
        return None

    other = _case(loan_amount, study_years, moratorium_months, rate, repay_years, not pay_during)
    return dict(
        max_loan_comfortable=loan_amount * allowed["comfortable"] / base["emi"],
        max_loan_ceiling=loan_amount * allowed["ceiling"] / base["emi"],
        salary_needed_comfortable=12.0 * base["emi"] / COMFORTABLE,
        salary_needed_ceiling=12.0 * base["emi"] / STRETCHED,
        shortest_repay_comfortable=shortest(COMFORTABLE), shortest_repay_ceiling=shortest(STRETCHED),
        tenures=tenures,
        # the other way of treating interest before repayment: what it does to the EMI and total interest, and the cash it asks for
        interest_choice=dict(pay_during_study=not pay_during, emi=other["emi"], total_interest=other["total_paid"] - loan_amount,
                             cash_needed_before_repayment=(base if pay_during else other)["interest_during_study"]),
    )


def education_loan(*, loan_amount: float, rate: float, study_years: int, moratorium_months: int, repay_years: int,
                   pay_interest_during_study: bool, starting_salary: float, salary_growth: float = 0.07,
                   extra_monthly: float = 0.0, tax_rate: float = 0.0, rate_rise: float = 0.02, salary_cut: float = 0.25,
                   processing_fee: float = 0.0) -> dict:
    if loan_amount <= 0 or starting_salary <= 0:
        raise ValueError("the loan amount and the starting salary must be positive")
    if not 0 <= rate <= 0.30:
        raise ValueError("the interest rate must be between 0% and 30%")
    if not 1 <= study_years <= 6 or not 0 <= moratorium_months <= 24 or not 1 <= repay_years <= 25:
        raise ValueError("study years 1-6, moratorium 0-24 months and repayment 1-25 years")
    if not 0 <= processing_fee <= 0.05:
        raise ValueError("the processing fee must be between 0% and 5% of the loan")
    if not -0.1 <= salary_growth <= 0.3 or extra_monthly < 0 or not 0 <= tax_rate < 1:
        raise ValueError("salary growth must be between -10% and 30%, the extra payment cannot be negative, and the tax rate must be below 100%")

    base = _case(loan_amount, study_years, moratorium_months, rate, repay_years, pay_interest_during_study)
    horizon = min(repay_years, 10)
    burden = _burden(base["emi"], starting_salary, salary_growth, horizon)
    first = burden[0]

    scenarios = []
    for name, r, sal in (("As planned", rate, starting_salary),
                         (f"Salary starts {salary_cut * 100:.0f}% lower", rate, starting_salary * (1 - salary_cut)),
                         (f"Interest rate {rate_rise * 100:.0f} points higher", rate + rate_rise, starting_salary),
                         ("Both", rate + rate_rise, starting_salary * (1 - salary_cut))):
        c = _case(loan_amount, study_years, moratorium_months, r, repay_years, pay_interest_during_study)
        b0 = 12.0 * c["emi"] / sal
        scenarios.append(dict(name=name, emi=c["emi"], first_year_burden=b0, tone=_tone(b0), total_interest=c["total_paid"] - loan_amount))

    out = dict(
        inputs=dict(loan_amount=loan_amount, rate=rate, study_years=study_years, moratorium_months=moratorium_months, repay_years=repay_years,
                    pay_interest_during_study=pay_interest_during_study, starting_salary=starting_salary, salary_growth=salary_growth,
                    extra_monthly=extra_monthly, tax_rate=tax_rate, processing_fee=processing_fee),
        emi=base["emi"], balance_at_repayment_start=base["balance"], interest_before_repayment=base["accrued"],
        interest_paid_during_study=base["interest_during_study"], total_paid=base["total_paid"],
        total_interest=base["total_paid"] - loan_amount, processing_fee=loan_amount * processing_fee,
        total_cost=base["total_paid"] - loan_amount + loan_amount * processing_fee,
        cost_of_borrowing_pct=(base["total_paid"] - loan_amount + loan_amount * processing_fee) / loan_amount,
        monthly_take_home=starting_salary / 12.0, first_year_burden=first, verdict=_tone(first),
        burden_by_year=[dict(year=t + 1, burden=b, tone=_tone(b)) for t, b in enumerate(burden)],
        scenarios=scenarios, survives_stress=all(s["first_year_burden"] <= STRETCHED for s in scenarios),
    )

    out["levers"] = _levers(loan_amount, rate, study_years, moratorium_months, repay_years, pay_interest_during_study, starting_salary, base)

    if extra_monthly > 0:
        fast =_case(loan_amount, study_years, moratorium_months, rate, repay_years, pay_interest_during_study, extra_monthly)
        out["prepayment"] = dict(extra_monthly=extra_monthly, months_to_clear=fast["months"], months_saved=base["months"] - fast["months"],
                                 interest_saved=base["repaid"] - fast["repaid"])

    if tax_rate > 0:
        # Section 129 of the Income-tax Act 2025 (Section 80E before 1 April 2026): interest paid on an education loan is deductible for up to 8 years from when repayment starts (old tax regime only).
        i = rate / 12.0
        b, interest_8y = base["balance"], 0.0
        for _ in range(min(96, 12 * repay_years)):
            it = b * i
            interest_8y += it
            b = b + it - base["emi"]
        out["tax_saving_80e"] = dict(rate=tax_rate, interest_in_first_8_years=interest_8y, estimated_saving=interest_8y * tax_rate,
                                     note="Only under the old tax regime, only for interest (not principal), for up to 8 years. Confirm with a tax professional.")
    return out

"""Education loan check, lump sum vs SIP, and prepay the loan vs invest."""
import numpy as np
import pandas as pd
import pytest

from src.model.eduloan import education_loan
from src.model.lumpvssip import lump_vs_sip
from src.model.prepayvsinvest import prepay_vs_invest
from src.scenarios.bootstrap import BlockBootstrap

LOAN = dict(loan_amount=1_000_000, rate=0.10, study_years=2, moratorium_months=6, repay_years=10, pay_interest_during_study=False,
            starting_salary=600_000, salary_growth=0.07)


def test_emi_matches_the_standard_formula_and_the_balance_clears():
    r = education_loan(**{**LOAN, "study_years": 1, "moratorium_months": 0, "pay_interest_during_study": True})
    assert r["emi"] == pytest.approx(13_215.07, abs=0.01)              # 10 lakh, 10%, 10 years
    assert r["interest_before_repayment"] == pytest.approx(1_000_000 * 0.10 / 12 * 12)
    assert r["total_paid"] == pytest.approx(r["emi"] * 120 + r["interest_paid_during_study"], rel=1e-6)


def test_interest_builds_up_on_what_has_been_paid_out_and_is_added_to_the_loan():
    r = education_loan(**LOAN)
    assert r["interest_before_repayment"] == pytest.approx((0.10 / 12) * (500_000 * 12 + 1_000_000 * 18))     # 2 lakh
    assert r["balance_at_repayment_start"] == pytest.approx(1_200_000)
    paid_as_you_go = education_loan(**{**LOAN, "pay_interest_during_study": True})
    assert paid_as_you_go["balance_at_repayment_start"] == pytest.approx(1_000_000)
    assert paid_as_you_go["emi"] < r["emi"] and paid_as_you_go["interest_paid_during_study"] == pytest.approx(200_000)


def test_burden_and_verdict_follow_the_salary():
    tight = education_loan(**{**LOAN, "starting_salary": 300_000})
    easy = education_loan(**{**LOAN, "starting_salary": 3_000_000})
    assert tight["first_year_burden"] > 0.40 and tight["verdict"] == "heavy" and not tight["survives_stress"]
    assert easy["first_year_burden"] < 0.25 and easy["verdict"] == "comfortable" and easy["survives_stress"]
    assert tight["burden_by_year"][0]["burden"] > tight["burden_by_year"][5]["burden"]       # pay grows, the EMI does not


def test_stress_cases_are_worse_than_the_plan():
    r = education_loan(**LOAN)
    base, cut, rate_up, both = r["scenarios"]
    assert cut["first_year_burden"] == pytest.approx(base["first_year_burden"] / 0.75)
    assert rate_up["emi"] > base["emi"] and rate_up["total_interest"] > base["total_interest"]
    assert both["first_year_burden"] > max(cut["first_year_burden"], rate_up["first_year_burden"])


def test_extra_payments_shorten_the_loan_and_save_interest_and_zero_rate_works():
    r = education_loan(**{**LOAN, "extra_monthly": 5_000})
    p = r["prepayment"]
    assert 0 < p["months_to_clear"] < 120 and p["months_saved"] == 120 - p["months_to_clear"] and p["interest_saved"] > 0
    z = education_loan(**{**LOAN, "rate": 0.0})
    assert z["emi"] == pytest.approx(1_000_000 / 120) and z["total_interest"] == pytest.approx(0.0, abs=1e-6)


def test_tax_saving_counts_only_the_first_eight_years_of_repayment_interest():
    r = education_loan(**{**LOAN, "tax_rate": 0.30})
    t = r["tax_saving_80e"]
    assert t["estimated_saving"] == pytest.approx(0.30 * t["interest_in_first_8_years"])
    assert 0 < t["interest_in_first_8_years"] < r["total_interest"] - r["interest_before_repayment"] + 1
    assert "tax_saving_80e" not in education_loan(**LOAN)


def test_processing_fee_adds_to_the_cost_but_not_the_emi():
    free = education_loan(**LOAN)
    fee = education_loan(**{**LOAN, "processing_fee": 0.01})
    assert fee["processing_fee"] == pytest.approx(10_000) and fee["emi"] == pytest.approx(free["emi"])
    assert fee["total_cost"] == pytest.approx(free["total_interest"] + 10_000)
    assert fee["cost_of_borrowing_pct"] == pytest.approx(free["cost_of_borrowing_pct"] + 0.01)
    assert free["processing_fee"] == 0 and free["total_cost"] == pytest.approx(free["total_interest"])


@pytest.mark.parametrize("kw", [dict(processing_fee=0.2), dict(loan_amount=0), dict(starting_salary=0), dict(rate=0.5), dict(study_years=0), dict(repay_years=30),
                                dict(moratorium_months=40), dict(extra_monthly=-1), dict(salary_growth=0.9)])
def test_loan_rejects_bad_inputs(kw):
    with pytest.raises(ValueError):
        education_loan(**{**LOAN, **kw})


@pytest.fixture(scope="module")
def boot():
    rng = np.random.default_rng(3)
    n = 300
    return BlockBootstrap.from_frame(pd.DataFrame({
        "equity": rng.normal(0.012, 0.06, n), "debt": rng.normal(0.006, 0.006, n),
        "gold": rng.normal(0.008, 0.04, n), "infl_general": rng.normal(0.005, 0.003, n)}), 12)


def test_lump_vs_sip_basic_shape(boot):
    r = lump_vs_sip(boot, amount=500_000, years=5, mix="growth")
    assert [s["months"] for s in r["sips"]] == [3, 6, 12, 24]
    for s in r["sips"]:
        assert 0.0 <= s["prob_lump_ahead"] <= 1.0
        assert s["avg_gain_when_lump_ahead"] >= 0 and s["avg_loss_when_lump_behind"] >= 0
    # the longer the money waits, the more it differs from the lump sum
    assert r["sips"][-1]["median_gap"] > r["sips"][0]["median_gap"] or r["sips"][-1]["prob_lump_ahead"] > r["sips"][0]["prob_lump_ahead"]


def test_with_positive_drift_the_lump_sum_wins_more_often_but_sip_protects_the_start(boot):
    r = lump_vs_sip(boot, amount=500_000, years=10, mix="equity")
    s12 = next(s for s in r["sips"] if s["months"] == 12)
    assert s12["prob_lump_ahead"] > 0.5                                                         # equity drifts up
    assert s12["prob_below_start_after_1y"] <= r["lump"]["prob_below_start_after_1y"] + 0.02      # waiting money is safer after a year
    assert s12["lump_worst_tenth_gap"] < s12["median_gap"]                                       # lump's bad futures are worse than its typical


def test_one_month_spread_is_the_lump_sum_apart_from_one_month_in_debt(boot):
    r = lump_vs_sip(boot, amount=100_000, years=2, spreads=[1])
    assert r["sips"][0]["months"] == 1 and abs(r["sips"][0]["p50"] - r["lump"]["p50"]) < 0.03 * r["lump"]["p50"]


def test_same_seed_same_answer_and_bad_inputs_refused(boot):
    assert lump_vs_sip(boot, amount=1e5, years=3) == lump_vs_sip(boot, amount=1e5, years=3)
    for kw in (dict(amount=0, years=3), dict(amount=1, years=0), dict(amount=1, years=3, mix="cash"), dict(amount=1, years=3, mix="x"),
               dict(amount=1, years=3, annual_fee=0.2), dict(amount=1, years=1, spreads=[12])):
        with pytest.raises(ValueError):
            lump_vs_sip(boot, **kw)


# ---- levers on the education loan -------------------------------------------------------------------------------------------

def test_the_largest_comfortable_loan_lands_exactly_on_the_25_percent_line():
    r = education_loan(**LOAN)
    lv = r["levers"]
    at_limit = education_loan(**{**LOAN, "loan_amount": lv["max_loan_comfortable"]})
    assert at_limit["first_year_burden"] == pytest.approx(0.25, rel=1e-9)
    assert education_loan(**{**LOAN, "loan_amount": lv["max_loan_ceiling"]})["first_year_burden"] == pytest.approx(0.40, rel=1e-9)
    assert education_loan(**{**LOAN, "starting_salary": lv["salary_needed_comfortable"]})["first_year_burden"] == pytest.approx(0.25, rel=1e-9)


def test_longer_repayment_lowers_the_emi_and_raises_the_interest_and_the_shortest_tenures_are_consistent():
    lv = education_loan(**LOAN)["levers"]
    t = lv["tenures"]
    assert [x["years"] for x in t] == sorted(x["years"] for x in t) and sum(x["current"] for x in t) == 1
    assert all(a["emi"] > b["emi"] and a["total_interest"] < b["total_interest"] for a, b in zip(t, t[1:]))
    yrs = lv["shortest_repay_comfortable"]
    assert yrs is None or education_loan(**{**LOAN, "repay_years": yrs})["verdict"] == "comfortable"
    if yrs and yrs > 1:
        assert education_loan(**{**LOAN, "repay_years": yrs - 1})["verdict"] != "comfortable"
    assert education_loan(**{**LOAN, "starting_salary": 20_000})["levers"]["shortest_repay_comfortable"] is None


def test_paying_interest_while_studying_lowers_the_emi_and_the_total_but_costs_cash_now():
    pay_later = education_loan(**LOAN)["levers"]["interest_choice"]
    assert pay_later["pay_during_study"] is True and pay_later["emi"] < education_loan(**LOAN)["emi"]
    assert pay_later["total_interest"] < education_loan(**LOAN)["total_interest"]
    assert pay_later["cash_needed_before_repayment"] == pytest.approx(200_000)
    flipped = education_loan(**{**LOAN, "pay_interest_during_study": True})["levers"]["interest_choice"]
    assert flipped["pay_during_study"] is False and flipped["cash_needed_before_repayment"] == pytest.approx(200_000)


# ---- prepay the loan or invest ----------------------------------------------------------------------------------------------

LOAN2 = dict(balance=2_000_000, rate=0.09, years_left=15, extra_monthly=10_000, mix="growth")


def test_prepaying_clears_the_loan_early_and_saves_interest(boot):
    r = prepay_vs_invest(boot, **LOAN2)
    assert 0 < r["prepay"]["months_to_clear"] < 180 and r["prepay"]["months_saved"] == 180 - r["prepay"]["months_to_clear"]
    assert r["invest"]["interest_paid"] == pytest.approx(r["emi"] * 180 - 2_000_000)
    assert r["prepay"]["interest_saved"] == pytest.approx(r["invest"]["interest_paid"] - r["prepay"]["interest_paid"]) and r["prepay"]["interest_saved"] > 0
    assert 0 <= r["prob_invest_ahead"] <= 1 and r["verdict"] in {"invest", "prepay", "close"}
    assert r["avg_gain_when_invest_ahead"] >= 0 and r["avg_loss_when_invest_behind"] >= 0


def test_when_investing_earns_exactly_the_loan_rate_the_two_strategies_end_level():
    n, rate = 60, 0.09
    flat = BlockBootstrap.from_frame(pd.DataFrame({"equity": [0.0] * n, "debt": [rate / 12] * n, "gold": [0.0] * n, "infl_general": [0.0] * n}), 12)
    r = prepay_vs_invest(flat, balance=1_000_000, rate=rate, years_left=10, extra_monthly=7_000, mix="safe")
    assert r["prepay"]["p50"] == pytest.approx(r["invest"]["p50"], rel=1e-9) and r["prob_invest_ahead"] == 0.0 and r["verdict"] == "prepay"


def test_a_costly_loan_is_best_prepaid_and_a_free_one_is_best_left_alone(boot):
    dear = prepay_vs_invest(boot, **{**LOAN2, "rate": 0.20, "mix": "safe"})
    cheap = prepay_vs_invest(boot, **{**LOAN2, "rate": 0.0, "mix": "equity"})
    assert dear["prob_invest_ahead"] < 0.05 and dear["verdict"] == "prepay"
    assert cheap["prob_invest_ahead"] > 0.9 and cheap["verdict"] == "invest" and cheap["prepay"]["interest_saved"] == pytest.approx(0)


def test_tax_on_gains_helps_prepaying_and_the_run_is_repeatable(boot):
    free, taxed = prepay_vs_invest(boot, **LOAN2), prepay_vs_invest(boot, **LOAN2, gain_tax=0.30)
    assert taxed["prob_invest_ahead"] <= free["prob_invest_ahead"] and taxed["invest"]["p50"] < free["invest"]["p50"]
    assert free == prepay_vs_invest(boot, **LOAN2)


def test_prepay_vs_invest_refuses_bad_inputs(boot):
    for kw in (dict(balance=0), dict(extra_monthly=0), dict(rate=0.4), dict(years_left=0), dict(years_left=31), dict(mix="cash"), dict(annual_fee=0.2), dict(gain_tax=1.0)):
        with pytest.raises(ValueError):
            prepay_vs_invest(boot, **{**LOAN2, **kw})

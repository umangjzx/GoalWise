"""The quick check: one-goal 'what might I end up with' simulation."""
import numpy as np
import pandas as pd
import pytest

from src.model.quickcheck import LIKELY, POSSIBLE, quick_check, verdict
from src.scenarios.bootstrap import BlockBootstrap


@pytest.fixture(scope="module")
def boot():
    rng = np.random.default_rng(1)
    n = 300
    df = pd.DataFrame({"equity": rng.normal(0.012, 0.07, n), "debt": rng.normal(0.006, 0.007, n),
                       "gold": rng.normal(0.010, 0.05, n), "infl_general": rng.normal(0.005, 0.003, n)})
    return BlockBootstrap.from_frame(df, 12)


def test_cash_keeps_exactly_what_was_put_in(boot):
    r = quick_check(boot, lump=100_000, monthly=5_000, years=5, step_up=0.10)
    put = 100_000 + 12 * 5_000 * sum(1.1 ** t for t in range(5))
    assert r["total_put_in"] == pytest.approx(put)
    cash = r["mixes"]["cash"]
    assert cash["nominal"]["p10"] == pytest.approx(put) and cash["nominal"]["p90"] == pytest.approx(put)
    assert cash["real"]["p50"] < put                      # inflation eats it
    assert cash["prob_less_in_real"] == 1.0 and cash["prob_less_than_put_in"] == 0.0


def test_fan_starts_at_the_lump_and_ends_at_the_real_median(boot):
    r = quick_check(boot, lump=200_000, monthly=0, years=8)
    for m in r["mixes"].values():
        f = m["fan"]
        assert len(f["year"]) == 9 and f["p50"][0] == pytest.approx(200_000)
        assert f["p50"][-1] == pytest.approx(m["real"]["p50"])
        assert all(a <= b + 1e-6 for a, b in zip(f["p10"], f["p50"])) and all(a <= b + 1e-6 for a, b in zip(f["p50"], f["p90"]))
        assert f["invested"][-1] == pytest.approx(200_000)


@pytest.mark.parametrize("conf", ["50", "75", "90"])
def test_monthly_needed_reaches_the_target_with_that_confidence(boot, conf):
    base = quick_check(boot, lump=50_000, monthly=1, years=10, target=1_500_000, step_up=0.05)
    need = base["mixes"]["balanced"]["monthly_needed"][conf]
    again = quick_check(boot, lump=50_000, monthly=need, years=10, target=1_500_000, step_up=0.05)
    assert again["mixes"]["balanced"]["prob_reach_target"] == pytest.approx(int(conf) / 100, abs=0.002)


def test_more_confidence_needs_more_money_and_a_bigger_target_lowers_the_chance(boot):
    r = quick_check(boot, lump=0, monthly=10_000, years=10, target=1_000_000)
    n = r["mixes"]["growth"]["monthly_needed"]
    assert n["50"] <= n["75"] <= n["90"]
    lo = quick_check(boot, lump=0, monthly=10_000, years=10, target=1_000_000)["mixes"]["balanced"]["prob_reach_target"]
    hi = quick_check(boot, lump=0, monthly=10_000, years=10, target=3_000_000)["mixes"]["balanced"]["prob_reach_target"]
    assert hi < lo


def test_nothing_needed_when_the_lump_alone_is_enough(boot):
    r = quick_check(boot, lump=5_000_000, monthly=0, years=3, target=100_000)
    assert r["mixes"]["safe"]["monthly_needed"]["90"] == 0.0
    assert r["mixes"]["safe"]["verdict"] == "likely"


def test_same_seed_same_answer_and_target_is_optional(boot):
    a = quick_check(boot, lump=1e5, monthly=2e3, years=6)
    b = quick_check(boot, lump=1e5, monthly=2e3, years=6)
    assert a == b and "prob_reach_target" not in a["mixes"]["balanced"]


def test_verdict_thresholds():
    assert verdict(LIKELY) == "likely" and verdict(LIKELY - 1e-9) == "possible"
    assert verdict(POSSIBLE) == "possible" and verdict(POSSIBLE - 1e-9) == "unlikely"


@pytest.mark.parametrize("kw", [dict(lump=0, monthly=0, years=5), dict(lump=-1, monthly=5, years=5), dict(lump=1, monthly=0, years=0),
                                dict(lump=1, monthly=0, years=41), dict(lump=1, monthly=0, years=5, target=0),
                                dict(lump=1, monthly=0, years=5, mixes={"x": {"equity": 0.8, "debt": 0.5}})])
def test_bad_inputs_are_refused(boot, kw):
    with pytest.raises(ValueError):
        quick_check(boot, **kw)


def test_fees_lower_the_outcome_but_not_cash_or_the_fixed_option(boot):
    free = quick_check(boot, lump=100_000, monthly=3_000, years=10, fixed_rate=0.07)
    paid = quick_check(boot, lump=100_000, monthly=3_000, years=10, fixed_rate=0.07, annual_fee=0.01)
    for k in ("safe", "balanced", "equity"):
        assert paid["mixes"][k]["nominal"]["p50"] < free["mixes"][k]["nominal"]["p50"]
    for k in ("cash", "fixed"):
        assert paid["mixes"][k]["nominal"]["p50"] == pytest.approx(free["mixes"][k]["nominal"]["p50"])


def test_fixed_rate_option_compounds_exactly(boot):
    r = quick_check(boot, lump=100_000, monthly=0, years=5, fixed_rate=0.07)
    f = r["mixes"]["fixed"]
    assert "7.00%" in f["label"]
    assert f["nominal"]["p10"] == pytest.approx(100_000 * 1.07 ** 5) == pytest.approx(f["nominal"]["p90"])
    assert "fixed" not in quick_check(boot, lump=1, monthly=0, years=5)["mixes"]


def test_tax_is_charged_on_the_gain_above_the_exemption_only(boot):
    base = quick_check(boot, lump=100_000, monthly=0, years=10, fixed_rate=0.07)
    taxed = quick_check(boot, lump=100_000, monthly=0, years=10, fixed_rate=0.07, tax_rate=0.20, tax_exempt=10_000)
    eq0, eq1 = base["mixes"]["equity"], taxed["mixes"]["equity"]
    assert eq1["nominal"]["p50"] < eq0["nominal"]["p50"]
    # gain below the exemption pays nothing; above it, 20% of the excess
    gain = eq0["nominal"]["p50"] - 100_000
    expected = eq0["nominal"]["p50"] - 0.20 * max(0.0, gain - 10_000)
    assert eq1["nominal"]["p50"] == pytest.approx(expected, rel=2e-3)
    assert taxed["mixes"]["fixed"]["nominal"]["p50"] == pytest.approx(base["mixes"]["fixed"]["nominal"]["p50"])   # PPF-like: untaxed
    assert taxed["mixes"]["cash"]["nominal"]["p50"] == pytest.approx(100_000)                                      # no gain, no tax


@pytest.mark.parametrize("conf", ["50", "75", "90"])
@pytest.mark.parametrize("tax,exempt", [(0.125, 0.0), (0.125, 125_000.0), (0.3, 10_000.0)])
def test_monthly_needed_stays_exact_with_tax_and_fees(boot, conf, tax, exempt):
    kw = dict(lump=50_000, years=10, target=1_500_000, step_up=0.05, annual_fee=0.005, tax_rate=tax, tax_exempt=exempt)
    need = quick_check(boot, monthly=1, **kw)["mixes"]["balanced"]["monthly_needed"][conf]
    got = quick_check(boot, monthly=need, **kw)["mixes"]["balanced"]["prob_reach_target"]
    assert got == pytest.approx(int(conf) / 100, abs=0.003)


@pytest.mark.parametrize("kw", [dict(annual_fee=0.2), dict(tax_rate=1.0), dict(tax_exempt=-1), dict(fixed_rate=0.5)])
def test_bad_cost_inputs_are_refused(boot, kw):
    with pytest.raises(ValueError):
        quick_check(boot, lump=1000, monthly=0, years=5, **kw)


def test_money_that_only_keeps_up_with_prices_is_not_a_loss_in_real_terms():
    """Rupees paid in later are worth less today, so the real comparison deflates them too. Debt earning exactly the inflation rate,
    with regular monthly money, ends level with what was put in; comparing with the plain rupees paid in would call it a loss."""
    import pandas as pd
    from src.scenarios.bootstrap import BlockBootstrap
    n, m = 120, 1.05 ** (1 / 12) - 1
    flat = BlockBootstrap.from_frame(pd.DataFrame({"equity": [0.0] * n, "debt": [m] * n, "gold": [0.0] * n, "infl_general": [m] * n}), 12)
    r = quick_check(flat, lump=100_000, monthly=10_000, years=10, step_up=0.05)
    safe = r["mixes"]["safe"]
    assert safe["prob_less_in_real"] == 0.0 and safe["prob_less_than_put_in"] == 0.0
    assert safe["real"]["p50"] < r["total_put_in"]                                   # the old comparison would have flagged a loss
    assert safe["fan"]["invested_real"][0] == 100_000 and safe["fan"]["invested_real"][-1] < safe["fan"]["invested"][-1]
    assert safe["fan"]["invested_real"][-1] == pytest.approx(safe["real"]["p50"], rel=1e-6)

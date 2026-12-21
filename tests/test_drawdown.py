import numpy as np
import pytest

from src.data.lifetable import LifeTable
from src.model.drawdown import corpus_for_success, retirement_check, simulate_drawdown
from src.scenarios.bootstrap import BlockBootstrap

NAMES = ["equity", "debt", "gold", "infl_general"]


def flat_boot(real_return: float = 0.0, infl: float = 0.0, n=24):
    """A 'bootstrap' whose every month is the same, so every year returns exactly ``real_return`` in real terms."""
    nominal = (1 + real_return) * (1 + infl) - 1
    m = (1 + nominal) ** (1 / 12) - 1
    mi = (1 + infl) ** (1 / 12) - 1
    data = np.tile([m, m, m, mi], (n, 1))
    return BlockBootstrap(data, NAMES, 12)


def sure_death(at_age: int, max_age: int = 110) -> LifeTable:
    """Nobody dies before ``at_age``; everybody dies during that year."""
    qx = np.zeros(max_age + 1)
    qx[at_age:] = 1.0
    return LifeTable("total", qx)


def test_withdrawals_stop_exactly_when_the_money_is_just_enough():
    life = sure_death(80)                                    # age 60 start: withdrawals at k = 0..20, i.e. 21 of them
    boot = flat_boot(0.0, 0.0)
    ok = simulate_drawdown(21 * 100.0, 100.0, 60, life, boot, n_paths=50)
    assert ok.ruin_prob == 0.0 and ok.mean_years_funded == pytest.approx(21)
    assert ok.median_end_real == pytest.approx(0.0, abs=1e-6)
    short = simulate_drawdown(21 * 100.0 - 1.0, 100.0, 60, life, boot, n_paths=50)
    assert short.ruin_prob == 1.0 and short.ruin_age_median == 80          # runs out at the last withdrawal


def test_positive_real_return_stretches_the_corpus():
    life, boot = sure_death(80), flat_boot(0.04, 0.05)
    # 21 withdrawals in advance at 4% real: PV of an annuity-due
    pv = sum(100.0 / 1.04 ** k for k in range(21))
    assert simulate_drawdown(pv + 1e-6, 100.0, 60, life, boot, n_paths=20).ruin_prob == 0.0
    assert simulate_drawdown(pv - 1.0, 100.0, 60, life, boot, n_paths=20).ruin_prob == 1.0


def test_ruin_probability_falls_with_the_corpus_and_is_reproducible():
    rng = np.random.default_rng(3)
    data = np.column_stack([rng.normal(0.012, 0.05, 300), rng.normal(0.006, 0.004, 300), rng.normal(0.007, 0.03, 300),
                            np.full(300, 0.004)])
    boot = BlockBootstrap(data, NAMES, 12)
    qx = np.concatenate([np.full(65, 0.002), np.linspace(0.01, 1.0, 46)])
    life = LifeTable("total", qx)
    probs = [simulate_drawdown(c, 100.0, 60, life, boot, n_paths=1500, seed=9).ruin_prob for c in (800, 1200, 1800, 2600)]
    assert probs == sorted(probs, reverse=True) and probs[0] > probs[-1]
    again = simulate_drawdown(1200, 100.0, 60, life, boot, n_paths=1500, seed=9).ruin_prob
    assert again == probs[1]
    need = corpus_for_success(0.10, 100.0, 60, life, boot, n_paths=1500, seed=9)
    assert simulate_drawdown(need, 100.0, 60, life, boot, n_paths=1500, seed=9).ruin_prob <= 0.10
    assert simulate_drawdown(need * 0.97, 100.0, 60, life, boot, n_paths=1500, seed=9).ruin_prob > 0.10 - 1e-9


def test_retirement_check_table_is_consistent():
    life, boot = sure_death(80), flat_boot(0.0, 0.0)
    out = retirement_check(100.0, 21.0, 60, life, boot, n_paths=40)
    assert out["model_corpus"] == pytest.approx(2100.0)
    assert [r["ruin_prob"] for r in out["rows"]] == [1.0, 1.0, 0.0, 0.0]            # 60%, 80% short; 100%, 120% enough
    assert out["share_for_90"] == pytest.approx(1.0, abs=0.01) and out["share_for_95"] == pytest.approx(1.0, abs=0.01)


def test_invalid_inputs_are_rejected():
    life, boot = sure_death(80), flat_boot()
    with pytest.raises(ValueError):
        simulate_drawdown(100.0, 0.0, 60, life, boot)
    with pytest.raises(ValueError):
        simulate_drawdown(100.0, 10.0, 60, life, boot, weights={"equity": 0.5, "debt": 0.2, "gold": 0.1})

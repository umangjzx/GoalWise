import numpy as np
import pandas as pd
import pytest

from src.scenarios.bootstrap import BlockBootstrap, compound_annual, mean_shift, rolling_annual


def test_compound_annual_values_and_shape():
    m = np.full((2, 24, 1), 0.01)
    out = compound_annual(m)
    assert out.shape == (2, 2, 1)
    assert out[0, 0, 0] == pytest.approx(1.01**12 - 1)
    with pytest.raises(ValueError):
        compound_annual(np.zeros((1, 13, 1)))


def test_blocks_are_consecutive_and_wrap_circularly():
    N = 50
    bb = BlockBootstrap(np.arange(N, dtype=float)[:, None], ["x"], block_months=12)
    sim = bb.simulate_monthly(200, 36, np.random.default_rng(0))[:, :, 0]
    steps = np.diff(sim, axis=1) % N
    inside = steps.reshape(200, 35)
    # within a block consecutive months differ by 1; only block boundaries (every 12th step) may jump
    mask = np.ones(35, bool)
    mask[[11, 23]] = False
    assert np.all(inside[:, mask] == 1)


def test_partial_last_block_is_truncated():
    bb = BlockBootstrap(np.arange(40, dtype=float)[:, None], ["x"], block_months=7)
    assert bb.simulate_monthly(5, 24, np.random.default_rng(1)).shape == (5, 24, 1)


def test_seed_reproducibility():
    bb = BlockBootstrap(np.random.default_rng(0).normal(size=(100, 3)), list("abc"), 6)
    a = bb.simulate_annual(10, 5, np.random.default_rng(5))
    b = bb.simulate_annual(10, 5, np.random.default_rng(5))
    c = bb.simulate_annual(10, 5, np.random.default_rng(6))
    assert np.array_equal(a, b) and not np.array_equal(a, c)


def test_simulated_moments_match_sample(joint):
    bb = BlockBootstrap.from_frame(joint, block_months=12)
    sim = bb.simulate_annual(20000, 1, np.random.default_rng(0))[:, 0, :]
    hist = rolling_annual(joint)
    np.testing.assert_allclose(sim.mean(0), hist.mean().to_numpy(), atol=0.02)
    np.testing.assert_allclose(sim.std(0), hist.std().to_numpy(), rtol=0.15)


def test_mean_shift_hits_geometric_target(joint):
    shifted = mean_shift(joint, {"equity": 0.10})
    geo_annual = np.expm1(np.log1p(shifted["equity"]).mean() * 12)
    assert geo_annual == pytest.approx(0.10, abs=2e-3)
    assert shifted["debt"].equals(joint["debt"])


def test_mean_shift_weight_blends_history_and_target(joint):
    hist = float(np.expm1(np.log1p(joint["equity"]).mean() * 12))
    half = mean_shift(joint, {"equity": 0.20}, weight=0.5)
    geo = float(np.expm1(np.log1p(half["equity"]).mean() * 12))
    assert geo == pytest.approx(0.5 * hist + 0.5 * 0.20, abs=2e-3)
    np.testing.assert_allclose(mean_shift(joint, {"equity": 0.20}, weight=0.0)["equity"], joint["equity"], atol=1e-12)
    with pytest.raises(ValueError):
        mean_shift(joint, {"equity": 0.2}, weight=1.5)


def test_from_frame_validates_block_length(joint):
    with pytest.raises(ValueError):
        BlockBootstrap.from_frame(joint, block_months=0)
    with pytest.raises(ValueError):
        BlockBootstrap.from_frame(joint, block_months=10_000)


def test_rolling_annual_window_count():
    df = pd.DataFrame({"a": 0.01}, index=pd.date_range("2020-01-31", periods=30, freq="ME"))
    r = rolling_annual(df)
    assert len(r) == 30 - 11 and r["a"].iloc[0] == pytest.approx(1.01**12 - 1)

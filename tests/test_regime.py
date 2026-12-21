import numpy as np
import pytest

from src.scenarios.regime import RegimeModel, fit_regime_model


def make_true_model():
    A = np.array([[0.97, 0.03], [0.20, 0.80]])
    means = np.array([[0.012, 0.004], [-0.020, 0.010]])
    covs = np.array([np.diag([0.03**2, 0.004**2]), np.diag([0.10**2, 0.012**2])])
    return RegimeModel(["eq", "debt"], np.array([0.9, 0.1]), A, means, covs, 0.0, 0)


@pytest.fixture(scope="module")
def fitted():
    true = make_true_model()
    X, S, _ = true.simulate_monthly(1, 4000, np.random.default_rng(3), start_state=0)
    return true, X[0], S[0], fit_regime_model(X[0], ["eq", "debt"], n_states=2, n_init=3, seed=1)


def test_fit_recovers_parameters(fitted):
    true, X, S, m = fitted
    assert m.K == 2
    np.testing.assert_allclose(np.diag(m.A), np.diag(true.A), atol=0.03)
    np.testing.assert_allclose(m.means, true.means, atol=0.008)
    vol = np.sqrt([np.diag(c) for c in m.covs])
    np.testing.assert_allclose(vol, np.sqrt([np.diag(c) for c in true.covs]), rtol=0.15)


def test_states_ordered_by_equity_variance_and_decode_well(fitted):
    _, _, S, m = fitted
    assert m.covs[0, 0, 0] < m.covs[1, 0, 0]
    acc = (m.gamma.argmax(1) == S).mean()
    assert acc > 0.9


def test_rows_of_A_sum_to_one_and_stationary_is_fixed_point(fitted):
    _, _, _, m = fitted
    np.testing.assert_allclose(m.A.sum(1), 1.0)
    s = m.stationary()
    np.testing.assert_allclose(s @ m.A, s, atol=1e-9)
    assert s.sum() == pytest.approx(1.0)
    assert (m.expected_duration() > 1).all()


def test_bic_prefers_two_states_over_one(fitted):
    _, X, _, m2 = fitted
    m1 = fit_regime_model(X, ["eq", "debt"], n_states=1, n_init=1)
    assert m2.bic < m1.bic
    assert m1.A.shape == (1, 1) and m1.A[0, 0] == pytest.approx(1.0)


def test_simulation_shapes_and_state_conditioning(fitted):
    true = fitted[0]
    X, S, s_next = true.simulate_monthly(500, 12, np.random.default_rng(0), start_state=1)
    assert X.shape == (500, 12, 2) and S.shape == (500, 12) and s_next.shape == (500,)
    assert (S[:, 0] == 1).all()
    # starting in the stress state, first-month equity mean is the stress mean
    assert X[:, 0, 0].mean() == pytest.approx(-0.02, abs=0.02)
    assert true.simulate_annual(10, 3, np.random.default_rng(0)).shape == (10, 3, 2)


def test_simulated_state_frequencies_match_stationary(fitted):
    true = fitted[0]
    _, S, _ = true.simulate_monthly(200, 240, np.random.default_rng(1))
    assert S.mean() == pytest.approx(true.stationary()[1], abs=0.03)


def test_filtered_last_state_is_a_distribution(fitted):
    m = fitted[3]
    assert m.filtered_last.sum() == pytest.approx(1.0) and 0 <= m.last_state < 2

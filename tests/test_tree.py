import numpy as np
import pytest

from src.scenarios.bootstrap import BlockBootstrap
from src.scenarios.diagnostics import tree_marginals, tree_moment_report
from src.scenarios.generators import BootstrapGenerator, RegimeGenerator
from src.scenarios.regime import fit_regime_model
from src.scenarios.tree import build_tree, match_moments


def target(d=4, seed=0):
    rng = np.random.default_rng(seed)
    B = rng.normal(size=(d, d))
    return rng.normal(size=d), B @ B.T * 0.01 + 0.001 * np.eye(d)


def wmoments(Y, p):
    m = p @ Y
    D = Y - m
    return m, (D * p[:, None]).T @ D


def test_match_is_exact_when_enough_points():
    mean, cov = target(4)
    X = np.random.default_rng(1).normal(size=(6, 4))
    p = np.full(6, 1 / 6)
    m, c = wmoments(match_moments(X, p, mean, cov), p)
    np.testing.assert_allclose(m, mean, atol=1e-10)
    np.testing.assert_allclose(c, cov, atol=1e-10)


def test_match_with_unequal_probabilities():
    mean, cov = target(3, 2)
    X = np.random.default_rng(2).normal(size=(5, 3))
    p = np.array([0.1, 0.2, 0.3, 0.25, 0.15])
    m, c = wmoments(match_moments(X, p, mean, cov), p)
    np.testing.assert_allclose(m, mean, atol=1e-10)
    np.testing.assert_allclose(c, cov, atol=1e-10)


def test_two_points_match_mean_and_leading_component():
    mean, cov = target(4, 3)
    Y = match_moments(np.random.default_rng(3).normal(size=(2, 4)), np.array([0.5, 0.5]), mean, cov)
    m, c = wmoments(Y, np.array([0.5, 0.5]))
    np.testing.assert_allclose(m, mean, atol=1e-10)
    w, V = np.linalg.eigh(cov)
    lead = np.outer(V[:, -1], V[:, -1]) * w[-1]
    np.testing.assert_allclose(c, lead, atol=1e-10)           # best rank-1 approximation


def test_duplicate_points_do_not_break_matching():
    mean, cov = target(3, 4)
    x = np.random.default_rng(4).normal(size=(1, 3))
    X = np.vstack([x, x, x + 0.5])                            # two identical draws
    p = np.full(3, 1 / 3)
    Y = match_moments(X, p, mean, cov)
    m, c = wmoments(Y, p)
    assert np.all(np.isfinite(Y))
    np.testing.assert_allclose(m, mean, atol=1e-9)


def test_single_point_returned_unchanged():
    X = np.array([[0.1, 0.2]])
    assert np.array_equal(match_moments(X, np.ones(1), np.zeros(2), np.eye(2)), X)


@pytest.fixture(scope="module")
def gens(joint):
    gb = BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=8000)
    gr = RegimeGenerator(fit_regime_model(joint.to_numpy(), list(joint.columns), 2, n_init=2), n_target=8000)
    return gb, gr


def test_tree_structure(gens):
    tr = build_tree(gens[0], [3, 2, 2], np.random.default_rng(0))
    assert [tr.n_nodes(t) for t in range(1, 4)] == [3, 6, 12]
    for t in range(1, 4):
        assert tr.node_prob(t).sum() == pytest.approx(1.0)
        assert tr.children(t).shape == (tr.n_nodes(t - 1) if t > 1 else 1, tr.branching[t - 1], 4)
        np.testing.assert_allclose(tr.child_probs(t).sum(1), 1.0)
    paths = tr.path_values()
    assert paths.shape == (12, 3, 4)
    # a leaf's path ends with its own values and starts with its stage-1 ancestor
    assert np.array_equal(paths[:, 2, :], tr.values[3])
    anc = tr.parent[2][tr.parent[3]]
    assert np.array_equal(paths[:, 0, :], tr.values[1][anc])


def test_non_branching_stages_allowed_and_unmatched(gens):
    tr = build_tree(gens[0], [4, 1, 1], np.random.default_rng(0))
    assert [tr.n_nodes(t) for t in (1, 2, 3)] == [4, 4, 4]
    assert tr.summary()["branching"].tolist() == [4, 1, 1]


def test_invalid_branching_rejected(gens):
    with pytest.raises(ValueError):
        build_tree(gens[0], [3, 0], np.random.default_rng(0))


@pytest.mark.parametrize("which", [0, 1])
def test_matched_tree_hits_conditional_moments(gens, which):
    g = gens[which]
    matched = build_tree(g, [5, 5], np.random.default_rng(1), match=True)
    raw = build_tree(g, [5, 5], np.random.default_rng(1), match=False)
    rm, rr = tree_moment_report(matched, g), tree_moment_report(raw, g)
    assert (rm["max_mean_err"] < 1e-9).all()
    assert (rm["worst_cov_err"] < 1e-6).all()
    assert (rr["max_mean_err"] > rm["max_mean_err"]).all()


def test_regime_tree_children_depend_on_parent_state(gens):
    gr = gens[1]
    tr = build_tree(gr, [4, 4], np.random.default_rng(2))
    assert set(np.unique(tr.state[1])) <= {0, 1}
    rep = tree_moment_report(tr, gr)
    assert (rep["worst_cov_err"] < 0.05).all()                  # 4 children: near-exact for 4 series


def test_tree_marginals_shape(gens):
    tr = build_tree(gens[0], [3, 3], np.random.default_rng(0))
    mg = tree_marginals(tr)
    assert len(mg) == 2 and "mean_equity" in mg and "std_infl_general" in mg

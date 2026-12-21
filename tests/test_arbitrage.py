import numpy as np
import pytest

from src.scenarios.arbitrage import check_tree, node_arbitrage, repair_node, repair_tree
from src.scenarios.bootstrap import BlockBootstrap
from src.scenarios.generators import BootstrapGenerator
from src.scenarios.tree import build_tree

P2 = np.array([0.5, 0.5])


def test_dominated_asset_is_arbitrage():
    R = np.array([[1.10, 1.00], [1.20, 1.05]])               # asset 0 beats asset 1 in both states
    has, gain = node_arbitrage(R, P2)
    assert has and gain > 0.05


def test_priced_consistently_is_not_arbitrage():
    R = np.array([[1.30, 1.00], [0.90, 1.05]])               # state prices q = (0.323, 0.645) > 0
    has, gain = node_arbitrage(R, P2)
    assert not has and gain == pytest.approx(0.0, abs=1e-9)


def test_identical_assets_are_not_arbitrage():
    R = np.array([[1.2, 1.2], [0.9, 0.9]])
    assert not node_arbitrage(R, P2)[0]


def test_repair_makes_node_arbitrage_free_with_small_change():
    R = np.array([[1.10, 1.00, 1.05], [1.25, 1.05, 1.02]])    # 2 states, 3 assets, dominated
    assert node_arbitrage(R, P2)[0]
    Rn, info = repair_node(R, P2)
    assert info["repaired"] and not node_arbitrage(Rn, P2)[0]
    assert np.abs(Rn - R).max() == pytest.approx(info["max_change"])
    assert Rn.min() >= 0.05


def test_repair_is_noop_distance_for_already_free_node():
    R = np.array([[1.30, 1.00, 1.10], [0.90, 1.05, 1.0], [1.05, 1.03, 0.95], [1.2, 0.98, 1.2]])
    p = np.full(4, 0.25)
    if not node_arbitrage(R, p)[0]:
        Rn, info = repair_node(R, p)
        assert info["distance"] < 0.01


def test_long_only_dominance_detection():
    from src.scenarios.arbitrage import has_dominance

    assert has_dominance(np.array([[1.10, 1.00], [1.20, 1.05]]))          # asset 0 beats asset 1 everywhere
    assert not has_dominance(np.array([[1.30, 1.00], [0.90, 1.05]]))      # each wins in one state
    assert not has_dominance(np.array([[1.2, 1.2], [0.9, 0.9]]))          # ties are not dominance


def test_matched_three_child_nodes_are_clean_but_two_child_nodes_are_not(joint):
    gen = BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=8000)
    ok = check_tree(build_tree(gen, [3, 3], np.random.default_rng(3), match=True))
    assert (ok["arbitrage"] == 0).all() and (ok["dominance_share"] == 0).all()
    # 2 children vs 3 assets: a long-short arbitrage always exists (dominance is data-dependent)
    coarse = check_tree(build_tree(gen, [2], np.random.default_rng(3), match=True))
    assert coarse.loc[0, "share"] == 1.0 and coarse.loc[0, "under_determined"]


def test_tree_check_and_repair(joint):
    gen = BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=8000)
    tree = build_tree(gen, [5, 4, 2, 1], np.random.default_rng(7), match=True)
    rep = check_tree(tree)
    by = rep.set_index("stage")
    assert by.loc[1, "arbitrage"] == 0 and by.loc[2, "arbitrage"] == 0     # >= 4 matched children
    assert by.loc[3, "under_determined"] and by.loc[3, "share"] == 1.0     # 2 children, 3 assets
    assert by.loc[4, "skipped"]                                            # single child: not testable
    fixed, stats = repair_tree(tree)
    after = check_tree(fixed).set_index("stage")
    assert after.loc[3, "arbitrage"] == 0
    assert (stats["repaired_share"] == 1.0).all()
    assert (1 + fixed.values[3][:, :3]).min() > 0
    # inflation columns are untouched by the repair
    assert np.array_equal(fixed.values[3][:, 3], tree.values[3][:, 3])

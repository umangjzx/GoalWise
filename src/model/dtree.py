"""Decision tree = market scenario tree x random-goal event states, plus per-goal payment schedules.

RANDOM goals occur at most once. Each node whose path has not yet seen the event gets, per branching child,
both outcomes "event now" / "no event" (probabilities ``h_t`` / ``1 - h_t``); once an event has occurred the
node only carries market branching. The number of nodes grows by roughly a factor ``t + 1`` per random goal
(not ``2^t``), so one or two random goals stay tractable.

``event_mode="expected"`` replaces the event branching by the expected cost (used for the deterministic
expected-value problem behind the VSS).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import numpy as np

from src.scenarios.tree import ScenarioTree

from .goals import Goal, GoalType, Household, INFLATION_SERIES, ModelParams


@dataclass
class DecisionTree:
    T: int
    stage: np.ndarray                    # (n,) stage of each node
    parent: np.ndarray                   # (n,) parent node id, -1 for the root
    prob: np.ndarray                     # (n,) unconditional probability
    R: np.ndarray                        # (n, 3) gross asset returns on arrival (root: ones)
    P: np.ndarray                        # (n, 3) price index since the root (root: ones)
    cum_infl: dict[str, np.ndarray]      # series -> (n,) cumulative inflation factor since the root
    random_goals: list[int]              # indices (into the goal list) of RANDOM goals with event branching
    occ_now: np.ndarray                  # (n, K) bool
    occ_ever: np.ndarray                 # (n, K) bool
    stage_nodes: list[np.ndarray] = field(default_factory=list)
    children: list[list[int]] = field(default_factory=list)
    event_mode: str = "branch"

    @property
    def n(self) -> int:
        return len(self.stage)

    @property
    def leaves(self) -> np.ndarray:
        return self.stage_nodes[self.T]

    def path(self, node: int) -> list[int]:
        out = []
        while node >= 0:
            out.append(int(node))
            node = int(self.parent[node])
        return out[::-1]


def _infl_cols(tree: ScenarioTree) -> dict[str, int]:
    cols = {}
    for s in INFLATION_SERIES:
        name = f"infl_{s}"
        cols[s] = tree.names.index(name) if name in tree.names else tree.names.index("infl_general")
    return cols


def build_decision_tree(
    tree: ScenarioTree, goals: list[Goal], event_mode: str = "branch", max_random: int = 3
) -> DecisionTree:
    """Expand ``tree`` with random-goal events (``event_mode="branch"``) or leave it as is (``"expected"``)."""
    T = tree.n_stages
    a = tree.n_assets
    icol = _infl_cols(tree)
    rnd = [i for i, g in enumerate(goals) if g.type == GoalType.RANDOM] if event_mode == "branch" else []
    if len(rnd) > max_random:
        raise ValueError(f"at most {max_random} RANDOM goals can be branched; got {len(rnd)}")
    K = len(rnd)

    stage = [0]; parent = [-1]; prob = [1.0]; mkt = [0]
    R = [np.ones(a)]; P = [np.ones(a)]
    ci = {s: [1.0] for s in INFLATION_SERIES}
    occ_now = [np.zeros(K, bool)]; occ_ever = [np.zeros(K, bool)]
    stage_nodes = [np.array([0])]
    children: list[list[int]] = [[]]

    for t in range(1, T + 1):
        b = tree.branching[t - 1]
        cp = tree.child_probs(t)
        this = []
        for j in stage_nodes[t - 1]:
            m = mkt[j]
            free = [k for k in range(K) if not occ_ever[j][k]]
            combos = list(itertools.product([False, True], repeat=len(free)))
            for c in range(b):
                tn = m * b + c
                v = tree.values[t][tn]
                for combo in combos:
                    pe = 1.0
                    now = np.zeros(K, bool)
                    for k, hit in zip(free, combo):
                        h = goals[rnd[k]].hazard(t)
                        pe *= h if hit else 1.0 - h
                        now[k] = hit
                    if pe <= 0.0:
                        continue
                    i = len(stage)
                    stage.append(t); parent.append(j); prob.append(prob[j] * cp[m, c] * pe); mkt.append(tn)
                    R.append(1.0 + v[:a]); P.append(P[j] * (1.0 + v[:a]))
                    for s in INFLATION_SERIES:
                        ci[s].append(ci[s][j] * (1.0 + v[icol[s]]))
                    occ_now.append(now); occ_ever.append(occ_ever[j] | now)
                    children.append([]); children[j].append(i); this.append(i)
        stage_nodes.append(np.array(this))
    dt = DecisionTree(
        T=T, stage=np.array(stage), parent=np.array(parent), prob=np.array(prob), R=np.array(R), P=np.array(P),
        cum_infl={s: np.array(x) for s, x in ci.items()}, random_goals=rnd,
        occ_now=np.array(occ_now).reshape(len(stage), K), occ_ever=np.array(occ_ever).reshape(len(stage), K),
        stage_nodes=stage_nodes, children=children, event_mode=event_mode,
    )
    for t in range(T + 1):
        assert abs(dt.prob[dt.stage_nodes[t]].sum() - 1.0) < 1e-9, "node probabilities must sum to 1 per stage"
    return dt


def expected_value_tree(tree: ScenarioTree) -> ScenarioTree:
    """Single-path tree whose stage-``t`` outcome is the probability-weighted mean of stage ``t`` of ``tree``."""
    T = tree.n_stages
    d = len(tree.names)
    vals = [np.empty((0, d))] + [(tree.node_prob(t)[:, None] * tree.values[t]).sum(0, keepdims=True) for t in range(1, T + 1)]
    return ScenarioTree(
        names=list(tree.names), n_assets=tree.n_assets, branching=[1] * T,
        parent=[np.empty(0, int)] + [np.zeros(1, int)] * T, prob=[np.ones(1)] * (T + 1), values=vals,
        state=[np.zeros(1, int)] * (T + 1), meta={"expected_value": True},
    )


@dataclass
class GoalSchedule:
    """What the optimiser needs to know about one goal on a given decision tree."""

    goal: Goal
    index: int
    kind: str                            # "lump" | "corpus"
    due: np.ndarray                      # (n,) rupees due at each node (0 where nothing is due)
    elig: np.ndarray                     # (n,) bool: payment variable exists at this node
    flexible: bool = False
    due_path: np.ndarray | None = None   # (n,) at leaves: 1 if the goal is due on that path, else 0
    loss_credit: np.ndarray | None = None   # (n,) leaf need (rupees) for beyond-tree funding that offsets loss
    reserve_credit: np.ndarray | None = None  # (n,) leaf need for a RANDOM-goal reserve (does not offset loss)
    reserve_weight: float = 0.0
    in_tree_final: bool = True           # False if payment can still happen beyond the tree


def _beyond_need(g: Goal, dt: DecisionTree, params: ModelParams, year: int) -> np.ndarray:
    """Leaf-time rupee need of a goal due in ``year > T``, discounted to the leaves."""
    T = dt.T
    k = year - T
    pi = params.expected_inflation[g.inflation]
    base = g.target * dt.cum_infl[g.inflation] * ((1.0 + pi) / (1.0 + params.terminal_return)) ** k
    if g.type == GoalType.RETIREMENT:
        base = base * g.retirement_factor
    return base


def build_schedules(
    dt: DecisionTree, goals: list[Goal], params: ModelParams, household: Household | None = None
) -> list[GoalSchedule]:
    T, n = dt.T, dt.n
    leaves = dt.leaves
    out: list[GoalSchedule] = []
    for gi, g in enumerate(goals):
        infl = dt.cum_infl[g.inflation]
        due = np.zeros(n); elig = np.zeros(n, bool)
        sch = GoalSchedule(goal=g, index=gi, kind="lump", due=due, elig=elig)
        if g.type in (GoalType.FIXED, GoalType.FLEXIBLE, GoalType.RETIREMENT):
            sch.kind = "corpus" if g.type == GoalType.RETIREMENT else "lump"
            scale = g.retirement_factor if g.type == GoalType.RETIREMENT else 1.0
            first = g.year
            last = g.year + (g.max_postpone if g.type == GoalType.FLEXIBLE else 0)
            if first <= T:
                for t in range(first, min(last, T) + 1):
                    nodes = dt.stage_nodes[t]
                    due[nodes] = g.target * infl[nodes] * scale
                    elig[nodes] = True
                sch.flexible = g.type == GoalType.FLEXIBLE and last > first
                sch.due_path = np.zeros(n); sch.due_path[leaves] = 1.0
                if last > T:                              # window runs past the tree: may still be paid later
                    sch.in_tree_final = False
                    sch.loss_credit = np.zeros(n)
                    sch.loss_credit[leaves] = _beyond_need(g, dt, params, last)[leaves]
            else:
                sch.in_tree_final = False
                sch.due_path = np.zeros(n); sch.due_path[leaves] = 1.0
                sch.loss_credit = np.zeros(n)
                sch.loss_credit[leaves] = _beyond_need(g, dt, params, g.year)[leaves]
        else:                                              # RANDOM
            hz = [g.hazard(t) for t in range(1, T + 1)]
            if dt.event_mode == "branch":
                k = dt.random_goals.index(gi)
                hit = dt.occ_now[:, k]
                due[hit] = g.target * infl[hit]
                elig[hit] = True
                sch.due_path = np.zeros(n); sch.due_path[leaves] = dt.occ_ever[leaves, k].astype(float)
                no_event = leaves[~dt.occ_ever[leaves, k]]
            else:                                          # expected cost: P(event at t) * cost
                surv = 1.0
                for t in range(1, T + 1):
                    nodes = dt.stage_nodes[t]
                    due[nodes] = g.target * infl[nodes] * surv * hz[t - 1]
                    elig[nodes] = True
                    surv *= 1.0 - hz[t - 1]
                sch.due_path = np.zeros(n); sch.due_path[leaves] = 1.0
                no_event = leaves
            rem = 1.0
            for t in range(T + 1, T + 1 + params.reserve_years):
                rem *= 1.0 - g.hazard(t)          # a per-year list shorter than T + reserve_years counts as 0
            sch.reserve_weight = 1.0 - rem
            sch.reserve_credit = np.zeros(n)
            sch.reserve_credit[no_event] = g.target * infl[no_event]
            if dt.event_mode == "expected":
                sch.reserve_weight *= float(np.prod([1.0 - h for h in hz]))
        out.append(sch)
    if household is not None and params.terminal_savings_credit > 0:
        _net_of_future_saving(dt, out, params, household)
    return out


def _net_of_future_saving(dt: DecisionTree, schedules: list[GoalSchedule], params: ModelParams, household: Household) -> None:
    """Reduce beyond-tree needs by the (discounted) surplus the household will still save.

    At each leaf the PV of surplus from year ``T+1`` to the last beyond-tree due year is counted at
    ``terminal_savings_credit`` and spread over the beyond-tree needs in proportion to their size, so every
    such goal's need is scaled by ``1 - coverage`` (coverage <= 1). Rolling re-optimisation replaces this
    anticipation by realised saving as time passes."""
    T = dt.T
    beyond = [sc for sc in schedules if sc.loss_credit is not None]
    if not beyond:
        return
    horizon = max(sc.goal.year + (sc.goal.max_postpone if sc.goal.type == GoalType.FLEXIBLE else 0) for sc in beyond)
    pvs = sum(household.surplus_at(k) / (1.0 + params.terminal_return) ** (k - T) for k in range(T + 1, horizon + 1))
    total = np.sum([sc.loss_credit for sc in beyond], axis=0)
    cover = np.zeros(dt.n)
    nz = total > 0
    cover[nz] = np.minimum(1.0, params.terminal_savings_credit * pvs / total[nz])
    for sc in beyond:
        sc.loss_credit = sc.loss_credit * (1.0 - cover)

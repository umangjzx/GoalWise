"""Top-level entry points: optimise a plan on a scenario tree, value of the stochastic solution, rolling helpers."""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from src.scenarios.tree import ScenarioTree

from .dtree import build_decision_tree, build_schedules, expected_value_tree
from .goals import Goal, GoalType, Household, ModelParams
from .stochastic import Solution, solve


def optimise(
    tree: ScenarioTree, goals: list[Goal], household: Household, params: ModelParams | None = None,
    fixed_first_stage: dict | None = None, **solver_kwargs,
) -> Solution:
    """Build the decision tree for ``tree`` and ``goals`` and solve the stochastic programme."""
    params = params or ModelParams()
    dt = build_decision_tree(tree, goals, "branch")
    return solve(dt, build_schedules(dt, goals, params, household), household, params, fixed_first_stage, **solver_kwargs)


@dataclass
class VSSResult:
    sp: Solution                  # the stochastic solution (recourse problem, RP)
    ev: Solution                  # the deterministic expected-value problem
    eev: Solution                 # the SP with its first stage fixed at the EV solution
    vss: float                    # RP - EEV (objective units, >= 0 up to solver tolerance)

    @property
    def vss_relative(self) -> float:
        return self.vss / abs(self.sp.objective) if self.sp.objective else float("nan")


def value_of_stochastic_solution(
    tree: ScenarioTree, goals: list[Goal], household: Household, params: ModelParams | None = None,
    sp: Solution | None = None, **solver_kwargs
) -> VSSResult:
    """``VSS = RP - EEV``.

    RP: the stochastic programme on ``tree``. EV: the same model on a single path with mean returns/inflation
    and RANDOM goals replaced by their expected cost. EEV: the stochastic programme with the *first-stage*
    decisions (money added and holdings per goal) fixed at the EV solution; later stages stay free
    (recourse). Positive VSS = ignoring uncertainty in today's decision costs that much objective value.
    """
    params = params or ModelParams()
    sp = sp if sp is not None else optimise(tree, goals, household, params, **solver_kwargs)
    dt_ev = build_decision_tree(expected_value_tree(tree), goals, "expected")
    ev = solve(dt_ev, build_schedules(dt_ev, goals, params, household), household, params, **solver_kwargs)
    fixed = {"x0": ev.x[0], "c0": ev.c[0]}
    eev = optimise(tree, goals, household, params, fixed_first_stage=fixed, **solver_kwargs)
    return VSSResult(sp=sp, ev=ev, eev=eev, vss=sp.objective - eev.objective)


def shift_goals(goals: list[Goal], years: int) -> list[Goal]:
    """Goals as seen ``years`` later (rolling horizon): due years move closer, goals already due are dropped,
    random-goal hazards shift. Targets stay in today's rupees of the *new* date (the caller re-bases them with
    realised inflation)."""
    out = []
    for g in goals:
        if g.type == GoalType.RANDOM:
            ap = g.annual_prob
            ap = ap if np.isscalar(ap) else list(ap)[years:]
            out.append(replace(g, annual_prob=ap))
        elif g.year - years >= 0:
            out.append(replace(g, year=g.year - years))
    return out

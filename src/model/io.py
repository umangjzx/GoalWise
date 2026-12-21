"""Load a household, goals and model parameters from YAML (used by the report script, API and app)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from src.data.lifetable import LifeTable

from .goals import (ASSETS, FixedAccount, Goal, GoalType, Household, IncomeChange, Loan, ModelParams, TaxRates,
                    retirement_factor)


def _vec(d: dict | None) -> tuple[float, float, float]:
    d = d or {}
    return tuple(float(d.get(a, 0.0)) for a in ASSETS)


def household_from_dict(d: dict[str, Any]) -> Household:
    """Household from a YAML/JSON mapping. Optional keys: ``income_changes`` (``from_year, factor, to_year``),
    ``loans`` (``name, emi`` per year, ``years``), ``accounts`` (``name, contribution, rate, years, payout_share,
    from_surplus, growth``) and ``emergency_reserve`` (today's rupees)."""
    basis = d.get("initial_basis")
    return Household(
        surplus=float(d["surplus"]), step_up=float(d.get("step_up", 0.05)), age=int(d.get("age", 35)),
        initial_wealth=_vec(d.get("initial_wealth")), initial_basis=_vec(basis) if basis else None,
        income_changes=tuple(IncomeChange(**x) for x in d.get("income_changes", [])),
        loans=tuple(Loan(**x) for x in d.get("loans", [])),
        accounts=tuple(FixedAccount(**x) for x in d.get("accounts", [])),
        emergency_reserve=float(d.get("emergency_reserve", 0.0)),
    )


def goal_from_dict(d: dict[str, Any], life: LifeTable | None = None, household_age: int = 35, real_gap: float = 0.014) -> Goal:
    d = dict(d)
    typ = GoalType(d.pop("type", "FIXED"))
    retire_age = d.pop("retire_age", None)
    if typ == GoalType.RETIREMENT and d.get("retirement_factor") is None:
        if life is None:
            raise ValueError("a life table is needed to size a RETIREMENT goal")
        age = int(retire_age) if retire_age is not None else household_age + int(d["year"])
        d["retirement_factor"] = retirement_factor(life, age, real_gap)
    return Goal(type=typ, **d)


def params_from_dict(d: dict[str, Any] | None) -> ModelParams:
    d = dict(d or {})
    d.pop("retirement_real_gap", None)
    tax = d.pop("tax", None)
    return ModelParams(tax=TaxRates(**tax) if tax else TaxRates(), **d)


def load_case(path: Path, life: LifeTable | None) -> tuple[Household, list[Goal], ModelParams]:
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    hh = household_from_dict(cfg["household"])
    gap = float((cfg.get("model") or {}).get("retirement_real_gap", 0.014))
    goals = [goal_from_dict(g, life, hh.age, gap) for g in cfg["goals"]]
    return hh, goals, params_from_dict(cfg.get("model"))

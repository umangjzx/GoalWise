"""Generate the test households of docs/engine-test-plan.md (12) and docs/engine-test-plan-2.md (24) from fixed rules and seeds.

    python scripts/make_test_households.py        # writes data/inputs/households_enginetest/*.yaml; refuses to overwrite
    python scripts/make_test_households.py 2      # the 24 of the second test, in households_enginetest2/

Details the plan leaves open, settled here before any run: resources = starting wealth + the surpluses of years 0-10 in today's
rupees at 5% inflation; need = the goal amounts, with the medical goal weighted by its chance of happening within 10 years and
retirement by its corpus; RETIREMENT goes to the older half; the medical bill is 0.4 to 2.7 times the yearly surplus, the range in
the six existing households; the other goals share the remaining need at random; amounts are rounded to Rs 10,000.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.config import load_config, resolve
from src.data.lifetable import read_life_table
from src.model.goals import retirement_factor

SETS = {"1": (20261228, 12, "h", "households_enginetest"), "2": (20261229, 24, "k", "households_enginetest2")}


def households(SEED: int, N: int, prefix: str) -> list[dict]:
    cfg = load_config()
    life = read_life_table(resolve(cfg, cfg["lifetable"]["csv"]), "total", cfg["lifetable"]["max_age"])
    rng = np.random.default_rng(SEED)
    ages = rng.integers(25, 56, N)
    oldest = set(np.argsort(-ages, kind="stable")[: N // 2].tolist())
    ratios = rng.permutation(np.repeat([0.7, 1.0, 1.4], N // 3))
    out = []
    for i in range(N):
        age, ratio = int(ages[i]), float(ratios[i])
        surplus = float(np.round(rng.uniform(1.5e5, 15e5), -4))
        step = float(np.round(rng.uniform(0.0, 0.08), 3))
        wealth = np.round(rng.uniform(0, 8) * surplus * rng.dirichlet(np.ones(3)), -4)
        resources = float(wealth.sum() + sum(surplus * ((1 + step) / 1.05) ** t for t in range(11)))
        years = sorted(rng.choice(np.arange(2, 10), size=int(rng.integers(1, 3)), replace=False).tolist())
        goals = [dict(name=f"Education {j + 1}", type="FIXED", year=int(y), inflation="education", priority=3.0, high_priority=True)
                 for j, y in enumerate(years)]
        goals.append(dict(name="Home", type="FLEXIBLE", year=int(rng.integers(3, 8)), max_postpone=int(rng.integers(1, 3)),
                          postpone_penalty=0.10, inflation="housing", priority=float(rng.choice([1.0, 1.5, 2.0]))))
        p = float(np.round(rng.uniform(0.04, 0.08), 3))
        goals.append(dict(name="Medical emergency", type="RANDOM", annual_prob=p, inflation="health", priority=2.5, high_priority=True))
        weight = [1.0] * (len(goals) - 1) + [1 - (1 - p) ** 10]
        if i in oldest:
            goals.append(dict(name="Retirement", type="RETIREMENT", year=10, inflation="general", priority=3.0, retire_age=age + 10))
            weight.append(retirement_factor(life, age + 10, 0.014))
        med = next(k for k, g in enumerate(goals) if g["type"] == "RANDOM")
        goals[med]["target"] = float(np.round(rng.uniform(0.4, 2.7) * surplus, -4))
        rest = ratio * resources - goals[med]["target"] * weight[med]              # need left for the other goals
        others = [k for k in range(len(goals)) if k != med]
        for k, x in zip(others, rng.dirichlet(np.full(len(others), 4.0))):
            goals[k]["target"] = float(max(np.round(x * rest / weight[k], -4), 1e4))
        w = dict(zip(("equity", "debt", "gold"), map(float, wealth)))
        out.append(dict(name=f"{prefix}{i + 1:02d}", ratio=ratio, case=dict(
            household=dict(age=age, surplus=surplus, step_up=step, initial_wealth=w, initial_basis=dict(w)),
            model=dict(alpha=0.90, default_cvar_limit=0.25, terminal_return=0.07, retirement_real_gap=0.014), goals=goals)))
    return out


def main() -> int:
    SEED, N, prefix, folder = SETS[sys.argv[1] if len(sys.argv) > 1 else "1"]
    OUT = ROOT / "data/inputs" / folder
    if OUT.exists() and any(OUT.glob("*.yaml")):
        raise SystemExit(f"{OUT} already has households; they are frozen by the test plan")
    OUT.mkdir(parents=True, exist_ok=True)
    for h in households(SEED, N, prefix):
        c = h["case"]
        head = f"# Engine test household {h['name']} (seed {SEED}): age {c['household']['age']}, need about {h['ratio']:g} times resources. Do not edit.\n"
        (OUT / f"{h['name']}.yaml").write_text(head + yaml.safe_dump(c, sort_keys=False, width=200), encoding="utf-8")
        print(head.strip(), "|", "; ".join(f"{g['name']} y{g.get('year', '-')} {g['target'] / 1e5:.1f}L" for g in c["goals"]),
              f"| surplus {c['household']['surplus'] / 1e5:.1f}L wealth {sum(c['household']['initial_wealth'].values()) / 1e5:.1f}L")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

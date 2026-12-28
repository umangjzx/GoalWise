"""Why does the optimiser pay only 75% of medical bills in the 'underfunded' household? (diagnostic, changes nothing)

    python scripts/diagnose_underfunded.py            # about 3 minutes on 8 workers; writes results/diagnose_underfunded.csv

Replays saved backtest paths up to the year of the medical event, for variants that differ in one setting each, and
records the share of the bill paid and the money available. Long-run return view, same tree, seeds and events as
results/stage4_households_prior/.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["GOALWISE_BACKTEST_CASE"] = str(ROOT / "data/inputs/households/underfunded.yaml")

import numpy as np
import pandas as pd

from src.backtest import run as bt
from src.backtest.engine import draw_event_years, run_path

MED, EDU = "Medical emergency", "Education"
# (start, draw): events in years 1-5 that the saved long-run-view run paid at exactly 75%
CASES = [(2009, 4), (2011, 0), (2012, 2), (2012, 3), (2015, 3), (2016, 1)]
VARIANTS = {
    "current settings": {},
    "medical limit 10%": {"med_limit": 0.10},
    "medical limit 40%": {"med_limit": 0.40},
    "no limit on education": {"edu_limit": 1.0},
    "penalty 20": {"penalty": 20.0},
    "penalty 10": {"penalty": 10.0},
    "penalty 4": {"penalty": 4.0},
    "penalty 2": {"penalty": 2.0},
    "bill in hand: limit 0%": {"due_now_zero": True},
}


class _Stop(Exception):
    pass


def one(job):
    start, draw, name = job
    v = VARIANTS[name]
    goals = [replace(g, cvar_limit=v["med_limit"]) if g.name == MED and "med_limit" in v else
             replace(g, cvar_limit=v["edu_limit"]) if g.name == EDU and "edu_limit" in v else g for g in bt._G["goals"]]
    ev = draw_event_years(goals, 10, np.random.default_rng(start * 1000 + draw))
    pol = bt.make_policy(dict(kind="sp", name=name, prior_means=True))
    if "penalty" in v:
        pol.params = replace(pol.params, cvar_slack_penalty=v["penalty"])
    if v.get("due_now_zero"):
        plan = pol._plan_goals
        pol._plan_goals = lambda ctx: [replace(g, cvar_limit=0.0) if g.name == MED and g.type.value == "FIXED" and g.year == 0 else g
                                       for g in plan(ctx)]
    decide, seen = pol.decide, {}

    def spy(ctx):
        d = decide(ctx)
        if ctx.k == ev[MED]:
            st = next(s for s in ctx.states if s.goal.name == MED)
            h = ctx.accounts["pool"]
            seen.update(paid=d.pay.get(MED, np.nan), bill=ctx.amount_due(st), available=h.net_liquid(ctx.tau) + ctx.surplus)
            raise _Stop
        return d

    pol.decide = spy
    try:
        run_path(bt._G["R"], start, 10, bt._G["hh"], goals, pol, ev, bt._G["params"].tax)
    except _Stop:
        pass
    return dict(variant=name, start=start, draw=draw, event_year=ev[MED], failures=pol.failures, relaxed=pol.relaxed, **seen)


def main() -> int:
    jobs = [(s, d, n) for n in VARIANTS for s, d in CASES]
    with ProcessPoolExecutor(8, initializer=bt._init) as ex:
        df = pd.DataFrame(ex.map(one, jobs, chunksize=1))
    out = ROOT / "results/diagnose_underfunded.csv"
    df.to_csv(out, index=False)
    pd.set_option("display.width", 200)
    print(df[df.variant == "current settings"].round(3).to_string(index=False))
    print(df.pivot_table(index="variant", columns=["start", "draw"], values="paid", sort=False).round(3).to_string())
    print("failures", df.failures.sum(), "relaxed", df.relaxed.sum(), "->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

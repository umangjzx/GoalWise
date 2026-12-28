"""Run and judge the engine test of docs/engine-test-plan.md.

    python scripts/engine_test.py --set new          # the 12 generated households (main test), about 2 hours
    python scripts/engine_test.py --set existing     # the six existing households (secondary), about 1 hour
    python scripts/engine_test.py --set new --report # only re-print the verdicts from the saved paths
    python scripts/engine_test.py --set existing --trial   # 1 household, 2 starts, 1 draw: checks the machinery only

A finished household is saved and skipped on restart, so an interrupted run continues where it stopped.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from src.backtest import run as bt
from src.backtest.metrics import cvar
from src.data.config import load_config

SPECS = [
    dict(kind="fixed", name="60/40"),
    dict(kind="sp", name="A", prior_weight=0.5),
    dict(kind="sp", name="B", prior_weight=0.5, due_now_strict=True),
    dict(kind="sp", name="D", bayes_stein=True, due_now_strict=True),
]
STARTS, DRAWS, YEARS, FULL, Z = list(range(2008, 2017)), 3, 10, 0.999, 2.3
DIRS = {"new": "households_enginetest", "existing": "households"}


def scores(gl: pd.DataFrame) -> pd.DataFrame:
    g = gl.assign(wf=gl.priority * gl.funded, ok=(gl.funded >= FULL) | ~gl.needed | ~gl.high_priority)
    s = g.groupby(["group", "strategy", "start", "draw"]).agg(wf=("wf", "sum"), w=("priority", "sum"), hp=("ok", "all")).reset_index()
    return s.assign(score=s.wf / s.w, hp=s.hp.astype(float))


def compare(s: pd.DataFrame, a: str, b: str, col: str) -> tuple[float, float]:
    """Mean of a - b (households averaged within each start year) and its standard error over start years."""
    p = s.pivot_table(index=["group", "start", "draw"], columns="strategy", values=col)
    d = (p[a] - p[b]).groupby("start").mean()
    return float(d.mean()), float(d.std(ddof=1) / np.sqrt(len(d)))


def report(out: Path) -> None:
    gl = pd.concat([pd.read_csv(f) for f in sorted(out.glob("*/goals.csv"))], ignore_index=True)
    pl = pd.concat([pd.read_csv(f) for f in sorted(out.glob("*/paths.csv"))], ignore_index=True)
    bills = pd.concat([pd.read_csv(f) for f in sorted(out.glob("*/bills.csv"))], ignore_index=True)
    s = scores(gl)
    pd.set_option("display.width", 200)
    m = s.merge(pl, on=["group", "strategy", "start", "draw"])
    t = m.groupby("strategy").agg(paths=("score", "size"), score=("score", "mean"), hp_all_funded=("hp", "mean"),
                                  worst10_shortfall=("score", lambda x: cvar(1 - x.to_numpy())), wealth_real_median=("terminal_real", "median"),
                                  equity=("eq", "mean"), debt=("debt", "mean"), gold=("gold", "mean"), turnover=("turnover", "mean"),
                                  failures=("failures", "sum"), relaxed=("relaxed", "sum"), decisions=("K", "sum"))
    print(f"{s.group.nunique()} households, {s.start.nunique()} starts, {s.draw.nunique()} draws\n", t.round(3).to_string())
    t.to_csv(out / "summary.csv")
    h = s.pivot_table(index="group", columns="strategy", values=["score", "hp"])
    print("\nPer household:\n", h.round(3).to_string())
    h.to_csv(out / "per_household.csv")
    C = {(a, b, c): compare(s, a, b, c) for a, b in (("B", "A"), ("D", "B"), ("D", "60/40"), ("A", "60/40"), ("B", "60/40")) for c in ("score", "hp")}
    print("\nPaired differences (SE over start years):")
    for (a, b, c), (d, e) in C.items():
        print(f"  {a} - {b:6s} {c:5s} {d:+.4f}  SE {e:.4f}  {'clear' if abs(d) > Z * e else 'not clear'}")
    pd.DataFrame([dict(a=k[0], b=k[1], measure=k[2], diff=v[0], se=v[1]) for k, v in C.items()]).to_csv(out / "paired.csv", index=False)

    # rule 1: bills A could afford but underpaid, with no other high-priority goal due that year -> B must pay them in full
    n = bills.groupby(["group", "strategy", "start", "draw", "year"]).goal.transform("size")
    b = bills.assign(alone=n == 1)
    k = ["group", "start", "draw", "goal", "year"]
    A = b[(b.strategy == "A") & (b.available >= b.due) & (b.paid_share < FULL) & b.alone]
    j = A[k].merge(b[b.strategy == "B"][k + ["paid_share", "available", "due"]], on=k, how="left")
    fixed = int((j.paid_share >= FULL).sum())
    print(f"\nRule 1 bills: A underpaid {len(A)} affordable bills; B paid {fixed} of them in full")
    if fixed < len(j):
        print(j[~(j.paid_share >= FULL)].to_string(index=False))
    r1 = fixed == len(j) and C["B", "A", "score"][0] >= -0.005
    print("Adopt change 1?", "YES" if r1 else "NO", "" if len(A) else "(no such bill occurred: the first condition is met only trivially)")
    d, e = C["D", "B", "score"]
    print("Adopt change 2?", "YES" if d >= -0.005 else "NO", "- better" if d > Z * e else "- no clear difference" if abs(d) <= Z * e else "- worse")
    q = {c: C["D", "60/40", c] for c in ("score", "hp")}
    ahead = any(q[c][0] > Z * q[c][1] and q[o][0] >= -0.01 for c, o in (("score", "hp"), ("hp", "score")))
    behind = any(q[c][0] < -Z * q[c][1] for c in q)
    print("D against 60/40:", "BEATS" if ahead else "BEHIND" if behind else "LEVEL")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=DIRS, required=True)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--trial", action="store_true")
    args = ap.parse_args()
    cfg = load_config()
    out = ROOT / "results" / ("engine_test_trial" if args.trial else f"engine_test_{args.set}")
    if not args.report:
        starts, draws = (STARTS[::8], 1) if args.trial else (STARTS, DRAWS)
        files = sorted((ROOT / "data/inputs" / DIRS[args.set]).glob("*.yaml"))[-1 if args.trial else None:]
        t0 = time.time()
        for f in files:
            d = out / f.stem
            if (d / "goals.csv").exists():
                print(f"{f.stem}: already done", flush=True)
                continue
            os.environ["GOALWISE_BACKTEST_CASE"] = str(f)
            outs = bt.run_many([dict(spec=sp, start=s, draw=r, K=YEARS) for sp in SPECS for s in starts for r in range(draws)],
                               cfg["backtest"]["workers"])
            gl, pl = bt.collect(outs, f.stem)
            bills = pd.DataFrame([dict(group=f.stem, strategy=o["result"].strategy, start=o["task"]["start"], draw=o["task"]["draw"], **b)
                                  for o in outs for b in o["bills"]],
                                 columns=["group", "strategy", "start", "draw", "goal", "year", "due", "paid_share", "available"])
            d.mkdir(parents=True, exist_ok=True)
            pl.to_csv(d / "paths.csv", index=False)
            bills.to_csv(d / "bills.csv", index=False)
            gl.to_csv(d / "goals.csv", index=False)                  # last: its presence marks the household as done
            print(f"{f.stem}: {len(outs)} paths, {time.time() - t0:.0f} s so far, failures {int(pl.failures.sum())}, relaxed {int(pl.relaxed.sum())}", flush=True)
    report(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

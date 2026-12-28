"""Run and judge the second engine test (docs/engine-test-plan-2.md): a fairer 60/40, and a new rule for change 1.

    python scripts/engine_test_2.py            # the 24 generated households, about 1.5 to 2 hours; continues if interrupted
    python scripts/engine_test_2.py --seen     # the fairer 60/40 only, on the 18 households of the first test (seconds)
    python scripts/engine_test_2.py --report   # only re-print the verdicts from the saved paths
    python scripts/engine_test_2.py --trial    # 1 household, 2 starts, 1 draw: checks the machinery only
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import pandas as pd

from engine_test import DRAWS, STARTS, WORKERS, Z, compare, piece, save, scores
from src.backtest import run as bt
from src.backtest.metrics import cvar

PLAIN, CAREFUL = "60/40", "60/40, important first"
CARE = dict(kind="reserved", name=CAREFUL)
SPECS = [dict(kind="fixed", name=PLAIN), CARE, dict(kind="sp", name="A", prior_weight=0.5),
         dict(kind="sp", name="B", prior_weight=0.5, due_now_strict=True)]
INPUTS, RESULTS = ROOT / "data/inputs", ROOT / "results"
LABEL = {"score": "score", "hp": "protected goals all funded"}


def load(out: Path, kind: str) -> pd.DataFrame:
    return pd.concat([pd.read_csv(f) for f in sorted(out.glob(f"*/{kind}.csv"))], ignore_index=True)


def run(files: list[Path], specs: list[dict], out: Path, starts: list[int], draws: int) -> None:
    todo, t0 = [f for f in files if not (out / f.stem / "goals.csv").exists()], time.time()
    print(f"{len(files) - len(todo)} households already done, {len(todo)} to run", flush=True)
    parts: dict[str, list] = {str(f): [] for f in todo}
    with ProcessPoolExecutor(WORKERS, initializer=bt._init) as ex:
        for fut in as_completed([ex.submit(piece, (str(f), s, draws, specs)) for f in todo for s in starts]):
            file, outs = fut.result()
            parts[file].append(outs)
            if len(parts[file]) == len(starts):
                save(out, Path(file).stem, [o for p in parts[file] for o in p], time.time() - t0, specs)


def verdict(s: pd.DataFrame, a: str, b: str) -> str:
    q = {c: compare(s, a, b, c) for c in ("score", "hp")}
    for c, (d, e) in q.items():
        print(f"  {a} - {b}: {LABEL[c]:27s} {d:+.4f}  SE {e:.4f}  {'clear' if abs(d) > Z * e else 'not clear'}")
    ahead = any(q[c][0] > Z * q[c][1] and q[o][0] >= -0.01 for c, o in (("score", "hp"), ("hp", "score")))
    return "BETTER" if ahead else "BEHIND" if any(d < -Z * e for d, e in q.values()) else "LEVEL"


def table(gl: pd.DataFrame, pl: pd.DataFrame, s: pd.DataFrame) -> pd.DataFrame:
    m = s.merge(pl, on=["group", "strategy", "start", "draw"])
    return m.groupby("strategy").agg(paths=("score", "size"), score=("score", "mean"), protected_all=("hp", "mean"),
                                     worst10=("score", lambda x: cvar(1 - x.to_numpy())), wealth_median=("terminal_real", "median"),
                                     equity=("eq", "mean"), debt=("debt", "mean"), gold=("gold", "mean"), turnover=("turnover", "mean"),
                                     failures=("failures", "sum"), relaxed=("relaxed", "sum"), decisions=("K", "sum"))


def funded_by_goal(gl: pd.DataFrame) -> pd.DataFrame:
    n = gl[gl.needed].copy()
    n["kind"] = n.goal.str.replace(r" \d$", "", regex=True)
    return n.pivot_table(index="kind", columns="strategy", values="funded")


def report(out: Path, folder: str) -> None:
    pd.set_option("display.width", 220, "display.max_columns", 30)
    gl, pl = load(out, "goals"), load(out, "paths")
    s = scores(gl)
    need = {f.stem: float(re.search(r"about ([\d.]+) times", f.read_text(encoding="utf-8")).group(1)) for f in (INPUTS / folder).glob("*.yaml")}
    s["need"] = s.group.map(need)
    t = table(gl, pl, s)
    print(f"{s.group.nunique()} households, {s.start.nunique()} starts, {s.draw.nunique()} draws\n{t.round(3).to_string()}")
    t.to_csv(out / "summary.csv")
    h = s.pivot_table(index=["need", "group"], columns="strategy", values=["score", "hp"])
    h.to_csv(out / "per_household.csv")
    print("\nPer household:\n" + h.round(3).to_string())
    print("\nAverage share funded, all households:\n" + funded_by_goal(gl).round(3).to_string())
    print("\nAverage share funded, need 1.4:\n" + funded_by_goal(gl[gl.group.map(need) == 1.4]).round(3).to_string())

    print("\nQUESTION 1: adopt change 1?")
    (dh, eh), (ds, es) = compare(s, "B", "A", "hp"), compare(s, "B", "A", "score")
    r = gl[gl.type == "RETIREMENT"].groupby("strategy").funded.mean()
    dr = float(r["B"] - r["A"]) if len(r) else 0.0
    c = [dh > Z * eh, ds >= -0.005, dr >= -0.05]
    print(f"  protected goals all funded {dh:+.4f} (SE {eh:.4f}), clearly higher: {c[0]}\n  score {ds:+.4f} (SE {es:.4f}), at least -0.005: {c[1]}"
          f"\n  retirement funding {dr:+.4f}, at least -0.05: {c[2]}\n  -> {'YES' if all(c) else 'NO'}")
    opt = "B" if all(c) else "A"
    print(f"\nQUESTION 2: is the optimiser ({opt}) better than the fairer 60/40?\n  -> {verdict(s, opt, CAREFUL)}")
    hard = s[s.need == 1.4]
    if len(hard):
        print(f"\nQUESTION 3: the same for stretched households ({hard.group.nunique()})\n  -> {verdict(hard, opt, CAREFUL)}")
    print("\nFor information (no rule attached):")
    for a, b in ((opt, PLAIN), (CAREFUL, PLAIN), ("B" if opt == "A" else "A", CAREFUL)):
        verdict(s, a, b)


def seen(out: Path) -> None:
    """The fairer 60/40 beside the saved results of the first test's 18 households (descriptive only)."""
    run([f for d in ("households_enginetest", "households") for f in sorted((INPUTS / d).glob("*.yaml"))], [CARE], out, STARTS, DRAWS)
    for old, title in (("engine_test_new", "first test, 12 generated"), ("engine_test_existing", "the six existing")):
        g = load(RESULTS / old, "goals")
        s = scores(pd.concat([g, load(out, "goals").query("group in @g.group.unique()")], ignore_index=True))
        print(f"\n{title}\n{s.groupby('strategy')[['score', 'hp']].mean().round(3).to_string()}")
        for a in ("A", "B"):
            verdict(s, a, CAREFUL)


def main() -> int:
    ap = argparse.ArgumentParser()
    for x in ("seen", "report", "trial"):
        ap.add_argument(f"--{x}", action="store_true")
    a = ap.parse_args()
    if a.seen:
        seen(RESULTS / "engine_test_2_seen")
        return 0
    out, files = RESULTS / ("engine_test_2_trial" if a.trial else "engine_test_2"), sorted((INPUTS / "households_enginetest2").glob("*.yaml"))
    if a.trial:
        run(files[:1], SPECS, out, STARTS[::8], 1)
    elif not a.report:
        run(files, SPECS, out, STARTS, DRAWS)
    report(out, "households_enginetest2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

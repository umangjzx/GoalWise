"""Stage 4 across several different households: the same five strategies, one backtest per household.

    python scripts/stage4_households.py                 # all households in data/inputs/households/, 5 draws per start
    python scripts/stage4_households.py --draws 10      # more event draws
    python scripts/stage4_households.py --only young_saver,underfunded --quick
Writes results/stage4_households/<name>/ (tables per household) and results/stage4_households/summary_*.csv plus
a figure. Offline: reads the Stage 1 cache only. Each household uses the config.yaml backtest settings
(starts, 10-year windows, re-optimisation tree) except the number of draws.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.backtest import run as bt
from src.backtest.metrics import by_start, goal_table, paired_vs, path_scores, strategy_table
from src.data.config import load_config, results_dir
from stage4_report import BASE, COLORS, fmt, tasks_for

pd.set_option("display.width", 230, "display.max_columns", 40)
INPUTS = ROOT / "data" / "inputs"
# strategies selectable with --specs (default: the five in stage4_report.BASE)
SPECS = {
    "fixed": BASE[0], "glide": BASE[1], "sip": BASE[2], "sip_replan": BASE[3], "sp": BASE[4],
    "blend50": dict(kind="sp", name="SP: blended returns (50%)", prior_weight=0.5),
    "prior": dict(kind="sp", name="SP: prior-mean returns", prior_means=True),
    "equal": dict(kind="sp", name="SP: equal priorities", planning_priorities="equal"),
    # long-run return view with a larger reward for expected terminal wealth (the default 1e-3 makes the model indifferent to leftover money)
    "wealth05": dict(kind="sp", name="SP: long-run, wealth 0.05", prior_means=True, wealth_tiebreak=0.05),
    "wealth25": dict(kind="sp", name="SP: long-run, wealth 0.25", prior_means=True, wealth_tiebreak=0.25),
    # diagnostics for the final-wealth gap: a much larger wealth reward, and the high-priority CVaR limit switched off (cvar_limit 1 cannot bind)
    "wealth5": dict(kind="sp", name="SP: long-run, wealth 5", prior_means=True, wealth_tiebreak=5.0),
    "wealth50": dict(kind="sp", name="SP: long-run, wealth 50", prior_means=True, wealth_tiebreak=50.0),
    # goals first, then growth: a second solve maximises expected wealth while the goal objective stays within growth_tol of its best
    "growth2": dict(kind="sp", name="SP: goals first, then growth (2%)", prior_means=True, growth_tol=0.02),
    "nocvar": dict(kind="sp", name="SP: long-run, no CVaR limit", prior_means=True, cvar_limit=1.0),
    "wealth50_nocvar": dict(kind="sp", name="SP: long-run, wealth 50, no CVaR limit", prior_means=True, wealth_tiebreak=50.0, cvar_limit=1.0),
}


def describe(path: Path) -> str:
    first = path.read_text(encoding="utf-8").splitlines()[0]
    return first.lstrip("# ").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=5, help="event draws per start year (default 5)")
    ap.add_argument("--dir", default="households", help="folder under data/inputs holding the household files (default households; households_cashflow has loans, EPF/PPF and pay changes)")
    ap.add_argument("--only", help="comma-separated household names (file stems)")
    ap.add_argument("--specs", help=f"comma-separated strategies to run, from {sorted(SPECS)} (default fixed,glide,sip,sip_replan,sp)")
    ap.add_argument("--tag", help="write to results/stage4_households_<tag>/")
    ap.add_argument("--quick", action="store_true", help="2 starts, 2 draws: smoke test, writes to stage4_households_quick")
    args = ap.parse_args()
    cfg = load_config()
    b = cfg["backtest"]
    HOUSEHOLDS = INPUTS / args.dir
    names = sorted(p.stem for p in HOUSEHOLDS.glob("*.yaml"))
    if args.only:
        wanted = [x.strip() for x in args.only.split(",")]
        missing = [w for w in wanted if w not in names]
        if missing:
            raise SystemExit(f"unknown household(s): {missing}; available: {names}")
        names = wanted
    starts, draws = b["starts"], args.draws
    if args.quick:
        starts, draws = [starts[0], starts[-1]], 2
    specs = [SPECS[k.strip()] for k in args.specs.split(",")] if args.specs else BASE
    focus = next(s["name"] for s in specs if s["kind"] == "sp")        # the optimiser strategy the others are compared with
    out = results_dir(cfg) / ("stage4_households_quick" if args.quick else f"stage4_households_{args.tag}" if args.tag else "stage4_households" if args.dir == "households" else f"stage4_{args.dir}")
    out.mkdir(parents=True, exist_ok=True)

    from src.backtest.data import realised_paths
    from src.data.pipeline import build_dataset

    last_fy = int(realised_paths(build_dataset(cfg, allow_download=False)).index.max())
    t0 = time.time()
    print(f"{len(names)} households, starts {starts[0]}..{starts[-1]}, {b['years']}-year windows, {draws} draws, tree {b['branching']}")

    rows, goal_rows, hp_rows = [], [], []
    for name in names:
        t1 = time.time()
        path = HOUSEHOLDS / f"{name}.yaml"
        os.environ["GOALWISE_BACKTEST_CASE"] = str(path)     # read by every worker process at start-up
        outs = bt.run_many(tasks_for(specs, starts, draws, b["years"], last_fy), b["workers"])
        gl, pl = bt.collect(outs, name)
        st = strategy_table(gl, pl)
        gt = goal_table(gl)
        bs = by_start(gl, pl)
        pv = paired_vs(gl, focus, [s["name"] for s in specs if s["name"] != focus])
        d = out / name
        d.mkdir(exist_ok=True)
        st.to_csv(d / "strategy_table.csv", index=False)
        gt.to_csv(d / "goal_table.csv", index=False)
        bs.to_csv(d / "by_start.csv", index=False)
        pv.to_csv(d / "paired_vs_baselines.csv", index=False)
        gl.to_csv(d / "paths_goals_long.csv", index=False)
        pl.to_csv(d / "paths_long.csv", index=False)
        print(f"\n===== {name}: {describe(path)}  ({len(outs)} paths, {time.time() - t1:.0f} s; "
              f"optimiser failures {int(pl['failures'].sum())}, relaxed years {int(pl['relaxed'].sum())}) =====")
        print(fmt(st[["strategy", "score", "hp_all_funded", "weighted_shortfall", "cvar_weighted_shortfall", "terminal_real_median",
                      "terminal_real_p05", "turnover", "equity", "debt", "gold"]]))
        print("\nFunding success by goal:")
        print(fmt(gt.pivot(index="strategy", columns="goal", values="success_rate").reindex([s["name"] for s in specs]).reset_index()))
        print("\n" + focus + " vs the others (score difference on identical paths):")
        print(fmt(pv))
        for r in st.itertuples():
            rows.append(dict(household=name, strategy=r.strategy, score=r.score, hp_all_funded=r.hp_all_funded,
                             weighted_shortfall=r.weighted_shortfall, cvar_weighted_shortfall=r.cvar_weighted_shortfall,
                             terminal_real_median=r.terminal_real_median, equity=r.equity, turnover=r.turnover))
        for r in gt.itertuples():
            goal_rows.append(dict(household=name, strategy=r.strategy, goal=r.goal, type=r.type, priority=r.priority,
                                  success_rate=r.success_rate, mean_funded=r.mean_funded))
        for r in pv.itertuples():
            hp_rows.append(dict(household=name, versus=r.versus, mean_diff=r.mean_diff, se_across_starts=r.se_across_starts,
                                win_rate=r.win_rate, starts=r.starts))
        # carry the run forward even if a later household fails
        pd.DataFrame(rows).to_csv(out / "summary_strategies.csv", index=False)
        pd.DataFrame(goal_rows).to_csv(out / "summary_goals.csv", index=False)
        pd.DataFrame(hp_rows).to_csv(out / "summary_paired.csv", index=False)
    os.environ.pop("GOALWISE_BACKTEST_CASE", None)

    S = pd.DataFrame(rows)
    P = pd.DataFrame(hp_rows)
    strategies = [s["name"] for s in specs]
    print("\n\n===== Across households: priority-weighted funding score =====")
    score = S.pivot(index="household", columns="strategy", values="score")[strategies]
    print(score.to_string(float_format=lambda v: f"{v:,.3f}"))
    print("\n===== Across households: all high-priority goals fully funded (share of paths) =====")
    hpf = S.pivot(index="household", columns="strategy", values="hp_all_funded")[strategies]
    print(hpf.to_string(float_format=lambda v: f"{v:,.3f}"))
    print("\n===== Across households: " + focus + " minus other strategy (score; SE across start years) =====")
    for v in strategies:
        q = P[P["versus"] == v].set_index("household") if len(P) else P
        if len(q) == 0:
            continue
        print(f"-- vs {v}")
        print(q[["mean_diff", "se_across_starts", "win_rate"]].to_string(float_format=lambda x: f"{x:+,.3f}"))
    print("\n===== Rank of each strategy by score within each household (1 = best) =====")
    rank = score.rank(axis=1, ascending=False, method="min").astype(int)
    print(rank.to_string())
    print("\nMean rank:", ", ".join(f"{k} {v:.2f}" for k, v in rank.mean().items()))
    score.to_csv(out / "summary_score_matrix.csv")

    fig, ax = plt.subplots(1, 2, figsize=(15, 5))
    w = 0.8 / len(strategies)
    x = np.arange(len(score))
    for i, n in enumerate(strategies):
        ax[0].bar(x + (i - (len(strategies) - 1) / 2) * w, score[n], w, label=n, color=COLORS.get(n))
        ax[1].bar(x + (i - (len(strategies) - 1) / 2) * w, hpf[n], w, label=n, color=COLORS.get(n))
    for a, t in zip(ax, ["Priority-weighted funding score", "All high-priority goals fully funded"]):
        a.set_xticks(x); a.set_xticklabels([h.replace("_", "\n") for h in score.index], fontsize=8)
        a.set_ylim(0, 1.02); a.set_title(t)
    ax[0].legend(fontsize=7, loc="lower left")
    fig.tight_layout(); fig.savefig(out / "households_overview.png", dpi=140); plt.close(fig)
    print(f"\nWritten to {out} (total {time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

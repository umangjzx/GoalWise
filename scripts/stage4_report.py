"""Stage 4 report: baselines vs the rolling stochastic programme in out-of-sample backtests on real Indian data.

    python scripts/stage4_report.py            # full run (parallel; a few minutes)
    python scripts/stage4_report.py --quick    # 2 starts, 2 draws: smoke test
    python scripts/stage4_report.py --branching 6,5,4 --tag tree654 --skip-sens   # bigger re-optimisation tree, own folder
    python scripts/stage4_report.py --starts 2002,2003,2004,2005,2006 --tag proxyera --skip-sens --skip-stress   # earlier starts (returns come from proxies, not funds)
Writes tables and figures to results/stage4/. Offline: reads the Stage 1 cache only.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.backtest import run as bt
from src.backtest.metrics import by_start, goal_table, paired_vs, strategy_table
from src.data.config import load_config, results_dir

pd.set_option("display.width", 230, "display.max_columns", 40)

BASE = [
    dict(kind="fixed", name="Fixed 60/40"),
    dict(kind="glide", name="Age glide path"),
    dict(kind="sip", name="Per-goal SIP plans"),
    dict(kind="sip_replan", name="Per-goal SIP (annual re-plan)"),
    dict(kind="sp", name="Rolling SP"),
]
VARIANTS = [
    dict(kind="sp", name="SP: CVaR limit 0.00", cvar_limit=0.0),
    dict(kind="sp", name="SP: CVaR limit 0.05", cvar_limit=0.05),
    dict(kind="sp", name="SP: CVaR limit 0.50", cvar_limit=0.50),
    dict(kind="sp", name="SP: CVaR level 0.95", alpha=0.95),
    dict(kind="sp", name="SP: equal priorities", planning_priorities="equal"),
    dict(kind="sp", name="SP: single CPI", goal_specific=False),
    dict(kind="sp", name="SP: prior-mean returns", prior_means=True),
]
COLORS = {"Fixed 60/40": "#7f7f7f", "Age glide path": "#8c564b", "Per-goal SIP plans": "#9467bd", "Per-goal SIP (annual re-plan)": "#c5b0d5", "Rolling SP": "#1f77b4"}


def tasks_for(specs, starts, draws, years, last_fy):
    out = []
    for sp in specs:
        for s in starts:
            K = min(years, last_fy - s + 1)
            for d in range(draws):
                out.append(dict(spec=sp, start=int(s), draw=d, K=int(K)))
    return out


def fmt(df, nd=3):
    return df.to_string(index=False, float_format=lambda v: f"{v:,.{nd}f}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--branching", help="comma-separated tree used at every re-optimisation, e.g. 6,5,4 (default: config.yaml)")
    ap.add_argument("--tag", help="write to results/stage4_<tag>/ instead of results/stage4/")
    ap.add_argument("--skip-sens", action="store_true", help="skip the sensitivity variants (the slowest part)")
    ap.add_argument("--skip-stress", action="store_true", help="skip the two stress-test starts")
    ap.add_argument("--starts", help="comma-separated plan start years replacing config.yaml, e.g. 2002,2003 (before FY2008 the realised returns come from proxy series, not funds)")
    args = ap.parse_args()
    cfg = load_config()
    b = cfg["backtest"]
    out = results_dir(cfg) / ("stage4_quick" if args.quick else f"stage4_{args.tag}" if args.tag else "stage4")
    if args.branching:
        tree = [int(x) for x in args.branching.split(",")]
        for sp in BASE + VARIANTS:
            if sp["kind"] == "sp":
                sp["branching"] = tree
        b = dict(b, branching=tree)
    out.mkdir(parents=True, exist_ok=True)
    starts, draws, sens_draws = b["starts"], b["n_draws"], b["sens_draws"]
    if args.starts:
        starts = [int(x) for x in args.starts.split(",")]
    stress = [] if args.skip_stress else b["stress_starts"]
    if args.quick:
        starts, draws, sens_draws, stress = [starts[0], starts[-1]], 2, 1, stress[:1]
    from src.backtest.data import realised_paths
    from src.data.pipeline import build_dataset

    last_fy = int(realised_paths(build_dataset(cfg, allow_download=False)).index.max())
    t0 = time.time()
    print(f"Backtest: starts {starts[0]}..{starts[-1]}, {b['years']}-year windows, {draws} event draws, "
          f"data to FY{last_fy}; re-optimisation tree {b['branching']}")

    # ------------------------------------------------------------------ main comparison
    outs = bt.run_many(tasks_for(BASE, starts, draws, b["years"], last_fy), b["workers"])
    gl, pl = bt.collect(outs, "main")
    print(f"main: {len(outs)} paths in {time.time() - t0:.0f} s; optimiser failures: {int(pl['failures'].sum())}; years solved with relaxed postponement: {int(pl['relaxed'].sum())}")
    st = strategy_table(gl, pl)
    print("\n== Strategy comparison (all starts and draws) ==")
    print(fmt(st))
    gt = goal_table(gl)
    print("\n== Per-goal funding: success rate / mean funded / CVaR90 of shortfall ==")
    print(fmt(gt))
    bs = by_start(gl, pl)
    print("\n== Priority-weighted funding score by start year ==")
    piv = bs.pivot(index="start", columns="strategy", values="score")[[s["name"] for s in BASE]]
    print(piv.to_string(float_format=lambda v: f"{v:,.3f}"))
    pv = paired_vs(gl, "Rolling SP", [s["name"] for s in BASE if s["name"] != "Rolling SP"])
    print("\n== Rolling SP vs baselines on identical paths (score difference; SE across start years) ==")
    print(fmt(pv))
    st.to_csv(out / "strategy_table.csv", index=False)
    gt.to_csv(out / "goal_table.csv", index=False)
    bs.to_csv(out / "by_start.csv", index=False)
    pv.to_csv(out / "paired_vs_baselines.csv", index=False)
    gl.to_csv(out / "paths_goals_long.csv", index=False)
    pl.to_csv(out / "paths_long.csv", index=False)

    # ------------------------------------------------------------------ stress tests
    if stress:
        t1 = time.time()
        s_outs = bt.run_many(tasks_for(BASE, stress, draws, b["years"], last_fy), b["workers"])
        sgl, spl = bt.collect(s_outs, "stress")
        sst = by_start(sgl, spl)
        sgt = goal_table(sgl.assign(strategy=sgl["strategy"] + " @" + sgl["start"].astype(str)))
        print(f"\n== Stress tests: plans starting just before the 2008 crash (FY2007) and the 2020 crash (FY2019) ({time.time() - t1:.0f} s) ==")
        print(fmt(sst))
        sst.to_csv(out / "stress_by_start.csv", index=False)
        sgt.to_csv(out / "stress_goal_table.csv", index=False)
        sgl.to_csv(out / "stress_paths_goals_long.csv", index=False)
        spl.to_csv(out / "stress_paths_long.csv", index=False)

    # ------------------------------------------------------------------ sensitivities
    if not args.skip_sens:
        t2 = time.time()
        v_outs = bt.run_many(tasks_for(VARIANTS, starts, sens_draws, b["years"], last_fy), b["workers"])
        vgl, vpl = bt.collect(v_outs, "sens")
        ref = gl[(gl["strategy"] == "Rolling SP") & (gl["draw"] < sens_draws)]
        refp = pl[(pl["strategy"] == "Rolling SP") & (pl["draw"] < sens_draws)].assign(strategy="SP: default (reference)")
        ref = ref.assign(strategy="SP: default (reference)")
        sens = strategy_table(pd.concat([ref, vgl], ignore_index=True), pd.concat([refp, vpl], ignore_index=True))
        sgoal = goal_table(pd.concat([ref, vgl], ignore_index=True))
        print(f"\n== Sensitivity of the rolling SP ({time.time() - t2:.0f} s; {sens_draws} draws per start) ==")
        print(fmt(sens))
        print("\nFunding success by goal for each variant:")
        print(fmt(sgoal.pivot(index="strategy", columns="goal", values="success_rate").reset_index()))
        sens.to_csv(out / "sensitivity_table.csv", index=False)
        sgoal.to_csv(out / "sensitivity_goal_table.csv", index=False)

    # ------------------------------------------------------------------ figures
    names = [s["name"] for s in BASE]
    fig, ax = plt.subplots(1, 3, figsize=(19, 5))
    heat = gt.pivot(index="strategy", columns="goal", values="success_rate").loc[names]
    im = ax[0].imshow(heat.to_numpy(), vmin=0, vmax=1, cmap="Blues", aspect="auto")
    ax[0].set_xticks(range(heat.shape[1])); ax[0].set_xticklabels([c[:16] for c in heat.columns], rotation=30, ha="right")
    ax[0].set_yticks(range(len(names))); ax[0].set_yticklabels(names)
    for i in range(heat.shape[0]):
        for j in range(heat.shape[1]):
            ax[0].text(j, i, f"{heat.iloc[i, j]:.2f}", ha="center", va="center", color="k", fontsize=9)
    ax[0].set_title("Funding success rate (full funding, when needed)")
    data = [pl[pl["strategy"] == n]["terminal_real"] / 1e5 for n in names]
    bp = ax[1].boxplot(data, tick_labels=[n.replace(" ", "\n", 1).replace("(annual", "\n(annual") for n in names], patch_artist=True, showfliers=False)
    for patch, n in zip(bp["boxes"], names):
        patch.set_facecolor(COLORS[n])
    ax[1].set_title("Terminal wealth, start-year Rs lakh"); ax[1].set_ylabel("Rs lakh")
    for n in names:
        d = bs[bs["strategy"] == n]
        ax[2].plot(d["start"], d["score"], marker="o", label=n, color=COLORS[n])
    ax[2].set_title("Priority-weighted funding score by start year"); ax[2].set_ylim(0, 1.02); ax[2].legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out / "backtest_overview.png", dpi=140); plt.close(fig)

    if stress:
        fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
        for j, metric in enumerate(["score", "hp_all_funded"]):
            w = 0.16
            for i, n in enumerate(names):
                vals = [sst[(sst["strategy"] == n) & (sst["start"] == s)][metric].mean() for s in stress]
                ax[j].bar(np.arange(len(stress)) + (i - (len(names) - 1) / 2) * w, vals, w, label=n, color=COLORS[n])
            ax[j].set_xticks(range(len(stress))); ax[j].set_xticklabels([f"start FY{s}" for s in stress])
            ax[j].set_title({"score": "Weighted funding score", "hp_all_funded": "All high-priority goals fully funded"}[metric])
            ax[j].set_ylim(0, 1.02)
        ax[0].legend(fontsize=8)
        fig.tight_layout(); fig.savefig(out / "stress_tests.png", dpi=140); plt.close(fig)

    if not args.skip_sens:
        fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
        s2 = sens.set_index("strategy")
        ax[0].barh(s2.index, s2["score"], color="#4c78a8"); ax[0].set_xlim(s2["score"].min() - 0.05, 1.0); ax[0].invert_yaxis()
        ax[0].set_title("Weighted funding score")
        ax[1].barh(s2.index, s2["hp_all_funded"], color="#f58518"); ax[1].set_xlim(0, 1.02); ax[1].invert_yaxis()
        ax[1].set_title("All high-priority goals funded"); ax[1].set_yticklabels([])
        fig.tight_layout(); fig.savefig(out / "sensitivity.png", dpi=140); plt.close(fig)
    print(f"\nTables and figures written to {out} (total {time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


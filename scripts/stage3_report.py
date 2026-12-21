"""Stage 3 report: solve the multistage stochastic programme on a bootstrap scenario tree fitted to real data.

    python scripts/stage3_report.py
Offline (reads the Stage 1 cache). Writes tables and a figure to results/stage3/.
"""
from __future__ import annotations

import sys
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.data.config import load_config, resolve, results_dir
from src.data.lifetable import read_life_table
from src.data.pipeline import build_dataset
from src.model.goals import ASSETS
from src.model.io import load_case
from src.model.plan import optimise, value_of_stochastic_solution
from src.model.report import summary
from src.scenarios.bootstrap import BlockBootstrap
from src.scenarios.generators import BootstrapGenerator
from src.scenarios.joint import augment_debt_proxy, build_joint_monthly
from src.scenarios.tree import build_tree

COL = {"equity": "#1f77b4", "debt": "#2ca02c", "gold": "#d4a017"}
pd.set_option("display.width", 220, "display.max_columns", 40)


def f3(v):
    return f"{v:,.3f}"


def main() -> int:
    cfg = load_config()
    sc, mc = cfg["scenarios"], cfg["model"]
    out = results_dir(cfg) / "stage3"
    out.mkdir(parents=True, exist_ok=True)
    ds = build_dataset(cfg, allow_download=False)
    J = build_joint_monthly(ds, sc["inflation_series"], sc.get("train_start"),
                            subindex=sc.get("subindex_mode", "strict"), seed=sc["tree"]["seed"])
    if sc.get("augment_debt_noise"):
        J, _ = augment_debt_proxy(J, ds, seed=sc["regime"]["seed"])
    gen = BootstrapGenerator(BlockBootstrap.from_frame(J, sc["block_months"]))
    tree = build_tree(gen, mc["branching"], np.random.default_rng(mc["seed"]), match=True)
    life = read_life_table(resolve(cfg, cfg["lifetable"]["csv"]), "total", cfg["lifetable"]["max_age"])
    hh, goals, params = load_case(resolve(cfg, mc["case"]), life)
    kw = dict(time_limit=mc["time_limit"], mip_gap=mc["mip_gap"])
    print(f"Scenario tree: branching {mc['branching']} ({tree.n_nodes(tree.n_stages)} market leaves); "
          f"data {J.index.min():%Y-%m}..{J.index.max():%Y-%m}")
    print(f"Household: surplus {hh.surplus:,.0f}, step-up {hh.step_up:.0%}, existing wealth {sum(hh.initial_wealth):,.0f}; "
          f"{len(goals)} goals")
    if life.is_placeholder:
        print("WARNING: the life table is a synthetic placeholder - the retirement corpus is illustrative only")

    # ---------------------------------------------------------------- main solve
    t0 = time.time()
    sol = optimise(tree, goals, hh, params, **kw)
    S = summary(sol)
    z = S["size"]
    print(f"\n== Stochastic programme == status {sol.status}, objective {sol.objective:.4f}; {z['nodes']} nodes, "
          f"{z['variables']} variables, {z['constraints']} constraints, {z['binaries']} binaries, {z['seconds']} s")
    fs = S["first_stage"]
    print(f"\n== First-stage decision ==\nInvest now: {fs['invest_now']:,.0f} of {fs['surplus_available']:,.0f} available "
          f"(tax on rebalancing existing holdings: {fs['root_tax']:,.0f})")
    print("Overall asset split:", {k: f"{v:.1%}" for k, v in fs["asset_split"].items()})
    print(fs["by_goal"].to_string(float_format=lambda v: f"{v:,.2f}"))
    print("\n== Goal funding statistics ==")
    print(S["goals"].to_string(float_format=f3))
    print("\n== Which goal gives way first (worst 10% of scenarios) ==")
    print(S["give_way"].to_string(float_format=f3))
    if not S["postponement"].empty:
        print("\n== Postponement of flexible goals ==")
        print(S["postponement"].to_string(float_format=f3))
    print("\n== Wealth fan (rupees, after trading) ==")
    print(S["wealth_fan"].to_string(float_format=lambda v: f"{v:,.0f}"))
    fs["by_goal"].to_csv(out / "first_stage_by_goal.csv")
    S["goals"].to_csv(out / "goal_statistics.csv")
    S["give_way"].to_csv(out / "give_way_first.csv")
    S["postponement"].to_csv(out / "postponement.csv", index=False)
    S["wealth_fan"].to_csv(out / "wealth_fan.csv")

    # ---------------------------------------------------------------- VSS
    t1 = time.time()
    v = value_of_stochastic_solution(tree, goals, hh, params, sp=sol, **kw)
    gs_eev = summary(v.eev)["goals"]
    vss = pd.DataFrame({"RP (stochastic)": [v.sp.objective], "EEV": [v.eev.objective],
                        "EV model objective": [v.ev.objective], "VSS = RP - EEV": [v.vss], "VSS / RP": [v.vss_relative]})
    print(f"\n== Value of the stochastic solution ({time.time() - t1:.0f} s) ==")
    print(vss.to_string(index=False, float_format=lambda x: f"{x:,.5f}"))
    ev_split = v.ev.x[0].sum(0) / v.ev.x[0].sum()
    print("First-stage asset split  EV:", dict(zip(ASSETS, np.round(ev_split, 3))),
          " SP:", {k: round(x, 3) for k, x in fs["asset_split"].items()})
    cmp = pd.DataFrame({"p_fully_funded_SP": S["goals"]["p_fully_funded"], "p_fully_funded_EEV": gs_eev["p_fully_funded"],
                        "exp_shortfall_SP": S["goals"]["exp_shortfall_frac"], "exp_shortfall_EEV": gs_eev["exp_shortfall_frac"]})
    print(cmp.to_string(float_format=f3))
    vss.to_csv(out / "vss.csv", index=False)
    cmp.to_csv(out / "vss_goal_comparison.csv")

    # ---------------------------------------------------------------- CVaR-limit sweep
    rows = []
    for kappa in mc["cvar_sweep"]:
        s2 = sol if abs(kappa - params.default_cvar_limit) < 1e-12 else optimise(
            tree, goals, hh, replace(params, default_cvar_limit=kappa), **kw)
        g2 = summary(s2)
        sp_ = g2["first_stage"]["asset_split"]
        row = dict(cvar_limit=kappa, objective=s2.objective, equity=sp_["equity"], debt=sp_["debt"], gold=sp_["gold"],
                   invest_now=g2["first_stage"]["invest_now"], seconds=s2.seconds)
        for name, r in g2["goals"].iterrows():
            row[f"P_full[{name}]"] = r["p_fully_funded"]
        rows.append(row)
    sweep = pd.DataFrame(rows)
    print("\n== Sensitivity to the CVaR limit on high-priority goals ==")
    print(sweep.to_string(index=False, float_format=f3))
    sweep.to_csv(out / "cvar_sweep.csv", index=False)

    # ---------------------------------------------------------------- binary vs relaxed postponement
    rel = optimise(tree, goals, hh, replace(params, binary_postponement=False), **kw)
    print(f"\nPostponement: binaries objective {sol.objective:.4f} ({sol.seconds:.1f} s) | "
          f"LP relaxation (payment in instalments) {rel.objective:.4f} ({rel.seconds:.1f} s)")

    # ---------------------------------------------------------------- figure
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.4))
    g = S["goals"]
    ax[0].barh(g.index, g["p_fully_funded"], color="#4c78a8")
    ax[0].set_xlim(0, 1); ax[0].set_title("Probability fully funded"); ax[0].invert_yaxis()
    hold = fs["holdings_by_goal"]
    bottom = np.zeros(len(hold))
    for a in ASSETS:
        ax[1].bar(range(len(hold)), hold[a], bottom=bottom, color=COL[a], label=a)
        bottom += hold[a].to_numpy()
    ax[1].set_xticks(range(len(hold)))
    ax[1].set_xticklabels([n[:14] for n in hold.index], rotation=30, ha="right")
    ax[1].set_title("Wealth allocated today (Rs)"); ax[1].legend()
    wf = S["wealth_fan"]
    ax[2].fill_between(wf.index, wf["q05"], wf["q95"], alpha=0.2)
    ax[2].fill_between(wf.index, wf["q25"], wf["q75"], alpha=0.35)
    ax[2].plot(wf.index, wf["q50"], color="k")
    ax[2].set_title("Total wealth: 5-95% and 25-75% bands"); ax[2].set_xlabel("year")
    fig.tight_layout(); fig.savefig(out / "stage3_overview.png", dpi=140); plt.close(fig)
    print(f"\nTables and figure written to {out} (total {time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

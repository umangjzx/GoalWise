"""Stage 2 report: fit the generators, validate scenarios against history, build and check scenario trees.

    python scripts/stage2_report.py
Reads the Stage 1 cache (offline). Writes tables and figures to results/stage2/.
"""
from __future__ import annotations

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

from src.data.config import load_config, results_dir
from src.data.pipeline import build_dataset
from src.scenarios.arbitrage import check_tree, repair_tree
from src.scenarios.bootstrap import BlockBootstrap, mean_shift, rolling_annual
from src.scenarios.diagnostics import compare_moments, corr_distance, tree_marginals, tree_moment_report
from src.scenarios.generators import BootstrapGenerator, RegimeGenerator
from src.scenarios.joint import augment_debt_proxy, build_joint_monthly
from src.scenarios.regime import fit_regime_model
from src.scenarios.tree import build_tree

COL = {"equity": "#1f77b4", "debt": "#2ca02c", "gold": "#d4a017"}
pd.set_option("display.width", 220, "display.max_columns", 40)


def ann(x):
    return np.expm1(12 * np.log1p(x))


def main() -> int:
    cfg = load_config()
    sc = cfg["scenarios"]
    out = results_dir(cfg) / "stage2"
    out.mkdir(parents=True, exist_ok=True)
    ds = build_dataset(cfg, allow_download=False)
    J_raw = build_joint_monthly(ds, sc["inflation_series"], sc.get("train_start"),
                              subindex=sc.get("subindex_mode", "strict"), seed=sc["tree"]["seed"])
    names = list(J_raw.columns)
    debt_proxy = ds.source["debt"].reindex(J_raw.index).eq("proxy").astype(float).to_numpy()
    J = J_raw
    if sc.get("augment_debt_noise"):
        J, noise_sd = augment_debt_proxy(J_raw, ds, seed=sc["regime"]["seed"])
        print(f"Debt proxy volatility restored: noise sd {noise_sd:.4f} added to {int(debt_proxy.sum())} proxy-era months")
    if sc.get("target_annual_mean"):
        J = mean_shift(J, sc["target_annual_mean"])
        print("Imposed annual mean targets:", sc["target_annual_mean"])
    print(f"Joint monthly sample: {J.index.min().date()} .. {J.index.max().date()}  ({len(J)} months), series: {names}")
    rng = np.random.default_rng(sc["tree"]["seed"])

    # ---------------------------------------------------------------- regime model selection (raw vs noise-augmented data)
    rows = []
    models = {}
    for label, data in (("raw", J_raw), ("augmented", augment_debt_proxy(J_raw, ds, seed=sc["regime"]["seed"])[0])):
        for K in (1, 2, 3):
            t0 = time.time()
            m = fit_regime_model(data.to_numpy(), names, K, n_init=sc["regime"]["n_init"], seed=sc["regime"]["seed"])
            models[(label, K)] = m
            corr_proxy = max((abs(np.corrcoef(m.gamma[:, k], debt_proxy)[0, 1]) if K > 1 else 0.0) for k in range(K))
            rows.append(dict(data=label, K=K, loglik=m.loglik, n_params=m.n_params, AIC=m.aic, BIC=m.bic,
                             durations=np.round(m.expected_duration(), 1).tolist(), stationary=np.round(m.stationary(), 3).tolist(),
                             max_abs_corr_state_vs_debt_proxy_era=corr_proxy, fit_seconds=round(time.time() - t0, 1)))
    sel = pd.DataFrame(rows)
    sel.to_csv(out / "regime_model_selection.csv", index=False)
    print("\n== Regime model selection ==\n", sel.to_string(index=False))

    # the model used downstream is fitted on J (augmented and/or mean-shifted per config)
    reg = fit_regime_model(J.to_numpy(), names, sc["regime"]["n_states"], n_init=sc["regime"]["n_init"], seed=sc["regime"]["seed"])
    hp = []
    for k in range(reg.K):
        r = {"state": k, "stationary_share": reg.stationary()[k], "expected_months": reg.expected_duration()[k]}
        for i, n in enumerate(names):
            r[f"{n}_ann_mean"] = ann(reg.means[k, i])
            r[f"{n}_ann_vol"] = np.sqrt(reg.covs[k, i, i] * 12)
        hp.append(r)
    hp = pd.DataFrame(hp)
    hp.to_csv(out / "regime_parameters.csv", index=False)
    pd.DataFrame(reg.A, columns=[f"to_{k}" for k in range(reg.K)]).to_csv(out / "regime_transition.csv", index=False)
    print("\n== Regime parameters (annualised) ==\n", hp.round(3).to_string(index=False))
    print("transition matrix (monthly):\n", reg.A.round(3), "\nlast filtered state:", reg.last_state, reg.filtered_last.round(3))

    # ---------------------------------------------------------------- scenarios vs history
    boot = BlockBootstrap.from_frame(J, sc["block_months"])   # J already carries any mean targets
    gb = BootstrapGenerator(boot)
    gr = RegimeGenerator(reg)
    n = sc["n_sim"]
    sim_b = pd.DataFrame(boot.simulate_annual(n, 1, rng)[:, 0, :], columns=names)
    sim_r = pd.DataFrame(reg.simulate_annual(n, 1, rng)[:, 0, :], columns=names)
    hist = rolling_annual(J)
    fund_era = rolling_annual(J.loc[ds.source["debt"].reindex(J.index).eq("fund")])
    tab = compare_moments({"bootstrap": sim_b, "regime": sim_r, "historical_fund_era_only": fund_era}, hist)
    tab.to_csv(out / "annual_moments_comparison.csv")
    print("\n== Annual moments: historical (overlapping 12-month windows) vs simulated ==")
    print(tab.round(3).to_string())
    ch = pd.DataFrame({"bootstrap": [corr_distance(sim_b, hist)], "regime": [corr_distance(sim_r, hist)]},
                      index=["max |corr diff| vs history"])
    print("\n", ch.round(3).to_string())
    ch.to_csv(out / "corr_distance.csv")
    for nm, d in (("historical", hist), ("bootstrap", sim_b), ("regime", sim_r)):
        d.corr().to_csv(out / f"corr_{nm}.csv")

    # ---------------------------------------------------------------- trees
    br = sc["tree"]["branching"]
    primary = "-".join(map(str, br))
    plans = [br] + [list(p) for p in sc["tree"].get("compare_branching", [])]
    results, arb_rows, mom_rows, repair_stats = {}, [], [], []
    for plan in plans:
        label = "-".join(map(str, plan))
        for gname, g in (("bootstrap", gb), ("regime", gr)):
            for variant in ("unmatched", "matched", "matched+repaired"):
                tree = build_tree(g, plan, np.random.default_rng(sc["tree"]["seed"]), match=variant != "unmatched")
                if variant.endswith("repaired"):
                    tree, rs = repair_tree(tree)
                    rs.insert(0, "generator", gname); rs.insert(0, "plan", label)
                    repair_stats.append(rs)
                if label == primary:
                    results[(gname, variant)] = tree
                a = check_tree(tree)
                a.insert(0, "variant", variant); a.insert(0, "generator", gname); a.insert(0, "plan", label)
                arb_rows.append(a)
                m = tree_moment_report(tree, g)
                m.insert(0, "variant", variant); m.insert(0, "generator", gname); m.insert(0, "plan", label)
                mom_rows.append(m)
    arb = pd.concat(arb_rows, ignore_index=True)
    mom = pd.concat(mom_rows, ignore_index=True)
    arb.to_csv(out / "tree_arbitrage_check.csv", index=False)
    mom.to_csv(out / "tree_moment_errors.csv", index=False)
    if repair_stats:
        pd.concat(repair_stats).to_csv(out / "tree_repair_stats.csv", index=False)
    first = results[("bootstrap", "matched")]
    first.summary().to_csv(out / "tree_structure.csv", index=False)
    print(f"\n== Tree structure (branching {br}) ==\n", first.summary().to_string(index=False),
          f"\nleaves: {first.n_nodes(first.n_stages)}")
    print("\n== Arbitrage check per stage (nodes with >=2 children) ==")
    print(arb.drop(columns=["skipped"]).round(3).to_string(index=False))
    print("\n== Conditional moment errors per stage ==")
    print(mom.round(4).to_string(index=False))

    # effect of repair on the first-stage distribution (what Stage 3 will act on)
    shift = []
    for gname in ("bootstrap", "regime"):
        a, b = results[(gname, "matched")], results[(gname, "matched+repaired")]
        for t in range(1, a.n_stages + 1):
            if a.branching[t - 1] >= 2:
                wa = a.node_prob(t) @ a.values[t]
                wb = b.node_prob(t) @ b.values[t]
                shift.append({"generator": gname, "stage": t, **{n_: float(wb[i] - wa[i]) for i, n_ in enumerate(names)}})
    shift = pd.DataFrame(shift)
    shift.to_csv(out / "repair_mean_shift.csv", index=False)
    print("\n== Mean shift caused by arbitrage repair (repaired - matched, annual rate) ==\n", shift.round(4).to_string(index=False))
    mn = min((1 + t.values[s][:, :3]).min() for t in results.values() for s in range(1, t.n_stages + 1))
    print(f"\nlowest gross asset return in any tree node: {mn:.3f}")

    # ---------------------------------------------------------------- figures
    # 1: equity annual return distribution
    fig, axes = plt.subplots(1, 3, figsize=(14, 3.8))
    for ax, c in zip(axes, ["equity", "gold", "debt"]):
        bins = np.linspace(min(hist[c].min(), sim_b[c].quantile(.001)), max(hist[c].max(), sim_b[c].quantile(.999)), 40)
        ax.hist(hist[c], bins, density=True, alpha=0.35, color="k", label="history (overlapping 12m)")
        ax.hist(sim_b[c], bins, density=True, histtype="step", lw=1.6, color="#1f77b4", label="bootstrap")
        ax.hist(sim_r[c], bins, density=True, histtype="step", lw=1.6, color="#d62728", label="regime")
        ax.set_title(f"{c}: annual return"); ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(out / "fig1_annual_distributions.png", dpi=160); plt.close(fig)

    # 2: regimes over history
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    cum = (1 + J["equity"]).cumprod() * 100
    a1.plot(cum.index, cum, color=COL["equity"]); a1.set_yscale("log"); a1.set_ylabel("equity, growth of 100")
    stress = reg.gamma[:, 1] if reg.K > 1 else np.zeros(len(J))
    a1.fill_between(J.index, 0, 1, where=stress > 0.5, transform=a1.get_xaxis_transform(), color="#d62728", alpha=0.18, label="stress regime (P>0.5)")
    a1.legend(); a1.set_title("Two-regime model: smoothed regime probabilities")
    a2.plot(J.index, stress, color="#d62728"); a2.set_ylabel("P(stress)"); a2.set_ylim(0, 1)
    fig.tight_layout(); fig.savefig(out / "fig2_regimes.png", dpi=160); plt.close(fig)

    # 3: fan charts
    H, P = 15, 5000
    fb = boot.simulate_annual(P, H, rng); fr = reg.simulate_annual(P, H, rng)
    fig, axes = plt.subplots(1, 3, figsize=(14, 3.8))
    for i, c in enumerate(["equity", "debt", "gold"]):
        for sim, color, lab in ((fb, "#1f77b4", "bootstrap"), (fr, "#d62728", "regime")):
            w = 100 * np.cumprod(1 + sim[:, :, i], axis=1)
            lo, md, hi = np.percentile(w, [5, 50, 95], axis=0)
            x = np.arange(1, H + 1)
            axes[i].fill_between(x, lo, hi, color=color, alpha=0.18); axes[i].plot(x, md, color=color, label=lab)
        axes[i].set_yscale("log"); axes[i].set_title(f"{c}: growth of 100 (5/50/95%)"); axes[i].set_xlabel("years"); axes[i].legend(fontsize=7)
    fig.tight_layout(); fig.savefig(out / "fig3_fan_charts.png", dpi=160); plt.close(fig)

    # 4: correlation heatmaps
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ax, (nm, d) in zip(axes, (("history", hist), ("bootstrap", sim_b), ("regime", sim_r))):
        cm = d.corr().to_numpy()
        im = ax.imshow(cm, cmap="RdBu_r", vmin=-1, vmax=1)
        ax.set_xticks(range(len(names))); ax.set_yticks(range(len(names)))
        ax.set_xticklabels(names, rotation=45, ha="right", fontsize=8); ax.set_yticklabels(names, fontsize=8)
        for i in range(len(names)):
            for j in range(len(names)):
                ax.text(j, i, f"{cm[i, j]:.2f}", ha="center", va="center", fontsize=8)
        ax.set_title(f"{nm}: annual correlation")
    fig.tight_layout(); fig.savefig(out / "fig4_correlations.png", dpi=160); plt.close(fig)

    # 5: tree quality by stage
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4))
    sub = arb[(arb["generator"] == "bootstrap") & (~arb["skipped"]) & (arb["plan"] == primary)]
    xs = np.arange(len(sub["stage"].unique())); w = 0.27
    for k, v in enumerate(["unmatched", "matched", "matched+repaired"]):
        s = sub[sub["variant"] == v]
        a1.bar(xs + (k - 1) * w, s["share"] * 100, w, label=v)
    a1.set_xticks(xs); a1.set_xticklabels([f"stage {s}\n({b} children)" for s, b in sub[sub['variant'] == 'matched'][['stage', 'branching']].to_numpy()])
    a1.set_ylabel("% of nodes with an arbitrage"); a1.set_title("Arbitrage by stage (bootstrap tree)"); a1.legend(fontsize=8)
    mm = mom[(mom["generator"] == "bootstrap") & (mom["plan"] == primary)]
    for v, mk in (("unmatched", "o"), ("matched", "s"), ("matched+repaired", "^")):
        s = mm[mm["variant"] == v]
        a2.plot(s["stage"], s["mean_cov_err"] * 100, marker=mk, label=v)
    a2.set_ylabel("relative covariance error, % (mean over nodes)"); a2.set_xlabel("stage"); a2.set_title("Conditional covariance error"); a2.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out / "fig5_tree_quality.png", dpi=160); plt.close(fig)

    tree_marginals(first).to_csv(out / "tree_marginals_bootstrap_matched.csv", index=False)
    print(f"\nOutputs written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

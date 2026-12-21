"""Stage 1 report: build the dataset, write processed tables, summary CSVs and figures.

    python scripts/stage1_report.py             # use cached data (download only what is missing)
    python scripts/stage1_report.py --refresh   # re-download everything
    python scripts/stage1_report.py --offline   # never touch the network
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.data.config import load_config, processed_dir, results_dir
from src.data.pipeline import ASSETS, Dataset, build_dataset
from src.data.validate import summary_stats

COLORS = {"equity": "#1f77b4", "debt": "#2ca02c", "gold": "#d4a017", "general": "#444444",
          "education": "#9467bd", "health": "#d62728", "housing": "#8c564b"}


def growth(ret: pd.Series) -> pd.Series:
    return 100.0 * (1.0 + ret.dropna()).cumprod()


def fig_growth(ds: Dataset, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 5))
    for a in ASSETS:
        g = growth(ds.monthly_returns[a])
        ax.plot(g.index, g, label=a, color=COLORS[a])
        proxy_end = ds.source[a].eq("proxy")
        if proxy_end.any():
            last_proxy = proxy_end[proxy_end].index.max()
            ax.axvline(last_proxy, color=COLORS[a], ls=":", lw=0.8)
    if "general" in ds.cpi_monthly:
        c = ds.cpi_monthly["general"].dropna()
        c = c[c.index >= ds.monthly_returns.index.min()]
        ax.plot(c.index, 100 * c / c.iloc[0], label="CPI (general)", color=COLORS["general"], ls="--")
    ax.set_yscale("log")
    ax.set_title("Growth of 100 (spliced fund + proxy history; dotted line = fund inception)")
    ax.set_ylabel("index, log scale")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    plt.close(fig)


def fig_splice(ds: Dataset, out: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(14, 4))
    for ax, a in zip(axes, ASSETS):
        if a not in ds.proxy_returns:
            ax.text(0.5, 0.5, f"{a}: no proxy available", ha="center", va="center", transform=ax.transAxes)
            ax.set_title(a)
            continue
        both = pd.concat([ds.fund_returns[a], ds.proxy_returns[a]], axis=1, join="inner", keys=["fund", "proxy"]).dropna()
        ax.plot(both.index, growth(both["fund"]), label="fund", color=COLORS[a])
        ax.plot(both.index, growth(both["proxy"]), label="proxy", color="k", ls="--", lw=1)
        rep = ds.splice_reports.get(a)
        if rep:
            ax.set_title(f"{a}: corr {rep.corr:.2f}, TE {rep.tracking_error_ann:.1%}/yr", fontsize=10)
        ax.set_yscale("log")
        ax.legend()
    fig.suptitle("Proxy vs fund on their overlap (monthly returns, rebased to 100)")
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    plt.close(fig)


def fig_annual(ds: Dataset, out: Path) -> None:
    df = ds.fy_returns.copy()
    infl = ds.fy_inflation["general"] if "general" in ds.fy_inflation else None
    fig, ax = plt.subplots(figsize=(12, 5))
    width = 0.27
    x = np.arange(len(df))
    for i, a in enumerate(ASSETS):
        ax.bar(x + (i - 1) * width, df[a] * 100, width, label=a, color=COLORS[a])
    if infl is not None:
        v = infl.reindex(df.index) * 100
        ax.plot(x, v, color="k", marker="o", ms=3, lw=1, label="CPI general")
    ax.axhline(0, color="k", lw=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{i}" for i in df.index], rotation=90, fontsize=8)
    ax.set_ylabel("% per financial year (Apr-Mar), labelled by start year")
    ax.set_title("Annual returns by asset and general inflation")
    ax.legend(ncol=4)
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    plt.close(fig)


def fig_corr(corr: pd.DataFrame, title: str, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(corr.to_numpy(), cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)))
    ax.set_yticks(range(len(corr)))
    ax.set_xticklabels(corr.columns, rotation=45, ha="right")
    ax.set_yticklabels(corr.index)
    for i in range(len(corr)):
        for j in range(len(corr)):
            ax.text(j, i, f"{corr.iloc[i, j]:.2f}", ha="center", va="center", fontsize=8)
    ax.set_title(title, fontsize=10)
    fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    plt.close(fig)


def fig_inflation(ds: Dataset, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for c in ds.fy_inflation.columns:
        ax.plot(ds.fy_inflation.index, ds.fy_inflation[c] * 100, marker="o", ms=3, label=c, color=COLORS.get(c))
    ax.set_ylabel("% (March to March)")
    ax.set_title("CPI inflation by financial year (start year)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true", help="re-download all data")
    ap.add_argument("--offline", action="store_true", help="never use the network (cache only)")
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    cfg = load_config(args.config)
    ds = build_dataset(cfg, refresh=args.refresh, allow_download=not args.offline)
    out = results_dir(cfg) / "stage1"
    out.mkdir(parents=True, exist_ok=True)
    proc = processed_dir(cfg)
    proc.mkdir(parents=True, exist_ok=True)

    # processed tables (what later stages read)
    ds.monthly_returns.to_parquet(proc / "monthly_returns.parquet")
    ds.source.to_parquet(proc / "monthly_source.parquet")
    ds.cpi_monthly.to_parquet(proc / "cpi_monthly.parquet")
    ds.fy_returns.to_parquet(proc / "fy_returns.parquet")
    ds.fy_inflation.to_parquet(proc / "fy_inflation.parquet")

    # tables
    pd.DataFrame(ds.fund_info).T.to_csv(out / "fund_info.csv")
    pd.concat([r.to_frame() for r in ds.validation]).to_csv(out / "validation.csv", index=False)
    if ds.splice_reports:
        pd.DataFrame([r.as_dict() for r in ds.splice_reports.values()]).to_csv(out / "splice_reports.csv", index=False)

    m = ds.monthly_returns
    sm = summary_stats(m)
    sm["ann_mean"] = sm["mean"] * 12
    sm["ann_vol"] = sm["std"] * np.sqrt(12)
    sm.to_csv(out / "summary_monthly.csv")
    fund_sm = summary_stats(ds.fund_returns)
    fund_sm["ann_mean"] = fund_sm["mean"] * 12
    fund_sm["ann_vol"] = fund_sm["std"] * np.sqrt(12)
    fund_sm.to_csv(out / "summary_monthly_fund_only.csv")

    fy = ds.fy_returns.join(ds.fy_inflation.add_prefix("infl_"), how="left")
    fy.to_csv(out / "fy_table.csv")
    summary_stats(fy).to_csv(out / "summary_fy.csv")
    corr_fy = fy.dropna().corr()
    corr_fy.to_csv(out / "corr_fy.csv")
    corr_m = m.dropna().corr()
    corr_m.to_csv(out / "corr_monthly.csv")

    # figures
    fig_growth(ds, out / "fig1_growth.png")
    fig_splice(ds, out / "fig2_splice_check.png")
    fig_annual(ds, out / "fig3_annual_returns.png")
    fig_corr(corr_fy, f"Correlation, annual returns & inflation (n={len(fy.dropna())})", out / "fig4_corr_fy.png")
    fig_corr(corr_m, "Correlation, monthly returns", out / "fig4b_corr_monthly.png")
    if not ds.fy_inflation.empty:
        fig_inflation(ds, out / "fig5_inflation.png")

    # console summary
    pd.set_option("display.width", 200, "display.max_columns", 30)
    print("\n== Funds ==");  print(pd.DataFrame(ds.fund_info).T)
    print("\n== Monthly sample ==")
    print(f"spliced: {m.index.min().date()} .. {m.index.max().date()}  ({len(m)} months)")
    for a in ASSETS:
        src = ds.source[a]
        print(f"  {a:7s} first month {m[a].first_valid_index().date()}  proxy months {int((src == 'proxy').sum())}  fund months {int((src == 'fund').sum())}")
    print("\n== Splice reports ==")
    print(pd.DataFrame([r.as_dict() for r in ds.splice_reports.values()]).round(4) if ds.splice_reports else "none")
    if ds.debt_calibration:
        print("debt proxy calibration:", {k: round(v, 4) for k, v in ds.debt_calibration.items()})
    print("\n== Validation ==")
    for r in ds.validation:
        for i in r.issues:
            print(f"  [{i.level:5s}] {r.name}: {i.check}: {i.message}")
    print("\n== Warnings ==")
    for w in ds.warnings:
        print("  -", w)
    print("\n== Financial-year table (head/tail) ==")
    print(fy.round(3).head(3)); print(fy.round(3).tail(3))
    print(f"\nFY sample: {fy.index.min()}..{fy.index.max()} ({len(fy)} years)")
    print(f"\nOutputs written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Generate notebooks/01_data_exploration.ipynb (unexecuted; run it in Jupyter)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CELLS: list[tuple[str, str]] = [
    ("md", "# Stage 1 - data exploration\n\nLoads the cached data through `build_dataset` (offline) and reproduces the tables and figures in `results/stage1/`. Run `python scripts/stage1_report.py` first to populate the cache."),
    ("code", "import sys, pathlib\nROOT = pathlib.Path.cwd().parent if pathlib.Path.cwd().name == 'notebooks' else pathlib.Path.cwd()\nsys.path.insert(0, str(ROOT))\n\nimport numpy as np, pandas as pd, matplotlib.pyplot as plt\nfrom src.data.config import load_config\nfrom src.data.pipeline import build_dataset\nfrom src.data.validate import summary_stats\n\ncfg = load_config(ROOT / 'config.yaml')\nds = build_dataset(cfg, allow_download=False)\nprint(*ds.warnings, sep='\\n')"),
    ("md", "## 1. Funds and validation"),
    ("code", "pd.DataFrame(ds.fund_info).T"),
    ("code", "pd.concat([r.to_frame() for r in ds.validation]).reset_index(drop=True)"),
    ("md", "## 2. Proxy vs fund on the overlap\n\nA proxy is only used before the fund exists, so its quality on the overlap tells us how much to trust the pre-inception history. Debt uses a carry-only model unless a 10-year yield CSV is supplied."),
    ("code", "pd.DataFrame([r.as_dict() for r in ds.splice_reports.values()]).round(4)"),
    ("code", "print(ds.debt_calibration)\nds.source.apply(lambda s: s.value_counts()).T"),
    ("md", "## 3. Summary statistics\n\nMonthly returns (spliced fund + proxy), then financial-year (Apr-Mar) returns and inflation. Years are labelled by their start year."),
    ("code", "sm = summary_stats(ds.monthly_returns)\nsm['ann_mean'] = sm['mean'] * 12\nsm['ann_vol'] = sm['std'] * np.sqrt(12)\nsm.round(4)"),
    ("code", "fy = ds.fy_returns.join(ds.fy_inflation.add_prefix('infl_'), how='left')\nsummary_stats(fy).round(4)"),
    ("md", "## 4. Correlations"),
    ("code", "print('Annual (FY) returns and general inflation, n =', len(fy.dropna()))\nfy.dropna().corr().round(2)"),
    ("code", "print('Monthly returns')\nds.monthly_returns.dropna().corr().round(2)"),
    ("code", "# Stress-period correlations: FY2008 (global financial crisis) and FY2019 (Covid) are single points,\n# so look at the equity/debt/gold months around them instead\nds.monthly_returns.loc['2008-09':'2009-03'].round(3)"),
    ("md", "## 5. Plots"),
    ("code", "def growth(r): return 100 * (1 + r.dropna()).cumprod()\nfig, ax = plt.subplots(figsize=(9, 5))\nfor a in ds.monthly_returns:\n    g = growth(ds.monthly_returns[a]); ax.plot(g.index, g, label=a)\nax.set_yscale('log'); ax.legend(); ax.set_title('Growth of 100'); plt.show()"),
    ("code", "ax = (ds.fy_returns * 100).plot.bar(figsize=(12, 4), width=0.8)\n(ds.fy_inflation['general'].reindex(ds.fy_returns.index) * 100).plot(ax=ax, color='k', marker='o', label='CPI general')\nax.set_ylabel('% per FY'); ax.legend(); plt.show()"),
    ("code", "ds.fy_inflation.mul(100).round(2).plot(figsize=(10, 4), marker='o'); plt.ylabel('% (Mar-Mar)'); plt.show()"),
]


def main() -> None:
    cells = []
    for kind, src in CELLS:
        cell = {"cell_type": "markdown" if kind == "md" else "code", "metadata": {}, "source": src.splitlines(keepends=True)}
        if kind == "code":
            cell.update({"execution_count": None, "outputs": []})
        cells.append(cell)
    nb = {
        "cells": cells,
        "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    out = ROOT / "notebooks" / "01_data_exploration.ipynb"
    out.write_text(json.dumps(nb, indent=1), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

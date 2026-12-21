"""How good is the debt proxy? Check it against the real 10-year G-sec yield, which FRED publishes from Dec 2011.

The estimation sample uses a *carry-only* proxy on the overnight call-money rate before the debt fund exists (the config
says no free source gives the 10-year G-sec yield before 2011, and the RBI series must be downloaded by hand). FRED does have
the yield from Dec 2011, so the two proxies can be compared on the months where both exist and the real fund is the judge:

    fund ~ carry * y[t-1]/12 - duration * dy          (G-sec yield model, needs the yield)
    fund ~ carry * overnight[t-1]/12                  (carry-only, what the long sample uses before 2006)

It reports how much of the fund's monthly return each explains, their average levels and volatility, and writes the FRED yield
beside the other proxy inputs as data/raw/proxies/india_10y_yield_FRED_2011plus.csv. That file is deliberately NOT the file the
pipeline reads (india_10y_yield.csv): it starts in 2011, and using it alone would drop the 2000-2011 debt history.

    python scripts/check_debt_proxy.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data import proxies as px                      # noqa: E402
from src.data.config import load_config                 # noqa: E402
from src.data.pipeline import build_dataset             # noqa: E402
from src.data.annualise import to_month_end            # noqa: E402

OUT = ROOT / "data" / "raw" / "proxies" / "india_10y_yield_FRED_2011plus.csv"


def main() -> int:
    cfg = load_config()
    ds = build_dataset(cfg, allow_download=False)
    fund = ds.fund_returns["debt"].dropna()
    y10 = to_month_end(px.fetch_fred("INDIRLTLT01STM"))                      # % a year, monthly
    overnight = to_month_end(px.fetch_fred(cfg["proxies"]["debt"]["short_rate"]["id"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": y10.index.strftime("%Y-%m-%d"), "value": y10.to_numpy()}).to_csv(OUT, index=False)

    window = fund.index.intersection(y10.index).intersection(overnight.index)
    fund, y10, overnight = fund.loc[window], y10, overnight
    gsec = px.calibrate_debt_proxy(fund, y10, use_duration=True)
    carry = px.calibrate_debt_proxy(fund, overnight, use_duration=False)
    g_ret = px.debt_proxy_returns(y10, gsec["duration"], gsec["carry"]).reindex(window)
    c_ret = px.debt_proxy_returns(overnight, 0.0, carry["carry"]).reindex(window)

    def row(name, r):
        d = pd.concat([fund, r], axis=1, join="inner").dropna()
        return (f"{name:<28} mean {d.iloc[:, 1].mean() * 12 * 100:5.2f}%/yr  vol {d.iloc[:, 1].std() * np.sqrt(12) * 100:4.2f}%/yr  "
                f"corr with fund {d.corr().iloc[0, 1]:5.2f}")

    print(f"Overlap: {window.min():%Y-%m} to {window.max():%Y-%m} ({len(window)} months)")
    print(row("Real debt fund (ICICI ST)", fund))
    print(row("G-sec yield model", g_ret))
    print(row("Carry-only (overnight rate)", c_ret))
    print(f"\nG-sec model:  duration {gsec['duration']:.2f}  carry {gsec['carry']:.2f}  R2 {gsec['r2']:.2f}")
    print(f"Carry-only:   carry {carry['carry']:.2f}  R2 {carry['r2']:.2f}   (carry-only has no price-move term, so a low R2 is expected)")
    print(f"\nWrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

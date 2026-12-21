"""Long-history proxy series used only to extend estimation data back before a fund existed.

* equity: BSE Sensex price index (+ assumed dividend yield)
* gold:   COMEX gold futures (USD/oz) x USD/INR  (ignores Indian import duty / local premium)
* debt:   monthly 10-year G-sec yield -> carry + duration model calibrated on the fund overlap

Every proxy is validated against the real fund on the overlap (see ``annualise.splice_returns``).
Downloads are cached as Parquet; ``allow_download=False`` makes a missing cache an error.
"""
from __future__ import annotations

import io
import logging
import os
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

from .annualise import to_month_end

log = logging.getLogger(__name__)

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}"
FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"


class ProxyUnavailable(RuntimeError):
    """A proxy series could not be obtained; the message says how to supply it manually."""


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")


def _to_month_end_index(s: pd.Series) -> pd.Series:
    out = s.copy()
    out.index = pd.DatetimeIndex(out.index).tz_localize(None).to_period("M").to_timestamp("M")
    return out[~out.index.duplicated(keep="last")].sort_index()


# --- fetchers ----------------------------------------------------------------------------
def fetch_yahoo_monthly(ticker: str) -> pd.Series:
    """Monthly closes from Yahoo Finance through the ``yfinance`` client (unofficial API)."""
    try:
        import yfinance as yf

        hist = yf.Ticker(ticker).history(period="max", interval="1mo", auto_adjust=False)
    except Exception as exc:  # network / client errors
        raise ProxyUnavailable(f"Yahoo download failed for {ticker}: {exc}") from exc
    if hist is None or hist.empty or "Close" not in hist:
        raise ProxyUnavailable(f"Yahoo returned no data for {ticker}")
    return _to_month_end_index(hist["Close"].dropna()).rename(ticker)


def parse_fred_csv(text: str, series_id: str) -> pd.Series:
    """Parse FRED's ``fredgraph.csv`` body. Raises ``ProxyUnavailable`` on an HTML page."""
    if text.lstrip().startswith("<"):
        raise ProxyUnavailable(
            f"FRED served a web page instead of CSV for {series_id} (bot challenge). "
            "Download the series in a browser and point `manual_csv` in config.yaml at it "
            "(columns: date,value), or set a free FRED API key in the FRED_API_KEY env var."
        )
    df = pd.read_csv(io.StringIO(text))
    dates = pd.to_datetime(df.iloc[:, 0], errors="coerce")
    vals = pd.to_numeric(df.iloc[:, 1], errors="coerce")
    s = pd.Series(vals.to_numpy(), index=pd.DatetimeIndex(dates), name=series_id)
    return s[~s.index.isna()].dropna().sort_index()


def fetch_fred(series_id: str, api_key: str | None = None, timeout: float = 60.0) -> pd.Series:
    """FRED series via the official API (if a key is given) or the public CSV endpoint."""
    try:
        if api_key:
            r = requests.get(
                FRED_API_URL,
                params={"series_id": series_id, "api_key": api_key, "file_type": "json"},
                timeout=timeout,
            )
            r.raise_for_status()
            obs = r.json()["observations"]
            s = pd.Series(
                pd.to_numeric([o["value"] for o in obs], errors="coerce"),
                index=pd.to_datetime([o["date"] for o in obs]),
                name=series_id,
            )
            return s.dropna().sort_index()
        r = requests.get(FRED_CSV_URL.format(id=series_id), timeout=timeout)
        r.raise_for_status()
        return parse_fred_csv(r.text, series_id)
    except requests.RequestException as exc:
        raise ProxyUnavailable(f"FRED download failed for {series_id}: {exc}") from exc


def read_manual_csv(path: Path) -> pd.Series:
    """Local CSV with columns ``date,value`` -> series."""
    df = pd.read_csv(path)
    dates = pd.to_datetime(df.iloc[:, 0], errors="coerce", format="mixed")
    vals = pd.to_numeric(df.iloc[:, 1], errors="coerce")
    s = pd.Series(vals.to_numpy(), index=pd.DatetimeIndex(dates), name=path.stem)
    return s[~s.index.isna()].dropna().sort_index()


def get_level(
    spec: dict[str, Any],
    root: Path,
    processed_dir: Path,
    refresh: bool = False,
    allow_download: bool = True,
) -> pd.Series:
    """Resolve one ``{source: yahoo|fred|csv, ...}`` spec to a level series (cached)."""
    manual = spec.get("manual_csv")
    if manual:
        mp = Path(manual) if Path(manual).is_absolute() else root / manual
        if mp.exists():
            return read_manual_csv(mp)
    src = spec["source"]
    if src == "csv":
        cp = root / spec["path"]
        if not cp.exists():
            raise ProxyUnavailable(f"Local CSV not found: {cp} (columns: date,value)")
        return read_manual_csv(cp)
    key = spec.get("ticker") or spec.get("id")
    cache = processed_dir / "proxies" / f"{src}_{_slug(key)}.parquet"
    if cache.exists() and not refresh:
        return pd.read_parquet(cache).iloc[:, 0]
    if not allow_download:
        raise ProxyUnavailable(f"Proxy cache missing for {src}:{key} and downloads are disabled")
    if src == "yahoo":
        s = fetch_yahoo_monthly(key)
    elif src == "fred":
        s = fetch_fred(key, api_key=os.environ.get("FRED_API_KEY"))
    else:
        raise ValueError(f"Unknown proxy source: {src}")
    cache.parent.mkdir(parents=True, exist_ok=True)
    s.rename("value").to_frame().to_parquet(cache)
    return s


# --- proxy return builders --------------------------------------------------------------
def equity_proxy_returns(price_index: pd.Series, dividend_yield: float = 0.0) -> pd.Series:
    """Monthly total-return proxy: price-index return plus ``dividend_yield / 12``."""
    r = price_index.pct_change(fill_method=None).dropna()
    return r + dividend_yield / 12.0


def gold_proxy_returns(gold_usd: pd.Series, usdinr: pd.Series) -> pd.Series:
    """Monthly returns of gold in rupees (USD price x USD/INR), on common month-ends."""
    both = pd.concat([gold_usd, usdinr], axis=1, join="inner").dropna()
    inr = both.iloc[:, 0] * both.iloc[:, 1]
    return inr.pct_change(fill_method=None).dropna()


def debt_proxy_returns(yield_pct: pd.Series, duration: float, carry: float = 1.0) -> pd.Series:
    """Monthly debt-fund proxy: ``carry * y[t-1]/12 - duration * (y[t] - y[t-1])``.

    ``yield_pct`` is in percent. ``duration`` and ``carry`` are fitted by
    :func:`calibrate_debt_proxy` so a short-duration fund is not treated as a 10-year bond.
    """
    y = yield_pct / 100.0
    return carry * y.shift(1) / 12.0 - duration * y.diff()


def calibrate_debt_proxy(
    fund_ret: pd.Series, yield_pct: pd.Series, use_duration: bool = True
) -> dict[str, float]:
    """Least-squares fit of ``fund = carry*y[t-1]/12 - duration*dy`` on the overlap.

    With ``use_duration=False`` (e.g. when ``yield_pct`` is an overnight rate, which says
    little about price moves) only the carry coefficient is fitted and duration is 0.
    Returns ``{'duration', 'carry', 'r2', 'n'}``. Raises if there are fewer than 24 months.
    """
    y = yield_pct / 100.0
    cols = {"carry": y.shift(1) / 12.0}
    if use_duration:
        cols["dur"] = -y.diff()
    X = pd.concat(cols, axis=1)
    data = pd.concat([fund_ret.rename("fund"), X], axis=1, join="inner").dropna()
    if len(data) < 24:
        raise ProxyUnavailable(f"Only {len(data)} overlapping months to calibrate the debt proxy")
    A = data[list(cols)].to_numpy()
    b = data["fund"].to_numpy()
    coef, *_ = np.linalg.lstsq(A, b, rcond=None)
    resid = b - A @ coef
    r2 = 1.0 - resid.var() / b.var() if b.var() > 0 else float("nan")
    return {
        "duration": float(coef[1]) if use_duration else 0.0,
        "carry": float(coef[0]),
        "r2": float(r2),
        "n": int(len(data)),
    }


def monthly_level(s: pd.Series) -> pd.Series:
    """Convenience: month-end level series from any frequency."""
    return to_month_end(s)

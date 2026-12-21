"""MFapi.in mutual fund NAV loader with local caching.

``load_nav`` reads the Parquet cache; it only touches the network when the cache is
missing (or ``refresh=True``) *and* ``allow_download`` is true. The app passes
``allow_download=False`` so it never depends on a live API.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Callable

import pandas as pd
import requests

log = logging.getLogger(__name__)

MFAPI_URL = "https://api.mfapi.in/mf/{code}"


def fetch_nav_json(code: int, timeout: float = 60.0) -> dict:
    """Download the full NAV history of one scheme as MFapi JSON."""
    resp = requests.get(MFAPI_URL.format(code=code), timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def parse_nav_json(payload: dict) -> tuple[dict, pd.Series]:
    """Turn an MFapi payload into ``(meta, NAV series)`` sorted by date.

    Rows with an unparseable date or NAV are dropped; duplicate dates keep the last row.
    """
    meta = payload.get("meta", {}) or {}
    rows = payload.get("data", []) or []
    if not rows:
        raise ValueError(f"No NAV rows in payload for scheme {meta.get('scheme_code')}")
    df = pd.DataFrame(rows)
    dates = pd.to_datetime(df["date"], format="%d-%m-%Y", errors="coerce")
    nav = pd.to_numeric(df["nav"], errors="coerce")
    s = pd.Series(nav.to_numpy(dtype=float), index=pd.DatetimeIndex(dates), name="nav")
    s = s[~s.index.isna()].dropna()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    s.index.name = "date"
    return meta, s


_SPLIT_RATIOS = (2, 3, 4, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000)


def adjust_unit_splits(
    nav: pd.Series, min_ratio: float = 3.0, tolerance: float = 0.15
) -> tuple[pd.Series, list[dict]]:
    """Detect unit splits/consolidations in a NAV series and adjust earlier NAVs to the latest basis.

    MFapi does not adjust history when a scheme changes its unit size (e.g. Quantum Gold ETF
    on 2021-12-20 went from NAV 2107 to 41.8, a 50:1 split). A day-on-day NAV ratio beyond
    ``min_ratio`` (or its inverse) that sits within ``tolerance`` of a common split ratio is
    treated as a corporate action, not a market move. Returns ``(adjusted, events)``.
    """
    r = (nav.shift(1) / nav).iloc[1:]
    events: list[dict] = []
    factor = pd.Series(1.0, index=nav.index)
    for date, ratio in r.items():
        big = ratio if ratio >= 1 else 1.0 / ratio
        if big < min_ratio:
            continue
        cand = min(_SPLIT_RATIOS, key=lambda c: abs(big / c - 1.0))
        if abs(big / cand - 1.0) > tolerance:
            continue
        ratio_applied = float(cand if ratio >= 1 else 1.0 / cand)   # old units per new unit
        factor.loc[factor.index < date] /= ratio_applied
        events.append({"date": str(date.date()), "ratio": ratio_applied, "observed": float(ratio)})
    return nav * factor, events


def load_nav(
    code: int,
    raw_dir: Path,
    processed_dir: Path,
    refresh: bool = False,
    allow_download: bool = True,
    fetcher: Callable[[int], dict] = fetch_nav_json,
) -> pd.Series:
    """Daily NAV series for ``code`` from cache, downloading once if needed."""
    pq = processed_dir / "nav" / f"{code}.parquet"
    if pq.exists() and not refresh:
        return pd.read_parquet(pq)["nav"]
    if not allow_download:
        raise FileNotFoundError(f"NAV cache missing for scheme {code} ({pq}) and downloads are disabled")
    log.info("Downloading NAV history for scheme %s", code)
    payload = fetcher(code)
    raw = raw_dir / "nav" / f"{code}.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps(payload), encoding="utf-8")
    _, s = parse_nav_json(payload)
    pq.parent.mkdir(parents=True, exist_ok=True)
    s.to_frame().to_parquet(pq)
    return s


def load_meta(code: int, raw_dir: Path) -> dict:
    """Scheme metadata (name, category, fund house) from the cached raw JSON, or ``{}``."""
    raw = raw_dir / "nav" / f"{code}.json"
    if not raw.exists():
        return {}
    return json.loads(raw.read_text(encoding="utf-8")).get("meta", {}) or {}

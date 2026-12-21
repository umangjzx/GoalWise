"""Real mutual-fund history for the quick check, from the free public MFapi service (https://www.mfapi.in, AMFI data).

"What would my money be worth today if I had put it in this fund N years ago?" is a lookback, not a forecast. Only the
fund search text and the scheme code leave this server; nothing about the user does. Responses are cached for an hour so
a class of students looking at the same fund makes one upstream call.

Simplifications, stated in the output: no exit load, no tax, purchases at the first NAV on or after each planned date,
Growth option (NAV already includes reinvested income).
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import numpy as np
import pandas as pd
import requests

BASE = "https://api.mfapi.in/mf"
TTL = 3600.0
TIMEOUT = 20.0
_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


class FundServiceError(RuntimeError):
    """The upstream fund-data service could not be reached or sent something unusable."""


def _get(url: str, params: dict | None = None):
    key = url + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < TTL:
            return hit[1]
    try:
        r = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent": "goalwise-student-tool"})
        r.raise_for_status()
        data = r.json()
    except (requests.RequestException, ValueError) as exc:
        raise FundServiceError("The fund-data service (MFapi) could not be reached just now. Try again in a minute.") from exc
    with _lock:
        if len(_cache) > 200:
            _cache.clear()
        _cache[key] = (now, data)
    return data


def search(q: str, limit: int = 15) -> list[dict]:
    q = " ".join(q.split())
    if len(q) < 3:
        raise ValueError("type at least 3 letters of the fund name")
    rows = _get(f"{BASE}/search", {"q": q})
    if not isinstance(rows, list):
        raise FundServiceError("Unexpected reply from the fund-data service.")
    out = [{"code": int(r["schemeCode"]), "name": str(r["schemeName"])} for r in rows if "schemeCode" in r and "schemeName" in r]
    return out[:limit]


_GOLD = re.compile(r"\bgold\b|\bsgb\b", re.I)
_EQUITY = re.compile(r"equity|flexi\s*cap|multi\s*cap|large\s*cap|mid\s*cap|small\s*cap|elss|tax\s*saver|nifty|sensex|\bbse\b|focused|value fund|contra|dividend yield|thematic|sectoral", re.I)
_DEBT = re.compile(r"debt|income|gilt|liquid|money\s*market|overnight|ultra\s*short|short\s*(?:term|duration)|low\s*duration|corporate\s*bond|banking\s*(?:&|and)\s*psu|floater|credit\s*risk|dynamic\s*bond|medium\s*duration|long\s*duration|bond", re.I)


def classify(category: str | None, name: str | None) -> str | None:
    """Best guess of equity / debt / gold from MFapi's category and the fund name; None when it is not clear (hybrid funds hold both,
    and the category labels are inconsistent). The page lets the user change the guess, so a wrong guess is visible and fixable."""
    cat, nm = category or "", name or ""
    if _GOLD.search(cat) or _GOLD.search(nm):
        return "gold"
    if re.search(r"hybrid|balanced|arbitrage|solution|multi\s*asset|asset\s*allocation|retirement|children", cat + " " + nm, re.I):
        return None
    if _EQUITY.search(cat):
        return "equity"
    if _DEBT.search(cat):
        return "debt"
    if _EQUITY.search(nm):
        return "equity"
    if _DEBT.search(nm):
        return "debt"
    return None


STALE_AFTER_DAYS = 10          # prices are published on business days; older than this the fund is closed, merged or not reporting
_PAYOUT = re.compile(r"dividend|idcw|payout|bonus", re.I)


def _today() -> date:
    return date.today()


def latest(code: int) -> dict:
    """The most recent published price of one fund (one small upstream call, not the whole history)."""
    raw = _get(f"{BASE}/{int(code)}/latest")
    rows = raw.get("data") if isinstance(raw, dict) else None
    if not rows:
        raise ValueError(f"no price found for fund code {code}")
    try:
        nav = float(rows[0]["nav"])
        when = pd.to_datetime(rows[0]["date"], format="%d-%m-%Y").date()
    except (KeyError, ValueError, TypeError):
        raise FundServiceError("Unexpected reply from the fund-data service.") from None
    if not nav > 0:
        raise ValueError(f"no usable price for fund code {code}")
    meta = dict(raw.get("meta") or {})
    name = meta.get("scheme_name")
    age = (_today() - when).days
    return dict(code=int(code), name=name, house=meta.get("fund_house"), category=meta.get("scheme_category"),
                nav=nav, nav_date=when.isoformat(), asset_class=classify(meta.get("scheme_category"), name),
                stale=age > STALE_AFTER_DAYS, payout_plan=bool(_PAYOUT.search(name or "")))


def holdings(items: list[tuple[int, float]]) -> dict:
    """Value of units held in real funds at their latest prices. Only the scheme codes are sent to the fund service; the units
    stay on this server for one multiplication and are not stored."""
    if not items:
        raise ValueError("add at least one fund")
    if len(items) > 25:
        raise ValueError("at most 25 funds at a time")
    codes = sorted({c for c, _ in items})
    with ThreadPoolExecutor(max_workers=min(6, len(codes))) as pool:
        found = dict(zip(codes, pool.map(latest, codes)))
    rows, totals, unsure = [], {"equity": 0.0, "debt": 0.0, "gold": 0.0}, 0.0
    for code, units in items:
        f = dict(found[code])
        f["units"] = float(units)
        f["value"] = round(f["nav"] * units, 2)
        rows.append(f)
        if f["stale"]:
            continue                                                # a closed fund's old price is not today's value
        if f["asset_class"] in totals:
            totals[f["asset_class"]] += f["value"]
        else:
            unsure += f["value"]
    dates = sorted(f["nav_date"] for f in found.values())
    notes = ["Values are units x the latest published price (Growth units assumed). No tax, exit load or platform charges are deducted.",
             "Only the fund codes were sent to the price service; your units were not."]
    old = [f["name"] for f in found.values() if f["stale"]]
    if old:
        notes.insert(0, "No recent price for: " + "; ".join(old) + ". The fund may be closed or merged, so its value is not counted as current.")
    return dict(holdings=rows, totals={k: round(v, 2) for k, v in totals.items()}, unclassified=round(unsure, 2),
                total=round(sum(totals.values()) + unsure, 2), nav_dates=dict(oldest=dates[0], newest=dates[-1]), notes=notes)


def _nav_series(code: int) -> tuple[pd.Series, dict]:
    raw = _get(f"{BASE}/{int(code)}")
    if not isinstance(raw, dict) or not raw.get("data"):
        raise ValueError("no price history found for that fund code")
    df = pd.DataFrame(raw["data"])
    s = pd.Series(pd.to_numeric(df["nav"], errors="coerce").to_numpy(), index=pd.to_datetime(df["date"], format="%d-%m-%Y"))
    s = s[s > 0].dropna().sort_index()
    s = s[~s.index.duplicated(keep="last")]
    if len(s) < 30:
        raise ValueError("that fund has too little price history to look back over")
    return s, dict(raw.get("meta") or {})


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """Annual rate that makes the dated cash flows add to zero (bisection); None when it has no solution."""
    t0 = flows[0][0]
    t = np.array([(d - t0).days / 365.0 for d, _ in flows])
    c = np.array([a for _, a in flows], float)
    f = lambda r: float(np.sum(c / (1.0 + r) ** t))        # noqa: E731
    lo, hi = -0.99, 10.0
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(lo) * f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def lookback(code: int, lump: float, monthly: float, years: int) -> dict:
    if lump < 0 or monthly < 0 or lump + monthly <= 0:
        raise ValueError("enter a lump sum, a monthly amount, or both")
    if not 1 <= years <= 40:
        raise ValueError("years must be between 1 and 40")
    nav, meta = _nav_series(code)
    end = nav.index[-1]
    want = end - pd.DateOffset(years=years)
    start = max(want, nav.index[0])
    used_years = (end - start).days / 365.25
    window = nav[nav.index >= start]
    first_nav = float(window.iloc[0])
    last_nav = float(window.iloc[-1])

    # monthly purchases on the first trading day on or after each month's anniversary of the start date
    dates = []
    k = 0
    while True:
        d = start + pd.DateOffset(months=k)
        if d > end - pd.Timedelta(days=1):
            break
        dates.append(d)
        k += 1
    pos = window.index.searchsorted(pd.DatetimeIndex(dates))
    pos = pos[pos < len(window)]
    buy_dates = window.index[pos]
    buy_nav = window.to_numpy()[pos]
    n_buys = len(buy_dates) if monthly > 0 else 0

    lump_units = lump / first_nav if lump > 0 else 0.0
    sip_units = monthly / buy_nav[:n_buys] if n_buys else np.array([])
    units_cum = lump_units + np.cumsum(sip_units) if n_buys else np.array([lump_units])
    invested_cum = lump + monthly * np.arange(1, n_buys + 1) if n_buys else np.array([lump])
    total_in = float(invested_cum[-1])
    value_now = float((lump_units + sip_units.sum()) * last_nav)

    flows = []
    if lump > 0:
        flows.append((window.index[0].date(), -lump))
    flows += [(d.date(), -monthly) for d in buy_dates[:n_buys]]
    flows.append((end.date(), value_now))
    flows.sort(key=lambda x: x[0])
    rate = xirr(flows)

    peak = window.cummax()
    drawdown = float(((window / peak) - 1.0).min())
    worst_year = float(((window / window.shift(252)) - 1.0).min()) if len(window) > 300 else None

    # chart series: value of what you held after each purchase date (or monthly when there are no purchases)
    if n_buys:
        s_dates = [d.strftime("%Y-%m-%d") for d in buy_dates[:n_buys]]
        s_val = (units_cum * buy_nav[:n_buys]).tolist()
        s_inv = invested_cum.tolist()
    else:
        m = window.resample("ME").last().dropna()
        s_dates = [d.strftime("%Y-%m-%d") for d in m.index]
        s_val = (lump_units * m.to_numpy()).tolist()
        s_inv = [lump] * len(m)

    notes = ["A lookback, not a forecast: the future can be very different.",
             "No exit load, tax or platform fees; Growth option assumed; each purchase at the first price on or after its date."]
    if want < nav.index[0]:
        notes.insert(0, f"This fund only has about {used_years:.1f} years of history, so that is the period shown instead of {years}.")
    return dict(
        fund=dict(code=int(code), name=meta.get("scheme_name"), house=meta.get("fund_house"), category=meta.get("scheme_category")),
        period=dict(start=start.strftime("%Y-%m-%d"), end=end.strftime("%Y-%m-%d"), years=round(used_years, 2), requested_years=years),
        invested=total_in, value_now=value_now, gain=value_now - total_in, multiple=value_now / total_in if total_in else None,
        annual_return=rate, worst_fall=drawdown, worst_12_months=worst_year,
        series=dict(date=s_dates, value=s_val, invested=s_inv), notes=notes,
    )

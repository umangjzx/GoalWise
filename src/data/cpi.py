"""CPI loaders: general index (long history) plus education / health / housing sub-indices.

Series names used everywhere: ``general``, ``education``, ``health``, ``housing``.

Sources, in order of preference for each series:
1. MoSPI combined CPI (eSankhyiki CSV download, or the API loader below);
2. an optional older index (e.g. CPI-IW) used only to extend a series backwards;
3. for ``general`` only: the OECD/FRED India CPI (1957 - Mar 2025).

Older indices are linked to the newer one by rescaling over their overlap, so published
values of the newest series are never altered.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import requests

from .annualise import to_month_end

log = logging.getLogger(__name__)

SERIES = ("general", "education", "health", "housing")


def read_cpi_csv(path: Path) -> pd.DataFrame:
    """Monthly CPI index CSV with columns ``date`` plus any of general/education/health/housing.

    ``date`` may be any month-identifying date (e.g. ``2024-03`` or ``2024-03-01``).
    Unknown columns are ignored with a warning.
    """
    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    if "date" not in df.columns:
        raise ValueError(f"{path} must have a 'date' column")
    unknown = [c for c in df.columns if c != "date" and c not in SERIES]
    if unknown:
        log.warning("Ignoring unknown CPI columns in %s: %s", path.name, unknown)
    cols = [c for c in SERIES if c in df.columns]
    if not cols:
        raise ValueError(f"{path} has none of the expected columns {SERIES}")
    idx = pd.to_datetime(df["date"], errors="coerce", format="mixed").dt.to_period("M").dt.to_timestamp("M")
    out = df[cols].apply(pd.to_numeric, errors="coerce")
    out.index = pd.DatetimeIndex(idx)
    out = out[~out.index.isna()].sort_index()
    return out[~out.index.duplicated(keep="last")]


_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], start=1)}


def _division_to_series(label: str) -> str | None:
    s = str(label).strip().lower()
    if "general" in s or s in {"all items", "combined"}:
        return "general"
    if s.startswith("education"):
        return "education"
    if s.startswith("health"):
        return "health"
    if s.startswith("housing"):
        return "housing"
    return None


_SUBGROUP_2012 = {"general-overall": "general", "housing-overall": "housing", "education": "education", "health": "health"}


def _normalise_esankhyiki(raw: pd.DataFrame, state: str, sector: str) -> pd.DataFrame:
    """One download -> long frame ``name, date, value, base, current``; handles both portal layouts.

    Base 2024 layout: ``division`` (+ group/class/sub_class/item, empty at division level).
    Base 2010/2012 layout: ``group`` + ``subgroup`` (General, Housing and the Education / Health subgroups).
    """
    df = raw
    if "state" in df:
        df = df[df["state"].astype(str).str.strip().str.lower() == state.lower()]
    if "sector" in df:
        df = df[df["sector"].astype(str).str.strip().str.lower() == sector.lower()]
    if "subgroup" in df:                                          # base 2010 / 2012 layout
        name = df["subgroup"].astype(str).str.strip().str.lower().map(_SUBGROUP_2012)
        base_col = "baseyear"
    else:                                                         # base 2024 layout
        for sub in ("group", "class", "sub_class", "item"):
            if sub in df:
                df = df[df[sub].isna()]
        name = df["division"].map(_division_to_series)
        base_col = "base_year"
    df = df.assign(name=name).dropna(subset=["name"])
    if "month_code" in df:
        mnum = pd.to_numeric(df["month_code"], errors="coerce")
    else:
        mnum = df["month"].astype(str).str.strip().str.lower().map(_MONTHS)
    ok = mnum.notna()
    df, mnum = df[ok], mnum[ok].astype(int)
    date = pd.to_datetime(dict(year=pd.to_numeric(df["year"]).astype(int), month=mnum, day=1))
    return pd.DataFrame(dict(
        name=df["name"].values,
        date=date.dt.to_period("M").dt.to_timestamp("M").values,
        value=pd.to_numeric(df["index"], errors="coerce").values,
        base=(pd.to_numeric(df[base_col], errors="coerce").fillna(0).astype(int).values if base_col in df else 0),
        current=((df["series"].astype(str).str.lower() == "current").values if "series" in df else False),
    )).dropna(subset=["value"])


def read_esankhyiki(paths: Iterable[Path], state: str = "All India", sector: str = "Combined") -> pd.DataFrame:
    """Monthly CPI index (general/education/health/housing) from eSankhyiki table downloads (.xlsx or .csv).

    Understands the base-2024 layout (``division`` column) and the base-2010/2012 layout (``group`` /
    ``subgroup`` columns). Several files can be passed (Current, Back, other base years); where the same
    month appears twice within a base year the "Current" series wins. Different base years are chained
    newest-first with :func:`splice_backwards` over their first 12 overlapping months, so the newest
    published values are never altered.
    """
    frames = []
    for p in map(Path, paths):
        raw = pd.read_excel(p, dtype={"code": str}) if p.suffix.lower() in {".xlsx", ".xls"} else pd.read_csv(p, dtype={"code": str})
        raw.columns = [str(c).strip().lower() for c in raw.columns]
        if "index" not in raw or "year" not in raw or not ({"division", "subgroup"} & set(raw.columns)):
            raise ValueError(f"{p.name}: not a recognised eSankhyiki CPI table (columns: {list(raw.columns)})")
        frames.append(_normalise_esankhyiki(raw, state, sector))
    if not frames:
        return pd.DataFrame(columns=list(SERIES))
    df = pd.concat(frames, ignore_index=True)
    out: dict[str, pd.Series] = {}
    for name, g in df.groupby("name"):
        chain = None
        for base in sorted(g["base"].unique(), reverse=True):
            gb = g[g["base"] == base].sort_values("current", kind="stable")      # "Current" rows last -> kept
            s = gb.drop_duplicates("date", keep="last").set_index("date")["value"].sort_index().rename(name)
            chain = s if chain is None else splice_backwards(chain, s)
        out[name] = chain
    return pd.DataFrame(out).sort_index()[[c for c in SERIES if c in out]]


def splice_backwards(newer: pd.Series, older: pd.Series, window: int = 12) -> pd.Series:
    """Extend ``newer`` backwards with ``older`` rescaled to agree over the first ``window`` overlap months."""
    newer = newer.dropna()
    older = older.dropna()
    overlap = newer.index.intersection(older.index)
    if len(overlap) == 0:
        raise ValueError("No overlap between the two index series; cannot link them")
    ov = overlap[:window]
    factor = float((newer[ov] / older[ov]).mean())
    earlier = older[older.index < newer.index[0]] * factor
    return pd.concat([earlier, newer]).sort_index().rename(newer.name)


def parse_mospi_records(
    records: Iterable[dict[str, Any]],
    date_key: str,
    series_key: str,
    value_key: str,
    series_map: dict[str, str],
) -> pd.DataFrame:
    """Normalise a list of API records into the wide monthly CPI layout.

    ``series_map`` maps the API's series labels to our names, e.g. ``{"Education": "education"}``.
    """
    rows = [
        (r[date_key], series_map[r[series_key]], r[value_key])
        for r in records
        if r.get(series_key) in series_map
    ]
    df = pd.DataFrame(rows, columns=["date", "series", "value"])
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.to_period("M").dt.to_timestamp("M")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    wide = df.dropna().pivot_table(index="date", columns="series", values="value", aggfunc="last")
    return wide.sort_index()


def fetch_mospi_api(url: str, params: dict[str, Any], token: str | None = None, timeout: float = 60.0) -> Any:
    """Raw JSON from a MoSPI API endpoint.

    UNVERIFIED: written without access to the API's documentation (the Swagger page at
    api.mospi.gov.in could not be read programmatically). Pass the endpoint, parameters and
    token from the portal's documentation, then normalise with :func:`parse_mospi_records`.
    """
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = requests.get(url, params=params, headers=headers, timeout=timeout)
    r.raise_for_status()
    return r.json()


def fill_gaps(s: pd.Series, max_gap: int = 12) -> tuple[pd.Series, int]:
    """Log-linear interpolation of missing months strictly inside ``s`` (gaps of at most ``max_gap`` months).

    Returns the filled series and the number of months filled. Longer gaps are left as NaN.
    """
    s = s.dropna()
    if s.empty:
        return s, 0
    per = s.copy()
    per.index = per.index.to_period("M")
    full = pd.period_range(per.index.min(), per.index.max(), freq="M")
    missing = full.difference(per.index)
    if len(missing) == 0:
        return s, 0
    lg = np.log(per.reindex(full))
    filled = lg.interpolate(limit=max_gap, limit_area="inside")
    # interpolate(limit=...) fills the first `limit` months of a longer gap: undo for gaps over max_gap
    run, start = 0, None
    for i, v in enumerate(lg.isna().to_numpy()):
        if v:
            run, start = (run + 1, i) if run == 0 else (run + 1, start)
        else:
            if run > max_gap:
                filled.iloc[start:i] = np.nan
            run = 0
    out = np.exp(filled)
    n = int(out.notna().sum() - len(per))
    out.index = out.index.to_timestamp("M")
    return out.dropna().rename(s.name), n


def build_cpi(
    general_long: pd.Series | None,
    mospi: pd.DataFrame | None,
    older: pd.DataFrame | None,
) -> tuple[pd.DataFrame, list[str]]:
    """Assemble the monthly CPI table and a list of notes about what was linked or missing."""
    notes: list[str] = []
    out: dict[str, pd.Series] = {}
    gl = to_month_end(general_long) if general_long is not None else None

    for name in SERIES:
        new = mospi[name].dropna() if mospi is not None and name in mospi else None
        old = older[name].dropna() if older is not None and name in older else None
        if new is not None and len(new):
            s = new
            if old is not None and len(old):
                s = splice_backwards(s, old)
                notes.append(f"{name}: MoSPI series extended back with the older index")
            elif name == "general" and gl is not None:
                s = splice_backwards(s, gl)
                notes.append("general: MoSPI series extended back with the OECD/FRED all-items CPI")
            s, n_fill = fill_gaps(s)
            if n_fill:
                notes.append(f"{name}: {n_fill} missing month(s) in the source filled by log-linear interpolation")
            out[name] = s
        elif name == "general" and gl is not None:
            out[name] = gl
            notes.append("general: using the OECD/FRED all-items CPI only (no MoSPI file)")
        elif old is not None and len(old):
            out[name] = old
            notes.append(f"{name}: only the older index is available (no MoSPI file)")
        else:
            notes.append(f"{name}: NOT AVAILABLE - supply a MoSPI/eSankhyiki CSV (see README)")
    return pd.DataFrame(out).sort_index(), notes

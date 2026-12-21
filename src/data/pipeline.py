"""Stage 1 pipeline: funds + proxies + CPI -> monthly and financial-year tables.

``build_dataset`` is the single entry point used by the report script and (later) the
scenario generator, backtester and API. With ``allow_download=False`` it reads only the
local cache, so the app never depends on a live API.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from . import cpi as cpi_mod
from . import proxies as px
from .annualise import (
    SpliceReport,
    fy_inflation,
    fy_returns,
    monthly_returns,
    splice_returns,
    to_month_end,
    trim_incomplete_month,
)
from .config import fund_code, processed_dir, raw_dir, resolve
from .nav import adjust_unit_splits, load_meta, load_nav
from .validate import ValidationReport, validate_cpi, validate_monthly, validate_nav

log = logging.getLogger(__name__)

ASSETS = ("equity", "debt", "gold")


@dataclass
class Dataset:
    monthly_returns: pd.DataFrame            # spliced fund/proxy monthly returns, columns = ASSETS
    source: pd.DataFrame                     # 'fund' / 'proxy' flag per month and asset
    fund_returns: pd.DataFrame               # fund-only monthly returns (no proxy)
    proxy_returns: pd.DataFrame              # proxy-only monthly returns (where obtainable)
    cpi_monthly: pd.DataFrame
    fy_returns: pd.DataFrame
    fy_inflation: pd.DataFrame
    splice_reports: dict[str, SpliceReport] = field(default_factory=dict)
    validation: list[ValidationReport] = field(default_factory=list)
    fund_info: dict[str, dict] = field(default_factory=dict)
    debt_calibration: dict[str, float] | None = None
    warnings: list[str] = field(default_factory=list)


def _proxy_level(spec: dict[str, Any], cfg: dict, refresh: bool, allow_download: bool) -> pd.Series:
    return px.get_level(spec, Path(cfg["_root"]), processed_dir(cfg), refresh, allow_download)


def _build_proxy(
    asset: str, cfg: dict, fund_ret: pd.Series, asof: pd.Timestamp | None, refresh: bool, allow_download: bool, ds: Dataset
) -> pd.Series | None:
    """Monthly proxy returns for ``asset`` or ``None`` (with a warning) if not obtainable."""
    p = cfg["proxies"][asset]
    try:
        if asset == "equity":
            lvl = trim_incomplete_month(to_month_end(_proxy_level(p["series"], cfg, refresh, allow_download)), asof)
            return px.equity_proxy_returns(lvl, p.get("dividend_yield", 0.0))
        if asset == "gold":
            usd = trim_incomplete_month(to_month_end(_proxy_level(p["usd"], cfg, refresh, allow_download)), asof)
            fx = trim_incomplete_month(to_month_end(_proxy_level(p["fx"], cfg, refresh, allow_download)), asof)
            return px.gold_proxy_returns(usd, fx)
        if asset == "debt":
            use_duration = True
            try:
                y = _proxy_level(p["yield_10y"], cfg, refresh, allow_download)
            except px.ProxyUnavailable:
                y = _proxy_level(p["short_rate"], cfg, refresh, allow_download)
                use_duration = False
                ds.warnings.append(
                    "debt: no 10y G-sec yield file, so the debt proxy is CARRY-ONLY (overnight call rate); "
                    "it captures the level of debt returns but understates their volatility"
                )
            y = trim_incomplete_month(to_month_end(y), asof)
            ds.debt_calibration = px.calibrate_debt_proxy(fund_ret, y, use_duration)
            c = ds.debt_calibration
            return px.debt_proxy_returns(y, c["duration"], c["carry"]).dropna()
    except px.ProxyUnavailable as exc:
        ds.warnings.append(f"{asset}: proxy unavailable, using fund history only ({exc})")
    return None


def build_dataset(
    cfg: dict[str, Any],
    refresh: bool = False,
    allow_download: bool = True,
    asof: pd.Timestamp | str | None = None,
) -> Dataset:
    """Load everything, splice proxies before fund inception, and annualise (Apr-Mar years)."""
    asof_ts = pd.Timestamp(asof) if asof is not None else None
    fy_end = int(cfg.get("fy_end_month", 3))
    start = pd.Timestamp(cfg.get("sample_start", "1990-01")) + pd.offsets.MonthEnd(0)
    ds = Dataset(*(pd.DataFrame() for _ in range(7)))
    spliced, flags, fund_only, proxy_only = {}, {}, {}, {}

    for asset in ASSETS:
        code = fund_code(cfg, asset)
        nav = load_nav(code, raw_dir(cfg), processed_dir(cfg), refresh, allow_download)
        meta = load_meta(code, raw_dir(cfg))
        nav, split_events = adjust_unit_splits(nav)
        for ev in split_events:
            ds.warnings.append(
                f"{asset}: unit split detected on {ev['date']} (NAV ratio {ev['observed']:.1f}, "
                f"treated as {ev['ratio']:g}:1); earlier NAVs adjusted"
            )
        ds.fund_info[asset] = {
            "code": code,
            "name": meta.get("scheme_name", cfg["funds"][asset][cfg.get("plan_type", "regular")]["name"]),
            "category": meta.get("scheme_category", ""),
            "first_nav": str(nav.index.min().date()),
            "last_nav": str(nav.index.max().date()),
        }
        ds.validation.append(validate_nav(nav, f"{asset}:{code}", asof=asof_ts))
        f_ret = monthly_returns(trim_incomplete_month(to_month_end(nav), asof_ts))
        p_ret = _build_proxy(asset, cfg, f_ret, asof_ts, refresh, allow_download, ds)
        if p_ret is not None:
            p_ret = p_ret[p_ret.index > start]          # first return needs a prior month-end level
        s, fl, rep = splice_returns(f_ret, p_ret, asset)
        spliced[asset], flags[asset], fund_only[asset] = s, fl, f_ret
        if p_ret is not None:
            proxy_only[asset] = p_ret
        if rep is not None:
            ds.splice_reports[asset] = rep

    ds.monthly_returns = pd.DataFrame(spliced).sort_index()
    ds.source = pd.DataFrame(flags).reindex(ds.monthly_returns.index)
    ds.fund_returns = pd.DataFrame(fund_only).sort_index()
    ds.proxy_returns = pd.DataFrame(proxy_only).sort_index()
    ds.validation.append(validate_monthly(ds.monthly_returns, "monthly_returns", max_nan_share=0.0))

    ds.cpi_monthly, notes = _load_cpi(cfg, refresh, allow_download, asof_ts, ds)
    ds.cpi_monthly = ds.cpi_monthly[ds.cpi_monthly.index >= start]
    ds.warnings.extend(notes)
    if not ds.cpi_monthly.empty:
        ds.validation.append(validate_cpi(ds.cpi_monthly))
    ds.fy_returns = fy_returns(ds.monthly_returns, fy_end)
    ds.fy_inflation = fy_inflation(ds.cpi_monthly, fy_end) if not ds.cpi_monthly.empty else pd.DataFrame()
    return ds


def _load_cpi(cfg, refresh, allow_download, asof, ds) -> tuple[pd.DataFrame, list[str]]:
    c = cfg["cpi"]
    general_long = None
    try:
        spec = dict(c["general_long"])
        key_env = c.get("fred_api_key_env")
        if key_env and os.environ.get(key_env):
            os.environ.setdefault("FRED_API_KEY", os.environ[key_env])
        general_long = px.get_level(spec, Path(cfg["_root"]), processed_dir(cfg), refresh, allow_download)
    except px.ProxyUnavailable as exc:
        ds.warnings.append(f"cpi: long general index unavailable ({exc})")
    mospi = _optional_csv(cfg, c.get("mospi_csv"))
    files = sorted(Path(cfg["_root"]).glob(c["mospi_files"])) if c.get("mospi_files") else []
    if files:
        esk = cpi_mod.read_esankhyiki(files)
        mospi = esk if mospi is None else esk.combine_first(mospi)
        ds.warnings.append(f"cpi: eSankhyiki files {[f.name for f in files]} cover "
                           f"{esk.index.min():%Y-%m} to {esk.index.max():%Y-%m}")
    older = _optional_csv(cfg, c.get("cpi_iw_csv"))
    cpi_df, notes = cpi_mod.build_cpi(general_long, mospi, older)
    if not cpi_df.empty:
        cpi_df = cpi_df.apply(lambda s: trim_incomplete_month(s.dropna(), asof).reindex(cpi_df.index))
        cpi_df = cpi_df.loc[: cpi_df.apply(lambda s: s.last_valid_index()).max()]
    return cpi_df, notes


def _optional_csv(cfg, rel) -> pd.DataFrame | None:
    if not rel:
        return None
    p = resolve(cfg, rel)
    return cpi_mod.read_cpi_csv(p) if p.exists() else None

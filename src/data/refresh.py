"""Refresh the simulation data safely: download the three fund price histories, rebuild the tables, and swap them in
only if every check passes.

What it refreshes: the three mutual-fund NAV histories (MFapi / AMFI), which carry the monthly returns up to the last
complete month. What it does not: inflation (the MoSPI tables are downloaded by hand into ``data/raw/cpi``), the old
proxy series (they only cover months before the funds existed, so they never change), the life table and the rates.

Nothing in ``data/`` is touched until the new tables are built in a scratch copy and checked. If anything looks wrong
(a download fails, history shrinks or is rewritten, a month is missing, a validation error) the run stops and the old
data stays exactly as it was. A successful swap keeps the previous files under ``data/backups/`` and writes
``data/processed/manifest.json`` (version, dates, what changed) which the API and the About page report.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from .config import fund_code, processed_dir, raw_dir
from .nav import fetch_nav_json, parse_nav_json
from .pipeline import Dataset, build_dataset

TABLES = ("monthly_returns", "monthly_source", "cpi_monthly", "fy_returns", "fy_inflation")
KEEP_BACKUPS = 5
MAX_HISTORY_LOSS = 0.02          # more than 2% of the stored price days missing from the new download = refuse
MAX_REWRITTEN_DAYS = 0.02        # more than 2% of overlapping days differing by over 1% = refuse (history was rewritten)
MAX_MONTH_REVISION = 0.05        # a month's return moving by more than 5 percentage points = refuse
STALE_FUND_DAYS = 45             # a fund whose newest price is older than this has stopped reporting

INFLATION_NOTE = ("Inflation is not refreshed automatically: the MoSPI tables are downloaded by hand into data/raw/cpi. "
                  "Market returns are refreshed from the fund price histories.")


class RefreshError(RuntimeError):
    """A check failed; the existing data was left untouched."""


def manifest_path(cfg: dict) -> Path:
    return processed_dir(cfg) / "manifest.json"


def read_manifest(cfg: dict) -> dict | None:
    p = manifest_path(cfg)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _version(ds: Dataset) -> str:
    """Short fingerprint of the numbers the simulation actually uses (rounded so float noise does not change it)."""
    h = hashlib.sha256()
    for df in (ds.monthly_returns, ds.cpi_monthly):
        h.update(df.round(10).to_csv().encode())
    return h.hexdigest()[:12]


def _stage(cfg: dict, tmp: Path) -> dict:
    """A copy of the config whose data folders are a scratch copy, so a rebuild cannot touch the real files."""
    shutil.copytree(raw_dir(cfg), tmp / "raw")
    shutil.copytree(processed_dir(cfg), tmp / "processed")
    staged = dict(cfg)
    staged["paths"] = {**cfg["paths"], "raw": str(tmp / "raw"), "processed": str(tmp / "processed")}
    return staged


def _check_download(code: int, payload: dict, old: pd.Series | None, today: date) -> pd.Series:
    try:
        _, s = parse_nav_json(payload)
    except Exception as exc:                                   # noqa: BLE001
        raise RefreshError(f"fund {code}: the downloaded price history could not be read ({exc})") from exc
    if (s <= 0).any():
        raise RefreshError(f"fund {code}: the download has zero or negative prices")
    newest = s.index.max().date()
    if (today - newest).days > STALE_FUND_DAYS:
        raise RefreshError(f"fund {code}: its newest price is from {newest}, so it looks closed or not reporting")
    if old is not None:
        if len(s) < len(old) * (1 - MAX_HISTORY_LOSS):
            raise RefreshError(f"fund {code}: the new download has {len(s)} price days but {len(old)} are stored; refusing to shrink the history")
        if newest < old.index.max().date():
            raise RefreshError(f"fund {code}: the new download ends {newest}, before the stored data ({old.index.max().date()})")
        both = s.index.intersection(old.index)
        if len(both):
            rel = (s.loc[both] / old.loc[both] - 1.0).abs()
            if (rel > 0.01).mean() > MAX_REWRITTEN_DAYS:
                raise RefreshError(f"fund {code}: {int((rel > 0.01).sum())} stored prices differ by over 1% in the new download; the history looks rewritten")
    return s


def _compare(old: pd.DataFrame | None, new: pd.DataFrame) -> dict:
    if old is None or old.empty:
        return dict(new_months=[f"{d:%Y-%m}" for d in new.index], revised_months=0, max_revision=0.0)
    added = new.index.difference(old.index)
    common = new.index.intersection(old.index)
    diff = (new.loc[common] - old.loc[common]).abs()
    biggest = diff.max().max() if diff.size else 0.0         # NaN-safe: the early months have no value for some assets
    return dict(new_months=[f"{d:%Y-%m}" for d in added], revised_months=int((diff.max(axis=1) > 1e-6).sum()),
                max_revision=0.0 if pd.isna(biggest) else float(biggest))


def _check_build(ds: Dataset, old_returns: pd.DataFrame | None, cmp: dict) -> None:
    m = ds.monthly_returns
    if m.empty:
        raise RefreshError("the rebuilt monthly returns are empty")
    for col in m.columns:                                      # an asset may start late (its proxy begins later); it may not skip months after that
        first = m[col].first_valid_index()
        if first is None or m.loc[first:, col].isna().any():
            raise RefreshError(f"the rebuilt {col} returns are missing or have gaps after they start")
    for rep in ds.validation:
        errs = [i for i in rep.issues if i.level == "error"]
        if errs:
            raise RefreshError(f"validation failed for {rep.name}: {errs[0].check}: {errs[0].message}")
    if old_returns is not None and not old_returns.empty:
        if m.index.max() < old_returns.index.max():
            raise RefreshError(f"the rebuilt returns end {m.index.max():%Y-%m}, earlier than the stored {old_returns.index.max():%Y-%m}")
        if m.index.min() > old_returns.index.min():
            raise RefreshError("the rebuilt returns start later than the stored ones")
        if (m.isna().sum() > old_returns.isna().sum()).any():
            raise RefreshError("the rebuilt returns have more missing months than the stored ones")
        gaps = pd.date_range(m.index.min(), m.index.max(), freq="ME").difference(m.index)
        if len(gaps):
            raise RefreshError(f"the rebuilt returns skip {len(gaps)} month(s), for example {gaps[0]:%Y-%m}")
    if cmp["max_revision"] > MAX_MONTH_REVISION:
        raise RefreshError(f"an existing month's return moved by {cmp['max_revision'] * 100:.1f} percentage points; refusing to swap (inspect the download)")


def _swap(cfg: dict, tmp_cfg: dict, codes: list[int], backup: Path, manifest: dict) -> None:
    """Copy the new files over the old, each through a temporary name, restoring the backup if anything fails."""
    proc, raw = processed_dir(cfg), raw_dir(cfg)
    sproc, sraw = processed_dir(tmp_cfg), raw_dir(tmp_cfg)
    pairs = [(sproc / f"{t}.parquet", proc / f"{t}.parquet") for t in TABLES]
    for c in codes:
        pairs += [(sproc / "nav" / f"{c}.parquet", proc / "nav" / f"{c}.parquet"), (sraw / "nav" / f"{c}.json", raw / "nav" / f"{c}.json")]
    mpath = manifest_path(cfg)
    backup.mkdir(parents=True, exist_ok=True)
    existing = [dst for _, dst in pairs if dst.exists()] + ([mpath] if mpath.exists() else [])
    for dst in existing:
        rel = dst.relative_to(proc.parent)
        (backup / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dst, backup / rel)
    try:
        for src, dst in pairs:
            dst.parent.mkdir(parents=True, exist_ok=True)
            part = dst.with_name(dst.name + ".part")
            shutil.copy2(src, part)
            part.replace(dst)
        part = mpath.with_name(mpath.name + ".part")
        part.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        part.replace(mpath)
    except Exception:
        for dst in existing:
            shutil.copy2(backup / dst.relative_to(proc.parent), dst)
        for _, dst in pairs + [(None, mpath)]:
            dst.with_name(dst.name + ".part").unlink(missing_ok=True)
        raise


def _prune_backups(root: Path) -> None:
    kept = sorted(p for p in root.iterdir() if p.is_dir())
    for p in kept[:-KEEP_BACKUPS]:
        shutil.rmtree(p, ignore_errors=True)


def refresh_data(cfg: dict | None = None, *, fetcher: Callable[[int], dict] = fetch_nav_json,
                 today: date | None = None, dry_run: bool = False) -> dict:
    """Run one refresh. Returns a report (``status`` is ``updated``, ``unchanged`` or ``checked`` for a dry run);
    raises :class:`RefreshError` if a check fails, with the old data untouched."""
    from .config import load_config
    cfg = cfg or load_config()
    today = today or date.today()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    scratch = processed_dir(cfg).parent / "_refresh_tmp"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    try:
        staged = _stage(cfg, scratch)
        codes = [fund_code(cfg, a) for a in ("equity", "debt", "gold")]
        moved = False                                          # did any fund get a newer price than the stored one?
        for c in codes:
            old_pq = processed_dir(cfg) / "nav" / f"{c}.parquet"
            old = pd.read_parquet(old_pq)["nav"] if old_pq.exists() else None
            try:
                payload = fetcher(c)
            except Exception as exc:                           # noqa: BLE001
                raise RefreshError(f"fund {c}: the price service could not be reached ({exc})") from exc
            s = _check_download(c, payload, old, today)
            moved = moved or old is None or s.index.max() > old.index.max()
            (raw_dir(staged) / "nav").mkdir(parents=True, exist_ok=True)
            (raw_dir(staged) / "nav" / f"{c}.json").write_text(json.dumps(payload), encoding="utf-8")
            (processed_dir(staged) / "nav").mkdir(parents=True, exist_ok=True)
            s.to_frame().to_parquet(processed_dir(staged) / "nav" / f"{c}.parquet")

        ds = build_dataset(staged, refresh=False, allow_download=False, asof=pd.Timestamp(today))
        old_ret = pd.read_parquet(processed_dir(cfg) / "monthly_returns.parquet") if (processed_dir(cfg) / "monthly_returns.parquet").exists() else None
        cmp = _compare(old_ret, ds.monthly_returns)
        _check_build(ds, old_ret, cmp)

        prev = read_manifest(cfg)
        version = _version(ds)
        changed = moved or not (prev and prev.get("version") == version)
        report = dict(
            status="checked" if dry_run else ("updated" if changed else "unchanged"), version=version,
            previous_version=prev.get("version") if prev else None,
            returns_to=f"{ds.monthly_returns.index.max():%Y-%m}", inflation_to=f"{ds.cpi_monthly.index.max():%Y-%m}",
            months=int(len(ds.monthly_returns)), funds={a: i["last_nav"] for a, i in ds.fund_info.items()},
            warnings=list(ds.warnings), inflation_note=INFLATION_NOTE, **cmp,
        )
        if dry_run:
            report["would_change"] = changed
            return report
        manifest = {**{k: v for k, v in report.items() if k not in ("status", "warnings")}, "refreshed_at": datetime.now().isoformat(timespec="seconds"),
                    "checked_at": datetime.now().isoformat(timespec="seconds")}
        if not changed:
            if prev:
                prev["checked_at"] = manifest["checked_at"]
                manifest_path(cfg).write_text(json.dumps(prev, indent=2), encoding="utf-8")
            report["refreshed_at"] = (prev or {}).get("refreshed_at")
            return report

        for t, df in zip(TABLES, (ds.monthly_returns, ds.source, ds.cpi_monthly, ds.fy_returns, ds.fy_inflation)):
            df.to_parquet(processed_dir(staged) / f"{t}.parquet")
        backups = processed_dir(cfg).parent / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        _swap(cfg, staged, codes, backups / stamp, manifest)
        _prune_backups(backups)
        report["refreshed_at"] = manifest["refreshed_at"]
        report["backup"] = str((backups / stamp).relative_to(processed_dir(cfg).parent.parent)) if (backups / stamp).exists() else None
        return report
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

"""Rates and rules the app states, read from ``data/rates.yaml``, and the dates of the data behind the simulations.

``stale(rates, today)`` lists entries that are past their review date or old; ``data_as_of()`` reads the last month in the
processed return and inflation series and the life-table edition from the config, without building the scenario generator
(so it is cheap enough for the defaults endpoint).
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RATES_FILE = ROOT / "data" / "rates.yaml"
MAX_AGE_DAYS = 270                    # an entry with no valid_to is flagged when its check is this old
REQUIRED = ("value", "label", "kind", "status", "as_of", "period", "source")
KINDS = ("policy", "assumption")
STATUSES = ("official", "secondary", "assumption")


def _day(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def load_rates(path: Path = RATES_FILE) -> dict[str, dict]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["rates"]
    for key, e in raw.items():
        missing = [k for k in REQUIRED if k not in e]
        if missing:
            raise ValueError(f"rates.yaml: {key} is missing {missing}")
        if e["kind"] not in KINDS or e["status"] not in STATUSES:
            raise ValueError(f"rates.yaml: {key} has an unknown kind or status")
        if e["kind"] == "policy" and not e.get("url"):
            raise ValueError(f"rates.yaml: policy rate {key} needs a source url")
        e["as_of"] = _day(e["as_of"])
        if e.get("valid_to"):
            e["valid_to"] = _day(e["valid_to"])
    return raw


def stale(rates: dict[str, dict], today: date | None = None) -> list[tuple[str, str]]:
    """(key, reason) for entries that need another look."""
    today = today or date.today()
    out = []
    for key, e in rates.items():
        if e["kind"] == "assumption":
            continue
        if e.get("valid_to") and today > e["valid_to"]:
            out.append((key, f"valid to {e['valid_to']}, now {today}: check the new {e['label'].lower()}"))
        elif not e.get("valid_to") and (today - e["as_of"]).days > MAX_AGE_DAYS:
            out.append((key, f"last checked {e['as_of']} ({(today - e['as_of']).days} days ago)"))
    return out


def public(rates: dict[str, dict]) -> dict[str, dict]:
    """JSON-ready copy for the API."""
    return {k: {f: (v.isoformat() if isinstance(v, date) else v) for f, v in e.items()} for k, e in rates.items()}


def data_as_of(cfg: dict | None = None) -> dict:
    """Last month of each simulation input and the life-table edition; a value is None when its file is missing."""
    import pandas as pd
    from src.data.config import load_config, resolve
    cfg = cfg or load_config()
    proc = Path(resolve(cfg, cfg["paths"]["processed"]))

    def last(name: str):
        f = proc / name
        return f"{pd.read_parquet(f).index.max():%Y-%m}" if f.exists() else None

    edition = Path(cfg["lifetable"]["csv"]).stem.replace("life_table_srs_", "").replace("_", "-")
    man = proc / "manifest.json"
    info = json.loads(man.read_text(encoding="utf-8")) if man.exists() else {}
    return dict(returns_to=last("monthly_returns.parquet"), inflation_to=last("cpi_monthly.parquet"), life_table=f"ORGI SRS {edition}",
                version=info.get("version"), refreshed_at=info.get("refreshed_at"), checked_at=info.get("checked_at"))

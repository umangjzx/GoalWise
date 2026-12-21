"""Safe data refresh: a faked price service on a scratch copy of the project data (no network, the real data is never touched)."""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from src.data import refresh as R
from src.data.config import fund_code, load_config
from src.data.rates import data_as_of

REPO = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 14)


@pytest.fixture()
def cfg(tmp_path):
    shutil.copy2(REPO / "config.yaml", tmp_path / "config.yaml")
    shutil.copytree(REPO / "data", tmp_path / "data", ignore=shutil.ignore_patterns("backups", "_refresh_tmp", "manifest.json"))   # start with no manifest, whatever the repo has
    return load_config(tmp_path / "config.yaml")


def stored(cfg, code):
    return json.loads((Path(cfg["_root"]) / "data" / "raw" / "nav" / f"{code}.json").read_text(encoding="utf-8"))


def fetcher_for(cfg, edit=None):
    def fetch(code):
        p = json.loads(json.dumps(stored(cfg, code)))
        return edit(code, p) if edit else p
    return fetch


def fingerprint(cfg) -> dict:
    root = Path(cfg["_root"]) / "data"
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file() and "backups" not in p.parts}


def add_days(payload, end: date, drift=0.001):
    """Append business-day prices after the newest stored one, up to ``end``."""
    last = float(payload["data"][0]["nav"])
    d, k, rows = pd.to_datetime(payload["data"][0]["date"], format="%d-%m-%Y").date() + timedelta(days=1), 0, []
    while d <= end:
        if d.weekday() < 5:
            k += 1
            rows.append({"date": d.strftime("%d-%m-%Y"), "nav": f"{last * (1 + drift) ** k:.5f}"})
        d += timedelta(days=1)
    payload["data"] = rows[::-1] + payload["data"]
    return payload


def test_first_run_swaps_in_and_writes_a_manifest_then_a_repeat_changes_nothing(cfg):
    r1 = R.refresh_data(cfg, fetcher=fetcher_for(cfg), today=TODAY)
    assert r1["status"] == "updated" and r1["previous_version"] is None
    man = R.read_manifest(cfg)
    assert man["version"] == r1["version"] and man["returns_to"] == "2026-11" and man["inflation_to"] == "2026-10"
    assert "Inflation is not refreshed automatically" in man["inflation_note"]
    before = fingerprint(cfg)
    r2 = R.refresh_data(cfg, fetcher=fetcher_for(cfg), today=TODAY)
    assert r2["status"] == "unchanged" and r2["version"] == r1["version"] and r2["new_months"] == []
    after = fingerprint(cfg)
    assert {k: v for k, v in after.items() if k != "processed/manifest.json"} == {k: v for k, v in before.items() if k != "processed/manifest.json"}


def test_a_new_month_of_prices_adds_that_months_return_and_keeps_a_backup(cfg):
    R.refresh_data(cfg, fetcher=fetcher_for(cfg), today=TODAY)
    old = pd.read_parquet(Path(cfg["_root"]) / "data/processed/monthly_returns.parquet")
    more = fetcher_for(cfg, lambda c, p: add_days(p, date(2027, 1, 4)))
    r = R.refresh_data(cfg, fetcher=more, today=date(2027, 1, 5))
    assert r["status"] == "updated" and r["new_months"] == ["2026-12"] and r["returns_to"] == "2026-12"
    new = pd.read_parquet(Path(cfg["_root"]) / "data/processed/monthly_returns.parquet")
    assert len(new) == len(old) + 1 and new.index.max() == pd.Timestamp("2026-12-31")
    pd.testing.assert_frame_equal(new.iloc[:-1], old, check_exact=False, rtol=1e-9)      # earlier months did not move
    assert r["revised_months"] == 0 and r["previous_version"] != r["version"]
    assert R.read_manifest(cfg)["previous_version"] == r["previous_version"]
    assert (Path(cfg["_root"]) / r["backup"] / "processed" / "monthly_returns.parquet").exists()
    assert data_as_of(cfg)["returns_to"] == "2026-12" and data_as_of(cfg)["version"] == r["version"]


def test_dry_run_checks_but_writes_nothing(cfg):
    before = fingerprint(cfg)
    r = R.refresh_data(cfg, fetcher=fetcher_for(cfg, lambda c, p: add_days(p, date(2027, 1, 4))), today=date(2027, 1, 5), dry_run=True)
    assert r["status"] == "checked" and r["would_change"] and r["new_months"] == ["2026-12"]
    assert fingerprint(cfg) == before and not (Path(cfg["_root"]) / "data" / "_refresh_tmp").exists()


@pytest.mark.parametrize("name, edit, today, match", [
    ("unreachable", "raise", TODAY, "could not be reached"),
    ("shrunken", "shrink", TODAY, "refusing to shrink"),
    ("rewritten", "rewrite", TODAY, "looks rewritten"),
    ("closed", None, date(2027, 6, 1), "looks closed"),
    ("negative", "negative", TODAY, "negative prices"),
    ("unreadable", "empty", TODAY, "could not be read"),
])
def test_bad_downloads_stop_the_run_and_leave_the_data_exactly_as_it_was(cfg, name, edit, today, match):
    code = fund_code(cfg, "equity")

    def fetch(c):
        p = json.loads(json.dumps(stored(cfg, c)))
        if c != code or edit is None:
            return p
        if edit == "raise":
            raise ConnectionError("down")
        if edit == "shrink":
            p["data"] = p["data"][: int(len(p["data"]) * 0.8)]
        elif edit == "rewrite":
            for row in p["data"][::3]:
                row["nav"] = f"{float(row['nav']) * 1.2:.5f}"
        elif edit == "negative":
            p["data"][5]["nav"] = "-3.0"
        elif edit == "empty":
            p["data"] = []
        return p

    before = fingerprint(cfg)
    with pytest.raises(R.RefreshError, match=match):
        R.refresh_data(cfg, fetcher=fetch, today=today)
    assert fingerprint(cfg) == before
    assert not (Path(cfg["_root"]) / "data" / "_refresh_tmp").exists() and not (Path(cfg["_root"]) / "data" / "backups").exists()


def test_a_swap_that_fails_half_way_is_rolled_back(cfg, monkeypatch):
    before = fingerprint(cfg)
    real = Path.replace

    def flaky(self, target):
        if self.name == "manifest.json.part":
            raise OSError("disk full")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    with pytest.raises(OSError, match="disk full"):
        R.refresh_data(cfg, fetcher=fetcher_for(cfg, lambda c, p: add_days(p, date(2027, 1, 4))), today=date(2027, 1, 5))
    assert fingerprint(cfg) == before                              # every table, price file and the manifest are as they were


def test_a_month_whose_return_jumps_is_refused(cfg):
    R.refresh_data(cfg, fetcher=fetcher_for(cfg), today=TODAY)
    code = fund_code(cfg, "debt")

    def fetch(c):
        p = json.loads(json.dumps(stored(cfg, c)))
        if c == code:                                              # restate one whole year-end level by +10%, leaving the rest alone
            for row in p["data"]:
                if row["date"].endswith("-2019") and row["date"][3:5] == "06":
                    row["nav"] = f"{float(row['nav']) * 1.10:.5f}"
        return p

    before = fingerprint(cfg)
    with pytest.raises(R.RefreshError):
        R.refresh_data(cfg, fetcher=fetch, today=TODAY)
    assert fingerprint(cfg) == before


def test_only_the_newest_backups_are_kept(tmp_path):
    for i in range(8):
        (tmp_path / f"2026010{i}-000000").mkdir()
    R._prune_backups(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"2026010{i}-000000" for i in range(3, 8)]


def test_the_api_says_when_newer_data_is_on_disk_than_the_server_loaded(joint, tmp_path, monkeypatch):
    import numpy as np
    from fastapi.testclient import TestClient

    from src.api import main as api
    from src.api.context import ScenarioContext
    from src.data.lifetable import LifeTable
    from src.scenarios.bootstrap import BlockBootstrap
    from src.scenarios.generators import BootstrapGenerator

    seen = {"v": "aaaa11112222"}
    monkeypatch.setattr(api, "data_as_of", lambda *a, **k: dict(returns_to="2026-11", inflation_to="2026-10", life_table="x", version=seen["v"], refreshed_at=None, checked_at=None))
    life = LifeTable("total", np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)]), is_placeholder=True)
    factory = lambda: (BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=4000), dict(generator="test"))
    app = api.create_app(lambda: ScenarioContext(life=life, generator_factory=factory), results_dir=tmp_path, rate_per_minute=0, assistant=None)
    with TestClient(app) as c:
        d = c.get("/api/defaults").json()["data_as_of"]
        assert d["version"] == d["loaded_version"] == "aaaa11112222" and d["restart_needed"] is False
        seen["v"] = "bbbb33334444"                                  # a refresh ran while the server was up
        d = c.get("/api/defaults").json()["data_as_of"]
        assert d["version"] == "bbbb33334444" and d["loaded_version"] == "aaaa11112222" and d["restart_needed"] is True

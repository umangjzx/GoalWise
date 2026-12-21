"""The rates registry (data/rates.yaml): complete, in step with the web copy, and honest about what is stale."""
from __future__ import annotations

import importlib.util
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from src.data.rates import data_as_of, load_rates, public, stale

ROOT = Path(__file__).resolve().parents[1]


def _sync_module():
    spec = importlib.util.spec_from_file_location("sync_rates", ROOT / "scripts" / "sync_rates.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_rate_has_value_source_and_status_and_policy_rates_have_a_link():
    rates = load_rates()
    assert {"ppf_rate", "epf_rate", "equity_ltcg_rate", "equity_ltcg_exempt", "new_regime_standard_deduction",
            "new_regime_rebate", "education_loan_interest_years", "repo_rate"} <= set(rates)
    for k, e in rates.items():
        assert e["source"] and e["period"] and isinstance(e["value"], (int, float)), k
        if e["kind"] == "policy":
            assert e["url"].startswith("https://"), k
        if e["kind"] == "assumption":
            assert e["status"] == "assumption", k


def test_incomplete_entries_are_rejected(tmp_path):
    p = tmp_path / "r.yaml"
    p.write_text("rates:\n  x: {value: 1, label: X, kind: policy, status: official, as_of: 2026-01-01, period: p, source: s}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="url"):
        load_rates(p)
    p.write_text("rates:\n  x: {value: 1, label: X, kind: policy}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        load_rates(p)


def test_a_quarterly_rate_is_flagged_after_its_review_date_and_a_fresh_one_is_not():
    rates = load_rates()
    assert [k for k, _ in stale(rates, date(2026, 12, 9))] == []
    flagged = dict(stale(rates, date(2027, 1, 15)))
    assert "ppf_rate" in flagged and "repo_rate" not in flagged           # PPF is reviewed to 31 Dec; the repo rate to 5 Feb
    assert "epf_rate" not in flagged                                       # EPF runs to 31 March
    assert "repo_rate" in dict(stale(rates, date(2027, 2, 6)))
    assert "nps_return" not in dict(stale(rates, date(2035, 1, 1)))        # an assumption never goes 'stale'


def test_web_copy_is_generated_from_the_yaml():
    """If someone edits data/rates.yaml and forgets the script, the app would show old numbers."""
    mod = _sync_module()
    ts = (ROOT / "web" / "lib" / "rates.ts").read_text(encoding="utf-8")
    assert ts == mod.render(load_rates()), "run: python scripts/sync_rates.py"


def test_the_numbers_the_calculators_use_match_the_registry():
    rates = load_rates()
    assert rates["equity_ltcg_rate"]["value"] == 0.125 and rates["equity_ltcg_exempt"]["value"] == 125_000
    pub = public(deepcopy(rates))
    assert pub["ppf_rate"]["as_of"] == "2026-09-30" and isinstance(pub["ppf_rate"]["valid_to"], str)


def test_data_dates_come_from_the_processed_series_and_the_configured_life_table():
    d = data_as_of()
    assert d["life_table"] == "ORGI SRS 2020-24"
    assert d["returns_to"] is None or len(d["returns_to"]) == 7

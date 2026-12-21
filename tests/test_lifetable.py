import numpy as np
import pytest

from src.data.lifetable import read_life_table

CSV = """# comment line
sex,age_start,age_end,qx,source
total,0,0,0.04,TEST
total,1,4,0.02,TEST
total,5,59,0.10,TEST
total,60,69,0.20,TEST
total,70,79,0.45,TEST
total,80,,0.80,TEST
male,0,0,0.05,PLACEHOLDER-synthetic
male,1,109,0.99,PLACEHOLDER-synthetic
"""


@pytest.fixture
def table(tmp_path):
    p = tmp_path / "lt.csv"
    p.write_text(CSV)
    return p


def test_interval_probability_is_preserved(table):
    lt = read_life_table(table, "total")
    # P(survive ages 60..69) must equal 1 - 0.20 from the abridged table
    assert np.prod(1 - lt.qx[60:70]) == pytest.approx(0.80, rel=1e-6)
    assert np.prod(1 - lt.qx[1:5]) == pytest.approx(0.98, rel=1e-6)
    assert lt.qx[0] == pytest.approx(0.04)


def test_nobody_survives_past_max_age_and_hazard_rises_in_open_group(table):
    lt = read_life_table(table, "total", max_age=110)
    assert lt.qx[-1] == 1.0 and lt.max_age == 110
    assert np.all(np.diff(lt.qx[80:105]) >= 0)
    assert lt.survival(60, 60) == 0.0


def test_survival_curve_is_monotone_and_starts_at_one(table):
    lt = read_life_table(table, "total")
    s = lt.survival_curve(40)
    assert s[0] == 1.0 and np.all(np.diff(s) <= 0)
    assert lt.survival(40, 0) == 1.0


def test_sampled_death_ages_match_expected_remaining_life(table):
    lt = read_life_table(table, "total")
    rng = np.random.default_rng(42)
    draws = lt.sample_death_age(60, rng, size=40000)
    assert draws.min() >= 60 and draws.max() <= lt.max_age
    # curtate expectation counts completed years, death "during age a" => a - 60 completed years
    assert (draws - 60).mean() == pytest.approx(lt.expected_remaining_life(60), abs=0.15)


def test_placeholder_flag_and_errors(table):
    assert read_life_table(table, "male").is_placeholder
    assert not read_life_table(table, "total").is_placeholder
    with pytest.raises(ValueError):
        read_life_table(table, "other")


def test_missing_columns(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("sex,age_start\ntotal,0\n")
    with pytest.raises(ValueError):
        read_life_table(p, "total")


def test_shipped_srs_table_matches_published_life_expectancy():
    """The supplied ORGI SRS 2016-20 India table: not a placeholder, and its life expectancies match the report's
    (e0 70.0 / 68.6 / 71.4, e60 18.3 / 17.5 / 19.2). The loader counts whole years lived, so it sits about half a year lower."""
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "data" / "raw" / "lifetable" / "life_table_srs_2016_20.csv"
    published = {"total": (70.0, 18.3), "male": (68.6, 17.5), "female": (71.4, 19.2)}
    ex = {}
    for sex, (e0, e60) in published.items():
        lt = read_life_table(path, sex, 110)
        assert not lt.is_placeholder
        ex[sex] = lt.expected_remaining_life(0) + 0.5
        assert ex[sex] == pytest.approx(e0, abs=0.4)
        assert lt.expected_remaining_life(60) + 0.5 == pytest.approx(e60, abs=0.4)
        assert lt.qx[0] > lt.qx[10] and lt.qx[110] == 1.0 and (np.diff(lt.qx[40:110]) >= -1e-12).all()
    assert ex["female"] > ex["total"] > ex["male"]


def test_current_srs_2020_24_table_matches_published_life_expectancy():
    """The table the app uses (ORGI SRS 2020-24, India, published May 2026): e0 70.6 / 68.7 / 72.8, e60 18.6 / 17.5 / 19.8
    (the report's rows for age 0 and age 60, the loader counts whole years so it sits about half a year lower).
    Women and the all-persons table live longer at 60 than in 2016-20; men's e60 is flat (17.5 in both reports)."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "data" / "raw" / "lifetable"
    published = {"total": (70.6, 18.6), "male": (68.7, 17.5), "female": (72.8, 19.8)}
    for sex, (e0, e60) in published.items():
        lt = read_life_table(root / "life_table_srs_2020_24.csv", sex, 110)
        old = read_life_table(root / "life_table_srs_2016_20.csv", sex, 110)
        assert not lt.is_placeholder
        assert lt.expected_remaining_life(0) + 0.5 == pytest.approx(e0, abs=0.4)
        assert lt.expected_remaining_life(60) + 0.5 == pytest.approx(e60, abs=0.4)
        if sex != "male":
            assert lt.expected_remaining_life(60) > old.expected_remaining_life(60)
        assert lt.qx[0] > lt.qx[10] and lt.qx[110] == 1.0 and (np.diff(lt.qx[40:110]) >= -1e-12).all()


def test_configured_life_table_is_the_current_one():
    from src.data.config import load_config
    assert load_config()["lifetable"]["csv"].endswith("life_table_srs_2020_24.csv")

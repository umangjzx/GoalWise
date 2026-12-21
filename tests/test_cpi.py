import numpy as np
import pandas as pd
import pytest

from src.data import cpi


def idx(start, n):
    return pd.date_range(start, periods=n, freq="ME")


def test_splice_backwards_rescales_to_newer_series():
    old = pd.Series(np.arange(50.0, 80.0), index=idx("2010-01-31", 30), name="g")
    new = pd.Series(np.arange(200.0, 218.0), index=idx("2011-07-31", 18), name="g")
    out = cpi.splice_backwards(new, old)
    assert out.index.is_monotonic_increasing and not out.index.has_duplicates
    assert out["2011-07-31":].equals(new)                    # newest series untouched
    # scale factor = mean(new/old) over the first 12 overlapping months (Jul-Dec 2011 here: 6 months)
    ov = new.index.intersection(old.index)[:12]
    factor = (new[ov] / old[ov]).mean()
    assert out["2010-01-31"] == pytest.approx(50.0 * factor, rel=1e-9)
    # the rescaled older part keeps the older series' own month-to-month shape
    assert out.pct_change().loc["2010-02-28"] == pytest.approx(51 / 50 - 1)


def test_splice_backwards_needs_overlap():
    a = pd.Series([1.0, 2.0], index=idx("2020-01-31", 2))
    b = pd.Series([1.0, 2.0], index=idx("2010-01-31", 2))
    with pytest.raises(ValueError):
        cpi.splice_backwards(a, b)


def test_read_cpi_csv_normalises_dates_and_ignores_unknown_columns(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("Date,General,Education,Foo\n2024-03,150,160,1\n2024-04-15,151,162,2\n")
    df = cpi.read_cpi_csv(p)
    assert list(df.columns) == ["general", "education"]
    assert list(df.index) == [pd.Timestamp("2024-03-31"), pd.Timestamp("2024-04-30")]


def test_read_cpi_csv_requires_known_columns(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("date,foo\n2024-03,1\n")
    with pytest.raises(ValueError):
        cpi.read_cpi_csv(p)


def test_build_cpi_reports_missing_subindices():
    gl = pd.Series(np.arange(100.0, 130.0), index=pd.date_range("2010-01-01", periods=30, freq="MS"))
    df, notes = cpi.build_cpi(gl, None, None)
    assert list(df.columns) == ["general"]
    assert any("education: NOT AVAILABLE" in n for n in notes)


def test_build_cpi_links_older_to_mospi_and_general_to_long_series():
    gl = pd.Series(np.arange(100.0, 190.0), index=pd.date_range("2008-01-01", periods=90, freq="MS"))
    mospi = pd.DataFrame(
        {"general": np.arange(300.0, 312.0), "education": np.arange(400.0, 412.0)},
        index=idx("2013-01-31", 12),
    )
    older = pd.DataFrame({"education": np.arange(50.0, 80.0)}, index=idx("2011-01-31", 30))
    df, notes = cpi.build_cpi(gl, mospi, older)
    assert df["general"].first_valid_index() == pd.Timestamp("2008-01-31")
    assert df["education"].first_valid_index() == pd.Timestamp("2011-01-31")
    assert df["general"]["2013-01-31":"2013-12-31"].equals(mospi["general"])
    assert any("older index" in n for n in notes)


def test_parse_mospi_records_maps_series():
    recs = [
        {"d": "2024-03-01", "s": "Education", "v": "160.5"},
        {"d": "2024-03-01", "s": "Ignored", "v": "1"},
        {"d": "2024-03-01", "s": "General", "v": "150"},
    ]
    df = cpi.parse_mospi_records(recs, "d", "s", "v", {"Education": "education", "General": "general"})
    assert df.loc["2024-03-31", "education"] == 160.5 and "Ignored" not in df.columns


def _esk_rows(base, series, dates, divisions, start=100.0, step=1.0, extra_group=True):
    rows = []
    for k, (y, m) in enumerate(dates):
        for d in divisions:
            rows.append(dict(base_year=base, series=series, year=y, month=m, state="All India", sector="Combined",
                             division=d, group=None, index=start + step * k))
        if extra_group:   # a group-level row that must be ignored
            rows.append(dict(base_year=base, series=series, year=y, month=m, state="All India", sector="Combined",
                             division="Health", group="Medicines", index=999.0))
        rows.append(dict(base_year=base, series=series, year=y, month=m, state="Delhi", sector="Combined",
                         division="Health", group=None, index=555.0))
    return rows


def test_read_esankhyiki_filters_and_maps(tmp_path):
    divs = ["CPI (General)", "Education services", "Health", "Housing, water, electricity, gas and other fuels"]
    p = tmp_path / "a.csv"
    pd.DataFrame(_esk_rows(2024, "Current", [(2025, "January"), (2025, "February")], divs)).to_csv(p, index=False)
    df = cpi.read_esankhyiki([p])
    assert list(df.columns) == ["general", "education", "health", "housing"]
    assert list(df.index) == [pd.Timestamp("2025-01-31"), pd.Timestamp("2025-02-28")]
    assert df["health"].tolist() == [100.0, 101.0]          # group-level and Delhi rows ignored


def test_read_esankhyiki_joins_back_and_current_and_chains_base_years(tmp_path):
    divs = ["CPI (General)", "Health"]
    cur = pd.DataFrame(_esk_rows(2024, "Current", [(2025, "January"), (2025, "February")], divs, start=100))
    back = pd.DataFrame(_esk_rows(2024, "Back", [(2024, "November"), (2024, "December"), (2025, "January")], divs, start=98))
    old = pd.DataFrame(_esk_rows(2012, "Current", [(2024, "December"), (2025, "January")], divs, start=200, step=2))
    paths = []
    for i, f in enumerate([cur, back, old]):
        paths.append(tmp_path / f"f{i}.csv")
        f.to_csv(paths[-1], index=False)
    df = cpi.read_esankhyiki(paths[:2])
    assert len(df) == 4 and df["general"].iloc[2] == 100.0          # "Current" wins the overlapping Jan 2025
    chained = cpi.read_esankhyiki(paths)
    assert chained["general"].loc["2025-01-31"] == 100.0           # newest base year never rescaled
    assert chained["general"].loc["2024-11-30"] == 98.0            # base-2024 Back series fills Nov 2024


def test_fill_gaps_interpolates_log_linearly_and_respects_max_gap():
    idx = pd.date_range("2020-01-31", periods=8, freq="ME")
    s = pd.Series([100, 110, np.nan, np.nan, 133.1, 140, np.nan, 160], index=idx, name="housing")
    out, n = cpi.fill_gaps(s.dropna())
    assert n == 3 and len(out) == 8
    assert out.iloc[2] == pytest.approx(110 * 1.21 ** (1 / 3)) and out.iloc[3] == pytest.approx(110 * 1.21 ** (2 / 3))
    out2, n2 = cpi.fill_gaps(s.dropna(), max_gap=1)
    assert n2 == 1 and len(out2) == 6                         # the 2-month gap is left alone


def test_read_esankhyiki_base2012_layout(tmp_path):
    rows = []
    for y, m in [(2024, 12), (2025, 1)]:
        for grp, sub, v in [("General", "General-Overall", 190.0), ("Housing", "Housing-Overall", 180.0),
                            ("Miscellaneous", "Education", 170.0), ("Miscellaneous", "Health", 160.0),
                            ("Miscellaneous", "Recreation and Amusement", 1.0)]:
            rows.append(dict(baseyear=2012, year=y, month_code=m, month="x", state="All India", sector="Combined",
                             group=grp, subgroup=sub, index=v + (m == 1)))
    p = tmp_path / "b.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    df = cpi.read_esankhyiki([p])
    assert list(df.columns) == ["general", "education", "health", "housing"]
    assert df["education"].tolist() == [170.0, 171.0]

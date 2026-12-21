import numpy as np
import pandas as pd
import pytest

from src.data.pipeline import Dataset
from src.scenarios.diagnostics import annual_moments, compare_moments, corr_distance
from src.scenarios.joint import augment_debt_proxy, build_joint_monthly


def make_ds():
    idx = pd.date_range("2000-01-31", periods=60, freq="ME")
    rng = np.random.default_rng(0)
    rets = pd.DataFrame(rng.normal(0.01, 0.03, (60, 3)), index=idx, columns=["equity", "debt", "gold"])
    cpi = pd.DataFrame({"general": 100 * np.cumprod(1 + np.full(60, 0.005)),
                        "education": np.nan}, index=idx)
    cpi.loc[idx[:50], "education"] = 100 * np.cumprod(1 + np.full(50, 0.008))   # ends earlier
    src = pd.DataFrame({"equity": "fund", "debt": "fund", "gold": "fund"}, index=idx)
    src.loc[idx[:24], "debt"] = "proxy"
    fund = rets["debt"].copy()
    fund.iloc[:24] = np.nan
    proxy = pd.Series(0.005 + rng.normal(0, 0.0005, 60), index=idx)
    ds = Dataset(rets, src, pd.DataFrame({"debt": fund}), pd.DataFrame({"debt": proxy}), cpi, pd.DataFrame(), pd.DataFrame())
    return ds


def test_joint_uses_common_months_and_names_columns():
    ds = make_ds()
    J = build_joint_monthly(ds, ["general"])
    assert list(J.columns) == ["equity", "debt", "gold", "infl_general"]
    assert len(J) == 59 and J["infl_general"].iloc[0] == pytest.approx(0.005)
    J2 = build_joint_monthly(ds, ["general", "education"])
    assert J2.index.max() == ds.cpi_monthly["education"].last_valid_index()


def test_train_window_and_errors():
    ds = make_ds()
    J = build_joint_monthly(ds, train_start="2001-01", train_end="2003-12-15")
    assert J.index.min() == pd.Timestamp("2001-01-31") and J.index.max() == pd.Timestamp("2003-12-31")
    with pytest.raises(ValueError):
        build_joint_monthly(ds, ["nope"])
    with pytest.raises(ValueError):
        build_joint_monthly(ds, train_start="2030-01")


def test_augment_debt_adds_noise_only_in_proxy_months():
    ds = make_ds()
    J = build_joint_monthly(ds)
    J2, sd = augment_debt_proxy(J, ds, seed=1)
    proxy_months = ds.source["debt"].reindex(J.index).eq("proxy")
    assert sd > 0
    assert (J2.loc[~proxy_months, "debt"] == J.loc[~proxy_months, "debt"]).all()
    assert (J2.loc[proxy_months, "debt"] != J.loc[proxy_months, "debt"]).all()
    assert J2.drop(columns="debt").equals(J.drop(columns="debt"))


def test_moment_tables(joint):
    m = annual_moments(joint)
    assert list(m.columns) == ["mean", "std", "skew", "ex_kurt", "q05", "q95"]
    tab = compare_moments({"sim": joint * 1.0}, joint)
    assert set(tab.index.get_level_values("source")) == {"historical", "sim"}
    assert corr_distance(joint, joint) == 0.0


def test_spread_mode_keeps_long_sample_and_imputes_pre_history():
    ds = make_ds()
    ds.cpi_monthly.loc[ds.cpi_monthly.index[:30], "education"] = np.nan        # education starts at month 30
    J = build_joint_monthly(ds, ["general", "education"], subindex="spread", seed=1)
    assert J.index.min() == build_joint_monthly(ds, ["general"]).index.min()   # sample not cut
    assert J["infl_education"].notna().all()
    obs = ds.cpi_monthly["education"].pct_change(fill_method=None)
    late = J.index[J.index >= obs.first_valid_index()][1:]
    late = [m for m in late if not np.isnan(obs[m])]
    assert np.allclose(J.loc[late, "infl_education"], obs[late])               # observed months untouched
    # constant 0.8% vs 0.5% general -> spread 0.3pp, so imputed months are general + 0.003
    early = J.index[: 25]
    assert np.allclose(J.loc[early, "infl_education"] - J.loc[early, "infl_general"], 0.003, atol=1e-9)


def test_impute_spread_excludes_artefact_months_from_pool():
    from src.scenarios.joint import impute_spread
    idx = pd.date_range("2000-01-31", periods=40, freq="ME")
    g = pd.Series(0.005, index=idx)
    sub = pd.Series(np.nan, index=idx, name="housing")
    sub.iloc[20:] = 0.006
    sub.iloc[25] = 0.06                                            # artefact: spread 5.5pp
    out, n = impute_spread(g, sub, seed=3)
    assert n == 20
    assert np.allclose((out.iloc[:20] - 0.005), 0.001)             # never draws the artefact

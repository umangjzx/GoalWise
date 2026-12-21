import numpy as np
import pandas as pd
import pytest


@pytest.fixture(scope="session")
def joint():
    """Synthetic monthly [equity, debt, gold, infl_general] with realistic scale and some correlation."""
    rng = np.random.default_rng(123)
    mean = np.array([0.010, 0.0065, 0.009, 0.005])
    sd = np.array([0.055, 0.005, 0.04, 0.007])
    corr = np.array([[1, 0.15, -0.1, 0.0], [0.15, 1, 0.0, 0.1], [-0.1, 0.0, 1, 0.05], [0.0, 0.1, 0.05, 1]])
    cov = corr * np.outer(sd, sd)
    X = rng.multivariate_normal(mean, cov, size=300)
    idx = pd.date_range("2000-10-31", periods=300, freq="ME")
    return pd.DataFrame(X, index=idx, columns=["equity", "debt", "gold", "infl_general"])

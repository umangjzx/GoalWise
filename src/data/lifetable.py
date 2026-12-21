"""Indian SRS abridged life tables -> single-year mortality, survival and death-age sampling.

Input CSV columns: ``sex, age_start, age_end, qx, source`` where ``qx`` is the probability of
dying within the age interval ``[age_start, age_end]`` (inclusive, in whole years) given alive at
``age_start``. Leave ``age_end`` empty for the open-ended last group (e.g. 85+). Lines starting
with ``#`` are comments. Within an interval the hazard is assumed constant; the open-ended
group is extended to ``max_age`` with a Gompertz hazard fitted to the last intervals.

A table whose ``source`` column contains ``PLACEHOLDER`` is flagged ``is_placeholder`` so that
results built on it can be labelled as such.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LifeTable:
    """Single-year mortality ``qx[a]`` = P(die during age a | alive at exact age a), a = 0..max_age."""

    sex: str
    qx: np.ndarray
    is_placeholder: bool = False

    @property
    def max_age(self) -> int:
        return len(self.qx) - 1

    def survival_curve(self, age: int) -> np.ndarray:
        """``S[k]`` = P(alive at exact age ``age + k`` | alive at ``age``), k = 0..max_age-age+1."""
        q = self.qx[age:]
        return np.concatenate([[1.0], np.cumprod(1.0 - q)])

    def survival(self, age: int, years: int) -> float:
        """P(alive ``years`` years from now | alive at ``age``)."""
        curve = self.survival_curve(age)
        return float(curve[years]) if years < len(curve) else 0.0

    def expected_remaining_life(self, age: int) -> float:
        """Expected years lived from ``age`` (curtate: counts whole years survived)."""
        return float(self.survival_curve(age)[1:].sum())

    def sample_death_age(self, age: int, rng: np.random.Generator, size: int = 1) -> np.ndarray:
        """Draw the age *during which* death occurs, given alive at exact ``age``."""
        curve = self.survival_curve(age)
        pmf = curve[:-1] * self.qx[age:]               # die in year k
        cdf = np.cumsum(pmf)
        cdf[-1] = 1.0
        u = rng.random(size)
        return age + np.searchsorted(cdf, u, side="right")


def _expand_intervals(df: pd.DataFrame, max_age: int) -> np.ndarray:
    df = df.sort_values("age_start")
    qx = np.zeros(max_age + 1)
    mids, loghaz = [], []
    for _, row in df.iterrows():
        a0 = int(row["age_start"])
        open_ended = pd.isna(row["age_end"])
        if open_ended:
            if len(mids) >= 2:
                slope, intercept = np.polyfit(mids[-3:], loghaz[-3:], 1)
            else:
                slope, intercept = 0.09, np.log(max(row["qx"], 1e-6)) - 0.09 * a0
            slope = max(slope, 0.02)
            ages = np.arange(a0, max_age + 1)
            h = np.exp(intercept + slope * ages)
            qx[a0 : max_age + 1] = 1.0 - np.exp(-h)
            break
        a1 = int(row["age_end"])
        width = a1 - a0 + 1
        q = float(np.clip(row["qx"], 0.0, 0.999999))
        h = -np.log1p(-q) / width
        qx[a0 : a1 + 1] = 1.0 - np.exp(-h)
        mids.append((a0 + a1) / 2.0)
        loghaz.append(np.log(h) if h > 0 else -20.0)
    qx[max_age] = 1.0                                  # nobody survives past max_age
    return np.clip(qx, 0.0, 1.0)


def read_life_table(path: Path, sex: str = "total", max_age: int = 110) -> LifeTable:
    """Load one sex's table from the abridged CSV and expand it to single years."""
    path = Path(path)
    df = pd.read_csv(path, comment="#")
    df.columns = [c.strip().lower() for c in df.columns]
    missing = {"sex", "age_start", "age_end", "qx"} - set(df.columns)
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")
    df["sex"] = df["sex"].astype(str).str.strip().str.lower()
    sub = df[df["sex"] == sex.lower()]
    if sub.empty:
        raise ValueError(f"No rows for sex '{sex}' in {path}; available: {sorted(df['sex'].unique())}")
    placeholder = "source" in df.columns and sub["source"].astype(str).str.contains("PLACEHOLDER").any()
    if placeholder:
        log.warning("Life table %s (%s) is a PLACEHOLDER - do not report results built on it", path.name, sex)
    return LifeTable(sex=sex.lower(), qx=_expand_intervals(sub, max_age), is_placeholder=bool(placeholder))

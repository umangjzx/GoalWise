"""Write a SYNTHETIC placeholder life table in the SRS abridged layout.

The numbers come from a Gompertz-Makeham curve and are NOT Indian data. Replace the output file
with the real SRS abridged life table (same columns) before reporting any results.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "lifetable" / "life_table_srs_placeholder.csv"

# (A, B, c): hazard(x) = A + B * exp(c * x); chosen to give e0 of roughly 66 (male) / 69 (female)
PARAMS = {"male": (0.0030, 0.000032, 0.100), "female": (0.0024, 0.000020, 0.105)}
GROUPS = [(0, 0), (1, 4)] + [(a, a + 4) for a in range(5, 85, 5)] + [(85, None)]


def interval_qx(a0: int, a1: int, p: tuple[float, float, float]) -> float:
    A, B, c = p
    ages = np.linspace(a0, a1 + 1, 200)
    haz = A + B * np.exp(c * ages)
    cum = np.trapezoid(haz, ages)
    return float(1.0 - np.exp(-cum))


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# PLACEHOLDER - synthetic Gompertz-Makeham values, NOT Indian SRS data. Replace before use.",
        "sex,age_start,age_end,qx,source",
    ]
    for sex, p in PARAMS.items():
        for a0, a1 in GROUPS:
            if a1 is None:
                q = interval_qx(a0, 109, p)
                lines.append(f"{sex},{a0},,{q:.6f},PLACEHOLDER-synthetic")
            else:
                lines.append(f"{sex},{a0},{a1},{interval_qx(a0, a1, p):.6f},PLACEHOLDER-synthetic")
    # 'total' = simple average of the two sexes' interval probabilities
    n = len(GROUPS)
    male = lines[2 : 2 + n]
    female = lines[2 + n : 2 + 2 * n]
    for m, f in zip(male, female):
        _, a0, a1, qm, _ = m.split(",")
        qf = f.split(",")[3]
        lines.append(f"total,{a0},{a1},{(float(qm) + float(qf)) / 2:.6f},PLACEHOLDER-synthetic")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    sys.exit(main())

"""Extract the India (all residence) abridged life table from an ORGI SRS report PDF into the CSV the loader reads.

    python scripts/extract_srs_lifetable.py data/raw/lifetable/SRS-Abridged_Life_Tables_2020-2024.pdf 2020-24 \
        data/raw/lifetable/life_table_srs_2020_24.csv --catalog 47148 --published 2026-05

Finds the page headed "India, <period>", reads the first block (before the "Rural" block) and writes rows for total, male and female:
``sex, age_start, age_end, qx, source``. The 85+ row has no qx in the report, so it is left open-ended (the loader extends it with a
fitted Gompertz hazard). Needs ``pdfplumber`` (only for this script, not for the app). Checks the life expectancy at birth it read
against ``--e0 total,male,female`` when given.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path


def parse(text: str, period: str) -> list[dict]:
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip().startswith("India,") and period in ln)
    out: list[dict] = []
    for ln in lines[start + 1:]:
        if ln.strip().startswith("Rural"):
            break
        # the 2016-20 report prints one row as "80+85" instead of "80-85", so accept either separator
        m = re.match(r"^(\d+)[-+](\d+)\s+(.*)$", ln.strip()) or re.match(r"^(85)\+\s+(.*)$", ln.strip())
        if not m:
            continue
        a = int(m.group(1))
        b = int(m.group(2)) if m.lastindex == 3 else None
        vals = (m.group(3) if m.lastindex == 3 else m.group(2)).split()
        if len(vals) != 12:
            raise ValueError(f"expected 12 values in row {ln!r}")
        for k, sex in enumerate(("total", "male", "female")):
            q, _l, _L, e = vals[4 * k:4 * k + 4]
            out.append(dict(sex=sex, age_start=a, age_end=None if b is None else b - 1,
                            qx=None if q.startswith(".") else float(q), e=float(e)))
    return out


def main() -> None:
    import pdfplumber
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("period", help="e.g. 2020-24")
    ap.add_argument("out", type=Path)
    ap.add_argument("--catalog", default="?")
    ap.add_argument("--published", default="?")
    ap.add_argument("--e0", default=None, help="published life expectancy at birth: total,male,female")
    a = ap.parse_args()
    with pdfplumber.open(a.pdf) as pdf:
        page = next(p for p in pdf.pages if (p.extract_text() or "").lstrip().startswith(f"India, {a.period}") and "Rural" in (p.extract_text() or ""))
        rows = parse(page.extract_text(), a.period)
    e0 = {r["sex"]: r["e"] for r in rows if r["age_start"] == 0}
    if a.e0:
        for sex, want in zip(("total", "male", "female"), map(float, a.e0.split(","))):
            assert abs(e0[sex] - want) < 0.05, (sex, e0[sex], want)
    tag = f"SRS-{a.period}-India"
    lines = [
        f"# SRS Based Abridged Life Tables {a.period}, India, all residence (ORGI, Office of the Registrar General & Census Commissioner, India, published {a.published}).",
        f"# Source file: {a.pdf.name} (censusindia.gov.in catalog {a.catalog}), table 'India, {a.period}', first block (Total residence). nqx = probability of dying in [x, x+n).",
        "# The 85+ group has no nqx in the report; it is left open-ended so the loader extends it with a fitted Gompertz hazard.",
        "sex,age_start,age_end,qx,source",
    ]
    for sex in ("total", "male", "female"):
        for r in (x for x in rows if x["sex"] == sex):
            lines.append(f"{sex},{r['age_start']},{'' if r['age_end'] is None else r['age_end']},{'1.0' if r['qx'] is None else format(r['qx'], '.5f')},{tag}")
    a.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {a.out} ({len(rows)} rows); e0 read: " + ", ".join(f"{k} {v}" for k, v in e0.items()))


if __name__ == "__main__":
    main()

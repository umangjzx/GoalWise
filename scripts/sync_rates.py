"""Keep the rates the app shows in step with ``data/rates.yaml`` and report what needs another look.

    python scripts/sync_rates.py            # write web/lib/rates.ts from the YAML, then print the report
    python scripts/sync_rates.py --check    # write nothing; exit 1 if rates.ts is out of date or any rate is past its review date

The report lists rates past their review date (for example the PPF rate after 31 December, EPF after 31 March), how old the
simulation data is, and which rates were read on the issuing body's own page and which only through news or advice sites.
It does not download anything: policy rates have no stable machine-readable source, so an update is a person reading the
notification and editing ``data/rates.yaml`` (value, as_of, valid_to, source, url, status).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.rates import data_as_of, load_rates, public, stale   # noqa: E402

TS = ROOT / "web" / "lib" / "rates.ts"


def render(rates: dict) -> str:
    pub = public(rates)
    body = json.dumps(pub, indent=2, ensure_ascii=False)
    return (
        "// GENERATED from data/rates.yaml by scripts/sync_rates.py. Do not edit by hand.\n\n"
        "export interface RateEntry {\n"
        "  value: number;\n  label: string;\n  kind: \"policy\" | \"assumption\";\n  status: \"official\" | \"secondary\" | \"assumption\";\n"
        "  as_of: string;\n  valid_to?: string;\n  period: string;\n  source: string;\n  url?: string;\n}\n\n"
        f"export const RATES = {body} as const satisfies Record<string, RateEntry>;\n\n"
        "export type RateKey = keyof typeof RATES;\n"
        "/** A rate as a percent string, e.g. 0.071 -> \"7.1%\". */\n"
        "export const ratePct = (k: RateKey): string => `${parseFloat((RATES[k].value * 100).toFixed(2))}%`;\n"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    rates = load_rates()
    want = render(rates)
    in_sync = TS.exists() and TS.read_text(encoding="utf-8") == want
    if not a.check and not in_sync:
        TS.write_text(want, encoding="utf-8")
        in_sync = True
        print(f"wrote {TS.relative_to(ROOT)}")
    problems = [] if in_sync else [f"{TS.relative_to(ROOT)} is out of date: run python scripts/sync_rates.py"]

    today = date.today()
    print(f"\nRates ({len(rates)}), checked against {today}:")
    for k, e in rates.items():
        tag = {"official": "official page", "secondary": "news/advice site", "assumption": "assumption"}[e["status"]]
        print(f"  {k:32s} {e['value']!s:>9}  as of {e['as_of']}  [{tag}]  {e['period']}")
    old = stale(rates, today)
    for k, why in old:
        problems.append(f"{k}: {why}")
    sec = [k for k, e in rates.items() if e["status"] == "secondary"]
    if sec:
        print(f"\nNot read on the issuing body's own page (confirm with the source or an adviser): {', '.join(sec)}")

    d = data_as_of()
    print(f"\nSimulation data: returns to {d['returns_to']}, inflation to {d['inflation_to']}, life table {d['life_table']}")
    for name, month in (("returns", d["returns_to"]), ("inflation", d["inflation_to"])):
        if month is None:
            problems.append(f"{name} series not found under data/processed (run python scripts/stage1_report.py)")
        else:
            y, m = map(int, month.split("-"))
            months = (today.year - y) * 12 + (today.month - m)
            if months > 4:
                problems.append(f"{name} data ends {month}, {months} months ago: run python scripts/refresh_data.py")

    if problems:
        print("\nNeeds attention:")
        for p in problems:
            print(f"  - {p}")
    else:
        print("\nEverything is within its review date.")
    return 1 if (a.check and problems) else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Refresh the simulation data from the live fund price service, safely.

    python scripts/refresh_data.py            # download, check, and swap the new tables in if every check passes
    python scripts/refresh_data.py --dry-run  # download and check only; change nothing

Run it monthly, a few days after month end (fund prices for the last day of the month are published the next business day).
If any check fails the old data stays exactly as it was and the exit code is 2. A successful swap keeps the previous
files in data/backups/ and writes data/processed/manifest.json. Restart the API afterwards so it loads the new data.
Inflation is not downloaded: put new MoSPI tables in data/raw/cpi by hand and run stage1_report.py --offline.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.refresh import RefreshError, refresh_data   # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="check only; write nothing")
    a = ap.parse_args()
    try:
        r = refresh_data(dry_run=a.dry_run)
    except RefreshError as exc:
        print(f"REFRESH STOPPED, existing data kept: {exc}")
        return 2
    verb = {"updated": "Data updated.", "unchanged": "Data already up to date.", "checked": "Checked (dry run, nothing written)."}[r["status"]]
    print(verb)
    print(f"  version {r['version']}  (was {r['previous_version'] or 'none'})")
    print(f"  market returns to {r['returns_to']}, inflation to {r['inflation_to']}, {r['months']} months")
    print("  newest fund price:", ", ".join(f"{k} {v}" for k, v in r["funds"].items()))
    if r["new_months"]:
        print(f"  new months: {', '.join(r['new_months'])}")
    if r["revised_months"]:
        print(f"  {r['revised_months']} existing month(s) were revised (largest change {r['max_revision'] * 100:.2f} percentage points)")
    if r.get("would_change"):
        print("  a real run would swap these in")
    if r.get("backup"):
        print(f"  previous files kept in {r['backup']}")
    for w in r["warnings"]:
        print(f"  note: {w}")
    print(f"  {r['inflation_note']}")
    if r["status"] == "updated":
        print("Restart the API so it loads the new data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

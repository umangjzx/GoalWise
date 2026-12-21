"""Summarise results/feedback.jsonl: for each page, how many people found the result clear, would act on it, and what they wrote.

    python scripts/summarise_feedback.py            # reads results/feedback.jsonl
    python scripts/summarise_feedback.py other.jsonl

Each line holds only the page, two answers, an optional comment and a time. A handful of answers is a list of problems to look at,
not a statistic: report the counts as counts ("3 of 5 said partly"), never as percentages.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

PAGES = {"quick": "Quick Check", "loan": "Education loan", "prepay": "Prepay vs invest", "lump": "Lump sum vs SIP", "plan": "Full plan"}


def main(path: Path) -> None:
    if not path.exists():
        print(f"No feedback yet ({path}).")
        return
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    by_page: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_page[r["page"]].append(r)
    print(f"{len(rows)} answers in total\n")
    for page, label in PAGES.items():
        rs = by_page.get(page, [])
        if not rs:
            continue
        clear = Counter(r["clear"] for r in rs)
        act = Counter(r["would_act"] for r in rs if r.get("would_act"))
        print(f"{label}: {len(rs)} answers")
        print(f"  clear:     yes {clear['yes']}, partly {clear['partly']}, no {clear['no']}")
        print(f"  would act: yes {act['yes']}, maybe {act['maybe']}, no {act['no']}")
        for r in rs:
            if r.get("comment"):
                print(f"  - [{r['clear']}] {r['comment']}")
        print()


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results" / "feedback.jsonl")

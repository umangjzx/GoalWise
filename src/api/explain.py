"""Explain a finished plan in plain words, without letting a language model change a single figure.

1. ``build_facts`` writes the facts of the result as short sentences, with the numbers already formatted.
2. ``template_text`` joins them into a summary: no model involved, always correct.
3. ``explain`` may ask a local model to reword that summary more warmly (or in Hindi). Its answer is accepted only if
   every number in it appears in the facts and it gives no advice and no promise; otherwise the template is shown instead
   and the reason is reported. Only digits are checked, so the model is told to write numbers as digits.
"""
from __future__ import annotations

import re
import time
from typing import Any

from .intake import rupees
from .llm import LLM, LLMError

ON_TRACK = 0.9            # the same line the results page uses
DISCLAIMER = "These figures come from simulations on past Indian market and inflation data. They are not guarantees and not investment advice."
MAX_WORDS = 230

SYSTEM = (
    "You rewrite the results of a household financial plan for someone with no finance background. "
    "Use only the facts you are given. Copy every number exactly as written; never calculate, round, convert or add a number. "
    "Do not tell the person what to do or what to buy, do not recommend, and do not promise any outcome. "
    "Write 4 to 7 short sentences in plain words, with numbers as digits. Do not use bullet points or headings."
)
HINDI = (" Write the answer in simple Hindi (Devanagari script). Keep all numbers as digits exactly as given, and keep the ₹ sign, "
         "'lakh', 'crore', '%' and the goal names exactly as given, in English: never translate a goal name. Add nothing that is not in the facts.")

_NUM = re.compile(r"\d+(?:\.\d+)?")
_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")
_ADVICE = re.compile(r"\b(you should|you must|i recommend|we recommend|should invest|should buy|should sell|must invest|guarantee[sd]?|"
                     r"will definitely|certainly will|risk[- ]free|sure to)\b|\b(buy|sell)\s+(units|shares|stocks|funds)", re.I)


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def _numbers(text: str) -> set[str]:
    return {m.group(0).rstrip("0").rstrip(".") if "." in m.group(0) else m.group(0) for m in _NUM.finditer(text.translate(_DEVANAGARI).replace(",", ""))}


def build_facts(result: dict) -> list[str]:
    """Short factual sentences, in the order they should be told. Everything is read from the stored result."""
    facts: list[str] = []
    goals = sorted(result.get("goals", []), key=lambda g: -float(g.get("priority", 0)))
    leaves = (result.get("meta") or {}).get("leaves")
    n_on = sum(1 for g in goals if (g.get("p_fully_funded") if g["type"] != "RANDOM" else g.get("p_funded_given_needed", 1)) >= ON_TRACK)
    head = f"The plan looks at {len(goals)} goal{'s' if len(goals) != 1 else ''}"
    if leaves:
        head += f" across {leaves} simulated futures of markets and inflation"
    facts.append(head + f". {n_on} of them {'is' if n_on == 1 else 'are'} fully funded in at least {round(ON_TRACK * 100)}% of those futures.")
    for g in goals:
        if g["type"] == "RANDOM":
            p = float(g.get("p_funded_given_needed", 1.0))
            facts.append(f"{g['goal']} (a possible event, priority {g['priority']:g}): if it happens, it is fully covered in {_pct(p)} of futures.")
        else:
            p = float(g["p_fully_funded"])
            line = f"{g['goal']} (priority {g['priority']:g}): fully funded in {_pct(p)} of futures"
            rest = 100 - round(100 * p)
            tail = f" In the other {rest}% of futures it falls short." if rest > 0 else ""
            facts.append(line + (", which is on track." if p >= ON_TRACK else f", which is below the {round(ON_TRACK * 100)}% line.") + tail)
    fs = result.get("first_stage") or {}
    split = fs.get("asset_split") or {}
    if split and fs.get("invest_now"):
        facts.append(f"This year the plan puts {rupees(fs['invest_now'])} to work: {_pct(split.get('equity', 0))} in equity, "
                     f"{_pct(split.get('debt', 0))} in debt and {_pct(split.get('gold', 0))} in gold. Treat this as a range, not an exact answer.")
    order = [g for g in result.get("give_way", []) if float(g.get("tail_mean_shortfall", 0)) > 0.0]
    if order:
        facts.append(f"If markets go badly, {order[0]['goal']} is the goal the plan lets slip first.")
    for w in result.get("warnings", []):
        if "terminal credit" in str(w):                   # about how the model values distant goals: not for a lay reader
            continue
        facts.append(re.sub(r"\s+", " ", str(w)).strip())
    return facts


def template_text(facts: list[str]) -> str:
    return " ".join(facts)


def check_output(text: str, facts: list[str], names: list[str] | None = None) -> str | None:
    """None when the text is acceptable, otherwise the reason it was rejected. ``names`` (goal names) must appear exactly as written:
    a model translating them can change their meaning (a 'Child marriage' fund became the term for the social practice)."""
    allowed = _numbers(" ".join(facts))
    extra = sorted(_numbers(text) - allowed)
    if extra:
        return f"it contained numbers that are not in the results ({', '.join(extra[:4])})"
    if _ADVICE.search(text):
        return "it gave advice or a promise"
    lost = [n for n in names or [] if n.casefold() not in text.casefold()]
    if lost:
        return f"it changed goal names ({', '.join(lost[:3])})"
    if len(text.split()) > MAX_WORDS:
        return "it was too long"
    if len(text.split()) < 15:
        return "it was too short"
    return None


def explain(result: dict, llm: LLM | None, language: str = "en") -> dict[str, Any]:
    t0 = time.time()
    facts = build_facts(result)
    base = template_text(facts)
    out: dict[str, Any] = dict(text=f"{base} {DISCLAIMER}", source="template", language="en", facts=facts, note=None, model=None)
    if llm is None or language not in ("en", "hi"):
        out["seconds"] = round(time.time() - t0, 1)
        return out
    # The target-corpus fact is left out of what the model sees: in testing two different models rewrote it into nonsense that passed the
    # number check ("a corpus of 133%", "would last 133% of the average lifespan"). It stays in the figures list and the plain summary.
    shown = [f for f in facts if "corpus" not in f.lower()]
    prompt = "Facts:\n" + "\n".join(f"- {f}" for f in shown) + "\n\nWrite the summary now."
    try:
        said = llm.chat(SYSTEM + (HINDI if language == "hi" else ""), prompt, max_tokens=520)
    except LLMError as exc:
        out["note"] = f"The assistant could not be used ({exc}), so the plain summary is shown."
        said = None
    if said is not None:
        why = check_output(said, facts, [g["goal"] for g in result.get("goals", [])] if language == "hi" else None)
        if why is None:
            out.update(text=f"{said.strip()} {DISCLAIMER}" if language == "en" else said.strip() + "\n\n" + DISCLAIMER,
                       source="model", language=language, model=llm.model)
        else:
            out["note"] = f"The assistant's wording was not used because {why}. The plain summary is shown instead."
    out["seconds"] = round(time.time() - t0, 1)
    return out

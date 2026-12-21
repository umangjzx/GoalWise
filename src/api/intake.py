"""Turn a few sentences about a household into a draft plan form, for the person to review.

A small local model does the reading, but it is never trusted with a number:

* every amount, age and year it returns must be found in the person's own text (read with plain pattern matching),
  otherwise it is dropped and listed under "please check";
* the retirement age and whether the saving is monthly or yearly are read with patterns first, because small models
  often miss them;
* goal priorities, inflation type and postponement rules come from the goal type, not from the model;
* anything the text does not say is either left for the person to fill in or filled with a default that is listed
  under "assumed".

Nothing is solved here: the draft only fills the form, and the person reviews it before running anything.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date
from typing import Any

from .llm import LLM, LLMError
from .schemas import PlanRequest

MAX_TEXT = 1500

KINDS = ["education", "home", "marriage", "car", "medical", "other"]

SCHEMA: dict = {
    "type": "object",
    "properties": {
        "age": {"type": ["integer", "null"]},
        "saving_amount": {"type": ["number", "null"]},
        "saving_period": {"type": ["string", "null"], "enum": ["month", "year", None]},
        "saving_growth_percent": {"type": ["number", "null"]},
        "equity_now": {"type": ["number", "null"]},
        "debt_now": {"type": ["number", "null"]},
        "gold_now": {"type": ["number", "null"]},
        "savings_now": {"type": ["number", "null"]},
        "retire_age": {"type": ["integer", "null"]},
        "retirement_monthly_need": {"type": ["number", "null"]},
        "goals": {"type": "array", "maxItems": 8, "items": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": KINDS},
            "label": {"type": ["string", "null"]},
            "amount": {"type": ["number", "null"]},
            "years_from_now": {"type": ["integer", "null"]},
            "calendar_year": {"type": ["integer", "null"]},
        }, "required": ["kind", "label", "amount", "years_from_now", "calendar_year"]}},
    },
    "required": ["age", "saving_amount", "saving_period", "saving_growth_percent", "equity_now", "debt_now", "gold_now",
                 "savings_now", "retire_age", "retirement_monthly_need", "goals"],
}

SYSTEM = (
    "You read a short description of an Indian household's finances and goals and fill in a form. "
    "Copy only what the text says. Use null for anything it does not say. Never guess and never calculate. "
    "Amounts are plain rupees: 1 lakh = 100000, 1 crore = 10000000, 1k = 1000. "
    "saving_amount is what they can save or invest regularly, with saving_period 'month' or 'year' as the text says. "
    "equity_now is money already in mutual funds or shares, debt_now is fixed deposits, PPF, EPF or bonds, gold_now is gold, "
    "and savings_now is existing savings whose type is not stated. "
    "These four fields are only money they ALREADY have saved or invested. Money they plan to set aside for a goal, loan payments "
    "such as an EMI, and debts they owe are not savings: leave those out. "
    "retire_age is the age at which they want to stop working. Retirement is not a goal entry. "
    "Each goal entry is one separate goal with its own amount: education (children's schooling or college), home (house, "
    "down payment, renovation), marriage, car, medical (health emergency money), other. "
    "years_from_now is only for 'in N years'; calendar_year only for a stated year such as 2032."
)

EXAMPLE = (
    "I am 34 and my wife and I can put away about 50k per month, and we have 6 lakh in fixed deposits. "
    "Our son starts college in 7 years and we expect it to cost 25 lakh. I'd like to retire at 58.",
    json.dumps({"age": 34, "saving_amount": 50000, "saving_period": "month", "saving_growth_percent": None, "equity_now": None,
                "debt_now": 600000, "gold_now": None, "savings_now": None, "retire_age": 58, "retirement_monthly_need": None,
                "goals": [{"kind": "education", "label": None, "amount": 2500000, "years_from_now": 7, "calendar_year": None}]}),
)

# What each goal kind means to the planner. The model chooses the kind; nothing else about the goal.
GOAL_RULES: dict[str, dict[str, Any]] = {
    "education": dict(name="Child education", type="FIXED", inflation="education", priority=3.0, high_priority=True),
    "home": dict(name="Home down payment", type="FLEXIBLE", inflation="housing", priority=2.0, max_postpone=1, postpone_penalty=0.10),
    "marriage": dict(name="Child marriage", type="FIXED", inflation="general", priority=1.5),
    "car": dict(name="Car", type="FLEXIBLE", inflation="general", priority=1.0, max_postpone=1, postpone_penalty=0.10),
    "other": dict(name="Other goal", type="FIXED", inflation="general", priority=1.0),
}
MEDICAL = dict(name="Medical emergency", type="RANDOM", inflation="health", priority=2.5, high_priority=True, annual_prob=0.05)
DEFAULT_RETIREMENT_YEARLY = 600_000
DEFAULT_MEDICAL = 500_000
DEFAULT_STEP_UP = 0.05

# ------------------------------------------------------------------------------------------------ reading the text
_UNIT = {"cr": 1e7, "crore": 1e7, "crores": 1e7, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5,
         "k": 1e3, "thousand": 1e3, "hazaar": 1e3, "hazar": 1e3, "hajar": 1e3}
_AMOUNT = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|lac|l|k|thousand|hazaar|hazar|hajar)?(?![A-Za-z])", re.I)
_A_UNIT = re.compile(r"\b(?:a|one)\s+(lakh|crore)s?\b", re.I)
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                                     "seventeen eighteen nineteen twenty".split())}
_WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90})
_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")


def _norm(text: str) -> str:
    return text.translate(_DEVANAGARI)


_MULT = {"hundred": 100, "thousand": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7, "crores": 1e7}


def word_numbers(text: str) -> list[tuple[float, float | None]]:
    """Numbers written in words: 'five', 'thirty six', 'fifty thousand', 'ten lakh' -> (value, multiplier or None)."""
    out, toks, i = [], re.findall(r"[a-z]+", text.lower()), 0
    while i < len(toks):
        if toks[i] not in _WORDS:
            i += 1
            continue
        v = _WORDS[toks[i]]
        i += 1
        if v >= 20 and i < len(toks) and toks[i] in _WORDS and 1 <= _WORDS[toks[i]] <= 9:     # 'thirty six'
            v += _WORDS[toks[i]]
            i += 1
        mult = None
        if i < len(toks) and toks[i] in _MULT:
            mult, i = _MULT[toks[i]], i + 1
        out.append((float(v), mult))
    return out


def amounts_in(text: str) -> list[float]:
    """Every figure in the text that could be an amount of money, in rupees ('75k', '20 lakh', '1.5 cr', '₹60,000', 'a lakh')."""
    text, out = re.sub(r"\b(?:rs|inr)\.?\s*", "₹", _norm(text), flags=re.I), []
    for m in _AMOUNT.finditer(text):
        n = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        out.append(n * _UNIT[unit] if unit else n)
    for m in _A_UNIT.finditer(text):
        out.append(_UNIT[m.group(1).lower()])
    out += [v * mult if mult else v for v, mult in word_numbers(text)]
    return out


_ONE_YEAR = re.compile(r"\bnext\s+year\b|\b(?:in|within|after|a)\s+(?:a|one)\s+year\b|\ba\s+year\s+from\s+now\b", re.I)


def integers_in(text: str) -> set[int]:
    """Whole numbers written in the text, in digits or as simple number words ('five', 'sixty'); 'next year' counts as 1."""
    text = _norm(text)
    found = {int(m.group(0)) for m in re.finditer(r"(?<![\d.])\d{1,4}(?![\d.]\d)", text)}
    found |= {int(v) for v, mult in word_numbers(text) if not mult}
    if _ONE_YEAR.search(text):
        found.add(1)
    return found


_NOT_SAVINGS = re.compile(r"\b(?:owe[sd]?|owing|loans?|emis?|credit\s+cards?|debts?|outstanding|borrow\w*|mortgage|aside|back-?up|earmark\w*)\b", re.I)


def not_savings_in(text: str) -> list[float]:
    """Amounts the text ties to a debt or to money kept aside ('owe 2 lakh on a credit card', '40k EMI', 'keep 5 lakh aside'): a model
    that copies one of these into 'savings' has passed the check that the figure is in the text, so it is caught here."""
    text = re.sub(r"\b(?:rs|inr)\.?\s*", "₹", _norm(text), flags=re.I)
    out = []
    for start, end, value in _amount_spans(text):
        before = " ".join(re.split(_SENT_SPLIT + r"|,\s", text[:start])[-1].split()[-5:])
        after = " ".join(re.split(_SENT_SPLIT + r"|,\s", text[end:])[0].split()[:5])
        if _NOT_SAVINGS.search(before) or _NOT_SAVINGS.search(after):
            out.append(value)
    return out


def _grounded_amount(value: float | None, pool: list[float]) -> bool:
    return value is not None and any(abs(value - c) <= max(1.0, 0.005 * c) for c in pool)


_RETIRE = [re.compile(p, re.I) for p in (
    r"retire\w*\s+(?:at|by|when\s+(?:i|we)\s+(?:am|are|turn|reach)|around|near)?\s*(?:the\s+)?(?:age\s+(?:of\s+)?)?(\d{2})\b",
    r"\b(?:at|by)\s+(?:age\s+)?(\d{2})\s*(?:years?)?\s*(?:,|\.|\s)*\s*(?:to\s+)?retire",
    r"retirement\s+(?:at|age(?:\s+of)?)\s+(\d{2})\b")]
_MONTH = re.compile(r"(?:per|a|/|each|every)\s*month|monthly|\bp\.?m\b|/\s*mo\b|\bhar\s+mahin[ae]", re.I)
_YEAR = re.compile(r"(?:per|a|/|each|every)\s*(?:year|annum)|yearly|annual|\bp\.?a\b|/\s*yr\b|\bhar\s+(?:saal|sal|varsh)\b", re.I)
_OTHER_ITEMS = re.compile(r"\b(emi|home loan|car loan|education loan|loan|epf|ppf|nps|provident fund|rent)\b", re.I)


_ASSET_WORDS = {
    "equity": r"mutual\s+funds?|mfs?|equity|stocks?|shares|index\s+funds?|etfs?|sips?",
    "debt": r"fixed\s+deposits?|fds?|ppf|epf|bonds?|savings\s+account|debt(?:\s+funds?)?|recurring\s+deposits?",
    "gold": r"gold|sgbs?",
}
_ASSET_RX = {k: re.compile(rf"\b(?:{v})\b", re.I) for k, v in _ASSET_WORDS.items()}
_PERIOD_WORDS = re.compile(r"\b(?:per|every|each|monthly|yearly|annual\w*|a\s+(?:month|year)|p\.?m|p\.?a|har\s+(?:mahin[ae]|saal|sal|varsh))\b|/\s*(?:month|year|mo|yr)\b", re.I)
_SAVE_VERB = re.compile(r"\b(?:invest\w*|save|saving|savings|sips?|put\s+away|put\s+aside|set\s+aside|add|contribute|contribution|spare)\b", re.I)
_SENT_SPLIT = r"[;?!]|(?<!\d)\.|\.(?!\d)"            # a full stop that is not the decimal point in 1.2
_SENT_END = re.compile(_SENT_SPLIT)
_INTO_VERB = re.compile(r"\b(?:put|putting|pay|paying|deposit\w*|transfer\w*|route\w*|direct\w*|channel\w*)\b", re.I)
_TOTAL_CUE = re.compile(r"across|total|altogether|combined|in\s+all|overall|split|including|of\s+which|comprising|made\s+up|mix\s+of|spread|i\.e\.|\(|:", re.I)


def _amount_spans(text: str) -> list[tuple[int, int, float]]:
    """(start, end, rupees) of each figure with a unit or at least four digits, so ages and years are not taken for money."""
    out = []
    for m in _AMOUNT.finditer(text):
        n = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        if unit or n >= 1000:
            out.append((m.start(), m.end(), n * _UNIT[unit] if unit else n))
    return out


def assets_in(text: str) -> dict[str, float]:
    """Money the text says is already held: '8 lakh in mutual funds', '₹10 lakh PPF', '60 lakh, all of it in fixed deposits'.
    A figure followed by a yearly or monthly phrase is a saving habit, not a holding, and is skipped."""
    text = re.sub(r"\b(?:rs|inr)\.?\s*", "₹", _norm(text), flags=re.I)
    spans, found = _amount_spans(text), {"equity": 0.0, "debt": 0.0, "gold": 0.0}
    items: list[tuple[float, str, bool]] = []                 # (rupees, asset class, is this figure followed by a breakdown cue)
    for i, (start, end, value) in enumerate(spans):
        stop = spans[i + 1][0] if i + 1 < len(spans) else len(text)
        seg = text[end:stop]
        m = _SENT_END.search(seg)
        seg = seg[: m.start()] if m else seg
        window = " ".join(seg.split()[:7])
        if _PERIOD_WORDS.search(window):
            continue
        before = " ".join(re.split(_SENT_SPLIT + r"|,\s", text[:start])[-1].split()[-5:])
        if re.match(r"\s*into\b", seg) and (_SAVE_VERB.search(before) or _INTO_VERB.search(before)):      # 'put 20k into SIPs' is a saving habit, not a holding
            continue
        hits = [(rx.search(window), k) for k, rx in _ASSET_RX.items()]
        hits = [(h.start(), k) for h, k in hits if h]
        if hits:
            items.append((value, min(hits)[1], bool(_TOTAL_CUE.search(seg))))
    for i, (value, klass, cue) in enumerate(items):
        if cue and any(len(items[i + 1: i + 1 + n]) == n and abs(sum(p[0] for p in items[i + 1: i + 1 + n]) - value) <= max(1.0, 0.005 * value) for n in (2, 3, 4)):
            continue                                          # '22 lakh across funds and gold (15 lakh equity, 7 lakh gold)': the total is its parts, counted once
        found[klass] += value
    return {k: v for k, v in found.items() if v}


def saving_in(text: str) -> tuple[float, str] | None:
    """The regular saving, when the text names exactly one figure used that way: 'invest 85,000 every month', '3 lakh to invest every year'."""
    text = re.sub(r"\b(?:rs|inr)\.?\s*", "₹", _norm(text), flags=re.I)
    spans, cands = _amount_spans(text), set()
    for start, end, value in spans:
        tail = text[end:]
        m = _SENT_END.search(tail)
        tail = tail[: m.start()] if m else tail
        after = " ".join(tail.split()[:7])
        pm = _PERIOD_WORDS.search(after)
        if not pm:
            pre = " ".join(re.split(_SENT_SPLIT + r"|,\s", text[:start])[-1].split()[-4:])      # this clause only: an earlier figure's 'a month' is not this one's
            pb = _PERIOD_WORDS.search(pre)
            if pb and (_SAVE_VERB.search(after) or _SAVE_VERB.search(pre)):                # the period comes first: 'every month I invest 40k', 'Har mahine 55 hazaar invest kar sakta hoon'
                cands.add((round(value), "month" if re.search(r"month|mahin", pre[pb.start():], re.I) else "year"))
            continue
        seg = after[pm.start():]
        period = "month" if re.search(r"month|mahin|monthly|p\.?m\b|/\s*mo\b", seg, re.I) else "year"
        before = " ".join(re.split(r",\s", text[: end])[-1].split()[-7:])           # this clause only: an earlier 'SIP' is another figure's verb
        head = " ".join(after[: pm.start()].split()[-3:])
        beyond = " ".join(after[pm.end():].split()[:2])                          # '20k/month SIP': the verb can follow the period
        if _SAVE_VERB.search(before) or _SAVE_VERB.search(head) or _SAVE_VERB.search(beyond):
            cands.add((round(value), period))
    return (float(next(iter(cands))[0]), next(iter(cands))[1]) if len(cands) == 1 else None


def retirement_need_in(text: str) -> float | None:
    """Monthly amount wanted after retiring, from the sentence that mentions retiring: 'retire at 58 and spend 80,000 a month'."""
    text = re.sub(r"\b(?:rs|inr)\.?\s*", "₹", _norm(text), flags=re.I)
    for sentence in re.split(_SENT_SPLIT, text):
        if not re.search(r"retire", sentence, re.I):
            continue
        for _, end, value in _amount_spans(sentence):
            m = re.match(r"\s*(?:(?:a|per|/|each|every)\s*month|monthly)", sentence[end:], re.I)
            if m and not _SAVE_VERB.search(re.split(r",\s", sentence[:end])[-1][-40:]) and not _SAVE_VERB.search(" ".join(sentence[end + m.end():].split()[:2])):
                return value
    return None


def retire_age_in(text: str) -> int | None:
    text = _norm(text)
    for rx in _RETIRE:
        m = rx.search(text)
        if m and 40 <= int(m.group(1)) <= 90:
            return int(m.group(1))
    return None


_RETIRE_IN = re.compile(r"retire\w*\s+(?:in|after|within)\s+(?:another\s+|about\s+|around\s+)?(\w+)\s+years?\b", re.I)


def retire_in_years_in(text: str) -> int | None:
    """'I will retire in 15 years' -> 15 (digits or a number word); the age is then the current age plus that."""
    m = _RETIRE_IN.search(_norm(text))
    if not m:
        return None
    w = m.group(1).lower()
    n = int(w) if w.isdigit() else (_WORDS.get(w) if w in _WORDS else None)
    return n if n and 1 <= n <= 40 else None


def recurring_amounts_in(text: str) -> list[float]:
    """Distinct figures the text ties to a period ('30,000 a month', '6 lakh every year'); more than one means the saving is not clear-cut."""
    text = re.sub(r"\b(?:rs|inr)\.?\s*", "₹", _norm(text), flags=re.I)
    out = set()
    for start, end, value in _amount_spans(text):
        tail = re.split(_SENT_SPLIT, text[end:])[0]
        pre = " ".join(re.split(_SENT_SPLIT + r"|,\s", text[:start])[-1].split()[-3:])
        if _PERIOD_WORDS.search(" ".join(tail.split()[:7])) or _PERIOD_WORDS.search(pre):
            out.add(round(value))
    return sorted(float(v) for v in out)


def period_in(text: str) -> str | None:
    """'month' or 'year' only when the text uses one of the two and not both."""
    m, y = bool(_MONTH.search(text)), bool(_YEAR.search(text))
    return "month" if m and not y else "year" if y and not m else None


# ------------------------------------------------------------------------------------------------ formatting
def rupees(n: float) -> str:
    n = float(n)
    if n >= 1e7:
        return f"₹{n / 1e7:.2f}".rstrip("0").rstrip(".") + " crore"
    if n >= 1e5:
        return f"₹{n / 1e5:.2f}".rstrip("0").rstrip(".") + " lakh"
    return f"₹{n:,.0f}"


# ------------------------------------------------------------------------------------------------ the draft
def ask_model(text: str, llm: LLM) -> dict:
    raw = llm.chat(SYSTEM, text, schema=SCHEMA, examples=[EXAMPLE], max_tokens=700)
    try:
        data = json.loads(raw)
    except ValueError:
        raise LLMError("The model's answer could not be read. Try rewording, or fill in the form by hand.") from None
    if not isinstance(data, dict):
        raise LLMError("The model's answer could not be read. Try rewording, or fill in the form by hand.")
    return data


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v >= 0 else None


def _int(v: Any) -> int | None:
    n = _num(v)
    return int(n) if n is not None and n == int(n) else None


def build_draft(text: str, data: dict, today: date | None = None) -> dict:
    """Check the model's reading against the text and turn it into household + goals for the form."""
    today = today or date.today()
    pool, ints = amounts_in(text), integers_in(text)
    check: list[str] = []
    assumed: list[str] = []
    understood: list[str] = []

    def amount(label: str, value: Any) -> float | None:
        v = _num(value)
        if v is None:
            return None
        if v and not _grounded_amount(v, pool):
            check.append(f"The model gave {label} as {rupees(v)}, but that figure is not in your text, so it was left blank.")
            return None
        return v

    def whole(label: str, value: Any, low: int = 0, high: int = 120) -> int | None:
        v = _int(value)
        if v is None:
            return None
        if v not in ints or not low <= v <= high:
            check.append(f"The model gave {label} as {v}, but that number is not in your text, so it was left blank.")
            return None
        return v

    hh: dict[str, Any] = {}
    age = whole("your age", data.get("age"), 18, 80)
    if age is not None:
        hh["age"] = age
        understood.append(f"Age {age}")
    else:
        check.append("Your age was not clear. Set it in Step 1.")

    period = period_in(text) or (data.get("saving_period") if data.get("saving_period") in ("month", "year") else None)
    read = saving_in(text)
    if read is not None:                                  # one clear statement in the text beats the model's reading of it
        saving, period = read
    else:
        saving = amount("what you can save", data.get("saving_amount"))
        regular = recurring_amounts_in(text)
        if len(regular) >= 2:
            check.append("Your text names more than one regular amount (" + " and ".join(rupees(v) for v in regular[:3]) + "), so what you can invest each period may be a combination. Please check it in Step 1.")
    if saving:
        if period is None:
            period = "month"
            assumed.append("It was not clear whether the saving is per month or per year; taken as per month. Please check.")
        yearly = saving * 12 if period == "month" else saving
        hh["surplus"] = round(yearly)
        understood.append(f"Can invest {rupees(saving)} a {period} ({rupees(yearly)} a year)")
    else:
        check.append("How much you can invest each month or year was not clear. Set it in Step 1.")

    growth = _num(data.get("saving_growth_percent"))
    if growth is not None and 0 < growth <= 30 and re.search(rf"(?<![\d.]){re.escape(f'{growth:g}')}\s*%", _norm(text)):
        hh["step_up"] = round(growth / 100, 4)
        understood.append(f"The saving grows {growth:g}% a year")
    else:
        hh["step_up"] = DEFAULT_STEP_UP
        assumed.append(f"Your saving is assumed to grow {DEFAULT_STEP_UP * 100:.0f}% a year (nothing in the text).")

    bad = [v for v in not_savings_in(text) if not any(abs(v - s) < 1 for s in assets_in(text).values())]

    def held(label: str, value: Any) -> float | None:
        v = amount(label, value)
        if v and _grounded_amount(v, bad):
            assumed.append(f"{rupees(v)} sounds like a debt or money kept aside, so it was not counted as savings.")
            return None
        return v

    stated = assets_in(text)                              # holdings the text states plainly are read directly, not left to the model
    labels = {"equity": "money in funds or shares", "debt": "money in deposits or bonds", "gold": "gold"}
    wealth = {cls: stated[cls] if cls in stated else (held(labels[cls], data.get(f"{cls}_now")) or 0.0) for cls in labels}
    unspecified = held("existing savings", data.get("savings_now")) or 0.0
    counted = list(stated.values()) + ([sum(stated.values())] if stated else [])
    if unspecified and any(abs(unspecified - c) <= max(1.0, 0.005 * c) for c in counted):
        unspecified = 0.0                                  # the model restated money the text already placed in a class: do not count it twice
    if unspecified:
        wealth["equity"] += unspecified / 2
        wealth["debt"] += unspecified / 2
        assumed.append(f"Existing savings of {rupees(unspecified)} had no stated type, so half was put in equity and half in debt. Please correct it.")
    hh["initial_wealth"] = {k: round(v) for k, v in wealth.items()}
    total = sum(wealth.values())
    understood.append(f"Existing investments {rupees(total)}" if total else "No existing investments")
    if not total:
        assumed.append("No existing investments were mentioned, so they are set to ₹0.")
    else:
        assumed.append("No purchase prices were given, so the model assumes no unrealised gains and no tax when it sells. Real tax may be higher.")

    goals: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for g in data.get("goals") or []:
        if not isinstance(g, dict) or g.get("kind") not in KINDS:
            continue
        kind = g["kind"]
        base = dict(MEDICAL if kind == "medical" else GOAL_RULES[kind])
        label = (g.get("label") or "").strip()[:40] if kind == "other" else ""
        if label:
            base["name"] = label
        seen[base["name"]] = seen.get(base["name"], 0) + 1
        if seen[base["name"]] > 1:
            base["name"] = f"{base['name']} {seen[base['name']]}"
        amt = amount(f"the amount for {base['name']}", g.get("amount"))
        if kind == "medical":
            base["target"] = amt or DEFAULT_MEDICAL
            if not amt:
                assumed.append(f"Medical emergency: no amount given, so {rupees(DEFAULT_MEDICAL)} is assumed.")
            goals.append(base)
            understood.append(f"{base['name']}: {rupees(base['target'])} if it happens (about 5% chance a year, an assumption)")
            continue
        yrs = whole(f"the timing of {base['name']}", g.get("years_from_now"), 0, 40)
        cal = whole(f"the year for {base['name']}", g.get("calendar_year"), today.year, today.year + 40)
        if yrs is None and cal is not None:
            yrs = cal - today.year
        if not amt or yrs is None:
            check.append(f"{base['name']}: " + ("the amount" if not amt else "the timing") + " was not clear, so the goal was not added. Add it in Step 2.")
            continue
        base["target"], base["year"] = amt, yrs
        goals.append(base)
        understood.append(f"{base['name']}: {rupees(amt)} in {yrs} year{'s' if yrs != 1 else ''}")

    ra = retire_age_in(text)
    if ra is None and age is not None and (n_years := retire_in_years_in(text)):
        ra = age + n_years
        understood.append(f"Retirement at {ra} (your age plus the {n_years} years you said)")
    if ra is None:
        ra = whole("the retirement age", data.get("retire_age"), 40, 90)
    if ra is not None:
        if age is None:
            check.append("A retirement goal needs your age. Set it in Step 1 and add the goal in Step 2.")
        elif not 1 <= ra - age <= 40:
            check.append(f"Retiring at {ra} when you are {age} is outside what the planner can model (1 to 40 years ahead). Adjust it in Step 2.")
        else:
            need = retirement_need_in(text) or amount("the monthly amount you want after retiring", data.get("retirement_monthly_need"))
            yearly = need * 12 if need else float(DEFAULT_RETIREMENT_YEARLY)
            if not need:
                assumed.append(f"Retirement: no monthly amount for after retiring was given, so {rupees(DEFAULT_RETIREMENT_YEARLY)} a year "
                               f"({rupees(DEFAULT_RETIREMENT_YEARLY / 12)} a month, in today's money) is assumed. Change it in Step 2.")
            goals.append(dict(name="Retirement", type="RETIREMENT", inflation="general", priority=3.0, target=round(yearly),
                              year=ra - age, retire_age=ra))
            understood.append(f"Retire at {ra}, living on {rupees(yearly)} a year in today's money")

    if goals:
        assumed.append("Goal priorities were set by type (education and retirement highest). You can change them in Step 2.")
    if not any(g["type"] == "RANDOM" for g in goals):
        assumed.append("No medical-emergency goal was added. Add one in Step 2 if you want money protected for it.")
    other = sorted({m.group(1).lower() for m in _OTHER_ITEMS.finditer(text)})
    if other:
        check.append(f"You mentioned {', '.join(other)}. The draft does not include these; add them in Step 1 if they matter.")

    draft: dict[str, Any] = dict(household=hh, goals=goals, understood=understood, assumed=assumed, check=check)
    draft["valid"], problems = _validates(hh, goals)
    check.extend(problems)
    return draft


def _validates(hh: dict, goals: list[dict]) -> tuple[bool, list[str]]:
    if "age" not in hh or "surplus" not in hh or not goals:
        return False, []
    try:
        PlanRequest(household=hh, goals=goals)
    except ValueError as exc:
        msgs = []
        for e in getattr(exc, "errors", lambda: [])():
            loc = ".".join(str(p) for p in e.get("loc", ()) if p != "__root__")
            msgs.append(f"{loc + ': ' if loc else ''}{e.get('msg', 'invalid')}".replace("Value error, ", ""))
        return False, msgs or [str(exc)]
    return True, []


def read_description(text: str, llm: LLM, today: date | None = None) -> dict:
    text = (text or "").strip()
    if len(text) < 15:
        raise ValueError("Write a sentence or two about your savings and goals.")
    if len(text) > MAX_TEXT:
        raise ValueError(f"Keep the description under {MAX_TEXT} characters.")
    t0 = time.time()
    data = ask_model(text, llm)
    out = build_draft(text, data, today)
    out["model"], out["seconds"] = llm.model, round(time.time() - t0, 1)
    return out

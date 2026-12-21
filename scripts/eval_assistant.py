"""Score local models on the two assistant jobs, so the default model is chosen from numbers and not from a guess.

    python scripts/eval_assistant.py --models llama3.2,gemma3:4b --tasks intake,explain

* intake: 14 realistic descriptions with known answers. A field counts as right only if the draft holds the exact value;
  "invented" counts values the draft holds that the text never gave (including any value on the one case that says nothing).
* explain: the same three finished plans for every model. A model "passes" when its wording survives the number check
  (every figure in the facts, no advice); English and Hindi are run separately. Hindi texts are saved for a person to read,
  because a passing check says nothing about whether the Hindi is good.

Results go to results/ai_eval/<model>.json. The Ollama server must be running, and the API (for the explain plans).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from src.api.explain import build_facts, check_output, explain  # noqa: E402
from src.api.intake import build_draft, read_description  # noqa: E402
from src.api.llm import LLMError, OllamaClient  # noqa: E402

OUT = ROOT / "results" / "ai_eval"
Y = date.today().year

# expected: age, surplus (a year), step_up, wealth (total), retire_age, retire_need (a year), goals [(kind, amount, years)]
# None for a key that is listed means "the text does not say; the draft must leave it out".
CASES = [
    ("baseline", "I'm 38, we can save about 75k a month. Our daughter's college needs around 20 lakh in 4 years and we want a 25 lakh down payment "
     "for a house in 3 years. I'd like to retire at 60. We have 8 lakh in mutual funds and 4 lakh in FDs.",
     dict(age=38, surplus=900_000, wealth=1_200_000, retire_age=60, goals=[("education", 2_000_000, 4), ("home", 2_500_000, 3)])),
    ("young, wedding", "I'm 29, my take home is 90k and I can invest 30,000 monthly. My wedding is in 2 years and will cost about 12 lakh. I have nothing saved yet.",
     dict(age=29, surplus=360_000, wealth=0, goals=[("marriage", 1_200_000, 2)])),
    ("two kids, growth", "Age 45. I invest ₹5 lakh per annum and raise it 8% every year. I hold ₹30 lakh in equity funds and ₹10 lakh in PPF. My son's engineering "
     "college is in 6 years and costs about ₹25 lakh, and my daughter's is in 9 years at ₹20 lakh. I want to retire at 58 and spend 80,000 a month.",
     dict(age=45, surplus=500_000, step_up=0.08, wealth=4_000_000, retire_age=58, retire_need=960_000,
          goals=[("education", 2_500_000, 6), ("education", 2_000_000, 9)])),
    ("crore, one goal", "We are 52. We can put away 1.2 lakh every month and already have 1 crore invested, mostly in mutual funds. I want to retire at 60. "
     "Our daughter's marriage is in 5 years and should cost about 30 lakh.",
     dict(age=52, surplus=1_440_000, wealth=10_000_000, retire_age=60, goals=[("marriage", 3_000_000, 5)])),
    ("says nothing", "I want to buy a car sometime and also save for retirement, but I don't know where to start.",
     dict(age=None, surplus=None, wealth=0, retire_age=None, goals=[])),
    ("calendar year", "I'm 33 and I invest 40k every month. I need 15 lakh for a home renovation in 2030.",
     dict(age=33, surplus=480_000, wealth=0, goals=[("home", 1_500_000, 2030 - Y)])),
    ("number words", "I am thirty six years old and can invest fifty thousand rupees a month. We need ten lakh for our child's school fees in three years.",
     dict(age=36, surplus=600_000, wealth=0, goals=[("education", 1_000_000, 3)])),
    ("medical reserve", "Age 40, investing 60k per month. I want to keep 5 lakh aside for medical emergencies, pay 18 lakh for my child's education in 5 years, "
     "and retire at 60.",
     dict(age=40, surplus=720_000, wealth=0, retire_age=60, goals=[("medical", 500_000, None), ("education", 1_800_000, 5)])),
    ("loan distractor", "I'm 37 and earn 1.5 lakh a month. I pay 40k EMI on my home loan and can invest 35k monthly. I want a 10 lakh car upgrade in 3 years.",
     dict(age=37, surplus=420_000, wealth=0, goals=[("car", 1_000_000, 3)])),
    ("yearly, gold", "Age 31. I invest 3 lakh per year and step it up 10% annually. I have 5 lakh in gold and 2 lakh in an FD. I need a 20 lakh house down "
     "payment in 6 years and want to retire at 55.",
     dict(age=31, surplus=300_000, step_up=0.10, wealth=700_000, retire_age=55, goals=[("home", 2_000_000, 6)])),
    ("hinglish", "Meri age 41 hai, mahine ka 55,000 invest kar sakta hu. Beti ki shaadi 8 saal mein hai, 35 lakh lagenge. Retirement 60 pe karna hai.",
     dict(age=41, surplus=660_000, wealth=0, retire_age=60, goals=[("marriage", 3_500_000, 8)])),
    ("salary distractors", "I'm 44. My salary is 2.4 lakh a month and my wife earns 1.1 lakh. We can invest 80,000 monthly. College for our two kids: 30 lakh in "
     "3 years and 30 lakh in 6 years. We plan to retire at 57.",
     dict(age=44, surplus=960_000, wealth=0, retire_age=57, goals=[("education", 3_000_000, 3), ("education", 3_000_000, 6)])),
    ("short", "35 yrs, 20k/month SIP, retire at 60 with 50k per month",
     dict(age=35, surplus=240_000, wealth=0, retire_age=60, retire_need=600_000, goals=[])),
    ("near retirement", "I'm 60 and plan to retire at 62. I have 2 crore in fixed deposits and can add 2 lakh a month. My grandson's education will need 15 "
     "lakh in 10 years.",
     dict(age=60, surplus=2_400_000, wealth=20_000_000, retire_age=62, goals=[("education", 1_500_000, 10)])),
]

# Written before the prompt was tuned on the cases above, and never used to tune it: the honest accuracy figure.
HELD = [
    ("held: stocks and gold", "I'm 47 with 3 lakh to invest every year. My savings are 15 lakh in stocks and 5 lakh in gold. My son's MBA will need 40 lakh in 5 years. "
     "I'm thinking of retiring at 62.",
     dict(age=47, surplus=300_000, wealth=2_000_000, retire_age=62, goals=[("education", 4_000_000, 5)])),
    ("held: trip and flat", "Single, 26. I do a SIP of ₹15,000 per month. I'm planning a 6 lakh trip to Europe next year and a 30 lakh flat in 7 years. I have no savings "
     "and still owe 2 lakh on a credit card.",
     dict(age=26, surplus=180_000, wealth=0, goals=[("other", 600_000, 1), ("home", 3_000_000, 7)])),
    ("held: growth and pension", "Age 39. I can invest 85,000 every month and expect that to rise by 6% a year. I hold 12 lakh in PPF and 3 lakh in an equity mutual fund. "
     "Our daughter's wedding in 11 years will cost 40 lakh, and I want to retire at 58 on 70k a month in today's money.",
     dict(age=39, surplus=1_020_000, step_up=0.06, wealth=1_500_000, retire_age=58, retire_need=840_000, goals=[("marriage", 4_000_000, 11)])),
    ("held: fd saver", "I'm 50 and have saved 60 lakh, all of it in fixed deposits. I can invest 1 lakh a month. We need a 15 lakh house renovation in 2 years and I plan "
     "to retire at 60.",
     dict(age=50, surplus=1_200_000, wealth=6_000_000, retire_age=60, goals=[("home", 1_500_000, 2)])),
    ("held: spouse age", "I'm 34 (my wife is 32). Together we can invest 1 lakh per month and have 7 lakh in gold. Our child's college needs 22 lakh in 9 years. I will retire when I turn 60.",
     dict(age=34, surplus=1_200_000, wealth=700_000, retire_age=60, goals=[("education", 2_200_000, 9)])),
    ("held: vague", "Don't have much worked out yet. I'm 41, I earn well, and I'm hoping to retire early.",
     dict(age=41, surplus=None, wealth=0, retire_age=None, goals=[])),
]

# Written after the code and prompt were tuned, from different phrasing, and not looked at while tuning: the figure to quote.
FRESH = [
    ("fresh: abroad master's", "Hi, I'm 43. Every month I can set aside Rs 65,000. We own 9 lakh worth of gold and 14 lakh in index funds. We want to send our daughter "
     "abroad for a Master's, about 45 lakh in 6 years. I plan to stop working at 60.",
     dict(age=43, surplus=780_000, wealth=2_300_000, retire_age=60, goals=[("education", 4_500_000, 6)])),
    ("fresh: car and wedding", "I'm 31 and earn 1.2 lakh a month. I'm putting 25k into a SIP each month, plus I have 2 lakh in my PPF so far. I need a 12 lakh car in 3 years "
     "and my own wedding of 20 lakh in 4 years.",
     dict(age=31, surplus=300_000, wealth=200_000, goals=[("car", 1_200_000, 3), ("marriage", 2_000_000, 4)])),
    ("fresh: couple, medical", "We are both 55. We invest 2 lakh yearly. We hold a 40 lakh FD and 10 lakh in shares. We retire at 60 and want to live on 1 lakh per month. "
     "We also want a medical backup of 8 lakh.",
     dict(age=55, surplus=200_000, wealth=5_000_000, retire_age=60, retire_need=1_200_000, goals=[("medical", 800_000, None)])),
    ("fresh: fees and flat", "I am 36. My plan is 45k monthly, growing at 7% each year. I have no investments yet. My child's school fees are 6 lakh next year and I want "
     "a house down payment of 35 lakh in 8 years.",
     dict(age=36, surplus=540_000, step_up=0.07, wealth=0, goals=[("education", 600_000, 1), ("home", 3_500_000, 8)])),
    ("fresh: unsure surplus", "I'm 48. Honestly I'm not sure what I can invest each month. I have 25 lakh in mutual funds. I need 20 lakh in 5 years for my son's marriage.",
     dict(age=48, surplus=None, wealth=2_500_000, goals=[("marriage", 2_000_000, 5)])),
    ("fresh: words and home", "28 years old, thirty thousand a month into SIP, 1.5 lakh in FDs, want to buy a 50 lakh home in ten years and retire at 55.",
     dict(age=28, surplus=360_000, wealth=150_000, retire_age=55, goals=[("home", 5_000_000, 10)])),
]

# Written after all tuning was finished and run once; nothing was changed afterwards. The only figure not shaped by the author's fixes.
UNSEEN = [
    ("unseen: teacher", "I'm a 44 year old teacher. I can put away 40,000 rupees a month. I've got about 12 lakh in a PPF account and 2 lakh in some mutual funds. "
     "My daughter's engineering admission will cost around 16 lakh in 4 years, and I'd like to stop work at 60.",
     dict(age=44, surplus=480_000, wealth=1_400_000, retire_age=60, goals=[("education", 1_600_000, 4)])),
    ("unseen: startup", "29, working at a startup. Can save 50k monthly, expecting to raise it by 10% every year. Currently hold 4 lakh of stock and 1 lakh in gold. "
     "A 25 lakh flat down payment in 6 years. Also owe 3 lakh on a personal loan.",
     dict(age=29, surplus=600_000, step_up=0.10, wealth=500_000, goals=[("home", 2_500_000, 6)])),
    ("unseen: couple 38", "My husband and I are both around 38. We set aside 1.5 lakh every month in total. FDs worth 25 lakh. We plan a 30 lakh wedding for our son in 12 years "
     "and want to retire at 58 with 90k a month.",
     dict(age=38, surplus=1_800_000, wealth=2_500_000, retire_age=58, retire_need=1_080_000, goals=[("marriage", 3_000_000, 12)])),
    ("unseen: crore", "I'm 52 and I have 1.2 crore in equity funds. I put in 2 lakh a month. I want 10 lakh for a car in 2 years and to retire at 62.",
     dict(age=52, surplus=2_400_000, wealth=12_000_000, retire_age=62, goals=[("car", 1_000_000, 2)])),
    ("unseen: no savings yet", "Just started working, I'm 24. I can invest 10,000 per month. No savings yet. Want to build a 5 lakh emergency health cover and buy a 8 lakh bike in 3 years.",
     dict(age=24, surplus=120_000, wealth=0, goals=[("medical", 500_000, None), ("car", 800_000, 3)])),
    ("unseen: hinglish 2", "Meri age 41 hai. Har mahine 70,000 invest kar sakta hoon. 8 lakh gold mein aur 6 lakh mutual fund mein hai. Beti ki shaadi 25 lakh, 9 saal mein. 60 pe retire.",
     dict(age=41, surplus=840_000, wealth=1_400_000, retire_age=60, goals=[("marriage", 2_500_000, 9)])),
    ("unseen: school and EMI", "I'm 35. Salary 1.8 lakh a month, EMI 45k, rent nothing. I can invest 30k monthly. Need 4 lakh for school fees next year and 12 lakh for a car in 5 years.",
     dict(age=35, surplus=360_000, wealth=0, goals=[("education", 400_000, 1), ("car", 1_200_000, 5)])),
    ("unseen: vague 2", "I want to plan for my future but I don't know any numbers. I'm 33.",
     dict(age=33, surplus=None, wealth=0, retire_age=None, goals=[])),
]

# Written after the code was frozen, from the text alone; expected answers fixed before the first run. Run once: python scripts/eval_assistant.py --models qwen3:4b --tasks unseen2
# Deliberately awkward (number words, yearly figures, "L"/"cr", an absolute year, a house that is not an investment, two goals of one type, nothing extractable).
UNSEEN2 = [
    ("u2: words", "I am thirty two and I can invest twenty five thousand rupees every month. I have five lakh in mutual funds. I want to buy a flat, around eighteen lakh for the down payment, in seven years.",
     dict(age=32, surplus=300_000, wealth=500_000, goals=[("home", 1_800_000, 7)])),
    ("u2: yearly", "Age 47. I invest 6 lakh a year. Savings: 9 lakh in FD. Retire at 62. Daughter's college 14 lakh in 5 years.",
     dict(age=47, surplus=600_000, wealth=900_000, retire_age=62, goals=[("education", 1_400_000, 5)])),
    ("u2: L and cr", "37 yo. SIP 45k/month. 30L in MFs, 1cr in a business I can't sell. Need 35L for wedding in 10 yrs.",
     dict(age=37, surplus=540_000, wealth=3_000_000, goals=[("marriage", 3_500_000, 10)])),
    ("u2: absolute year", "I'm 34 and put away 55,000 a month. I plan to buy a car worth 9 lakh by 2031 and keep 3 lakh aside for medical emergencies.",
     dict(age=34, surplus=660_000, wealth=0, goals=[("car", 900_000, 5), ("medical", 300_000, None)])),
    ("u2: house not investable", "I'm 50 and own a house worth 90 lakh. I also have 15 lakh in equity funds and 5 lakh in a bank FD. I can invest 80,000 monthly and want to retire at 60 with 70,000 a month.",
     dict(age=50, surplus=960_000, wealth=2_000_000, retire_age=60, retire_need=840_000, goals=[])),
    ("u2: two education goals", "We're 40. Two kids. First one's college will cost 10 lakh in 5 years, second one's 12 lakh in 8 years. We invest 60k monthly and have 7 lakh saved in mutual funds.",
     dict(age=40, surplus=720_000, wealth=700_000, goals=[("education", 1_000_000, 5), ("education", 1_200_000, 8)])),
    ("u2: retire in N years", "I'm 45 and will retire in 15 years. I can save 90,000 a month. I hold 22 lakh across equity funds and gold (15 lakh equity, 7 lakh gold).",
     dict(age=45, surplus=1_080_000, wealth=2_200_000, retire_age=60, goals=[])),
    ("u2: step up percent", "Age 27, investing 20k a month and I'll increase it by 8% each year. No savings. Want 12 lakh for a home down payment in 6 years.",
     dict(age=27, surplus=240_000, step_up=0.08, wealth=0, goals=[("home", 1_200_000, 6)])),
    ("u2: goal without amount", "I'm 30, I can invest 35000 per month, I have 2 lakh in a recurring deposit. I'd like to buy a car soon but haven't decided the budget.",
     dict(age=30, surplus=420_000, wealth=200_000, goals=[])),
    ("u2: spouse age", "I'm 40 and my wife is 36. We invest 1 lakh monthly. We hold 18 lakh in stocks and 12 lakh in PPF. Retirement at 60 needing 80k a month.",
     dict(age=40, surplus=1_200_000, wealth=3_000_000, retire_age=60, retire_need=960_000, goals=[])),
    ("u2: salary vs invest", "I'm 28. My salary is 90k a month, of which I put 20k into SIPs. I have 3 lakh in mutual funds and 50k in gold. Education loan of 8 lakh outstanding.",
     dict(age=28, surplus=240_000, wealth=350_000, goals=[])),
    ("u2: three goals", "I'm 36. I can invest 85,000 a month and I have 11 lakh in equity funds. I need 20 lakh for my son's school and coaching in 6 years, 15 lakh for a car in 4 years, and a 4 lakh medical cushion.",
     dict(age=36, surplus=1_020_000, wealth=1_100_000, goals=[("education", 2_000_000, 6), ("car", 1_500_000, 4), ("medical", 400_000, None)])),
    ("u2: crore retirement", "Age 55, 2.5 crore in equity funds and debt funds (1.5 cr equity, 1 cr debt). I invest 1.5 lakh monthly. Retire at 60. I need 1.2 lakh a month after retirement.",
     dict(age=55, surplus=1_800_000, wealth=25_000_000, retire_age=60, retire_need=1_440_000, goals=[])),
    ("u2: nothing", "Hi, can you help me figure out how to start investing money properly?",
     dict(age=None, surplus=None, wealth=0, retire_age=None, goals=[])),
    ("u2: only age", "I'm 26 and I recently started my first job, no idea how much I can save yet.",
     dict(age=26, surplus=None, wealth=0, retire_age=None, goals=[])),
    ("u2: monthly and lump", "Age 33. I get a 6 lakh bonus every year that I will invest, plus 30,000 a month. Currently 4 lakh in gold. Wedding 28 lakh in 9 years.",
     dict(age=33, surplus=960_000, wealth=400_000, goals=[("marriage", 2_800_000, 9)])),
    ("u2: emi distractor", "42 years old. Home loan EMI is 38,000 and car loan EMI 12,000. I can invest 50,000 per month. 6 lakh in FDs. Retire at 58.",
     dict(age=42, surplus=600_000, wealth=600_000, retire_age=58, goals=[])),
    ("u2: hinglish 3", "Main 39 saal ka hoon. Har mahine 55 hazaar invest kar sakta hoon. 10 lakh mutual fund mein hai. Ghar ke liye 22 lakh down payment 5 saal mein chahiye.",
     dict(age=39, surplus=660_000, wealth=1_000_000, goals=[("home", 2_200_000, 5)])),
    ("u2: next year", "I'm 31, invest 40k monthly, no savings. We need 6 lakh for a hospital procedure next year and I'd like to retire at 65.",
     dict(age=31, surplus=480_000, wealth=0, retire_age=65, goals=[("medical", 600_000, 1)])),
    ("u2: long ramble", "So basically I've been thinking about money a lot lately. I'm 43, married, two kids, we live in Pune. We earn well and manage to invest about 1.2 lakh every month. "
     "We have some money in mutual funds, roughly 14 lakh, and my wife has 6 lakh in gold. The elder one will go to college in 4 years and it should cost around 18 lakh. I'd like to retire at 60.",
     dict(age=43, surplus=1_440_000, wealth=2_000_000, retire_age=60, goals=[("education", 1_800_000, 4)])),
]

KIND_OF = {"Child education": "education", "Home down payment": "home", "Child marriage": "marriage", "Car": "car", "Medical emergency": "medical"}


def kind(name: str) -> str:
    for k, v in KIND_OF.items():
        if name.startswith(k):
            return v
    return "other"


def score(draft: dict, exp: dict) -> dict:
    """Exact-match scoring. ``checks`` are the facts the text gives; anything the draft holds beyond them is 'invented'."""
    hh, goals = draft["household"], draft["goals"]
    close = lambda have, want: have is not None and abs(have - want) <= max(1.0, 0.005 * abs(want))
    checks: list[tuple[str, bool, str]] = []
    invented: list[str] = []

    def field(name: str, have, want) -> None:
        if want is None:
            if have is not None:
                invented.append(f"{name}: {have}")
        else:
            checks.append((name, close(have, want), f"{name}: got {have}, wanted {want}"))

    field("age", hh.get("age"), exp.get("age"))
    field("surplus", hh.get("surplus"), exp.get("surplus"))
    if "step_up" in exp:
        field("step_up", hh.get("step_up"), exp["step_up"])
    total = sum((hh.get("initial_wealth") or {}).values())
    checks.append(("wealth", close(total, exp["wealth"]), f"wealth: got {total}, wanted {exp['wealth']}"))
    ret = next((g for g in goals if g["type"] == "RETIREMENT"), None)
    field("retire_age", ret["retire_age"] if ret else None, exp.get("retire_age"))
    if "retire_need" in exp:
        field("retire_need", ret["target"] if ret else None, exp["retire_need"])
    got = [(kind(g["name"]), round(g["target"]), g.get("year")) for g in goals if g["type"] != "RETIREMENT"]
    for g in exp["goals"]:
        checks.append((f"goal {g[0]}", g in got, f"goal {g} not found"))
    invented += [f"extra goal {g}" for g in got if g not in exp["goals"]]
    return dict(right=sum(ok for _, ok, _ in checks), expected=len(checks), invented=len(invented),
                problems=[d for _, ok, d in checks if not ok] + invented)


def intake(model: str, cases: list) -> dict:
    client = OllamaClient("http://127.0.0.1:11434", model)
    out = []
    for name, text, exp in cases:
        t = time.time()
        try:
            d = read_description(text, client, date.today())
            s = score(d, exp)
            s.update(case=name, seconds=round(time.time() - t, 1), valid=d["valid"], flagged=len(d["check"]), error=None)
        except (LLMError, ValueError) as exc:
            s = dict(case=name, right=0, expected=1, invented=0, problems=[], seconds=round(time.time() - t, 1), valid=False, flagged=0, error=str(exc))
        print(f"  {model:14s} {name:20s} {s['right']}/{s['expected']} right, {s['invented']} invented, {s['seconds']:5.1f}s  {s['problems'][:2] if s['problems'] else ''}", flush=True)
        out.append(s)
    right, expected = sum(s["right"] for s in out), sum(s["expected"] for s in out)
    return dict(cases=out, accuracy=round(right / expected, 3), invented=sum(s["invented"] for s in out),
                failures=sum(1 for s in out if s["error"]), seconds_median=sorted(s["seconds"] for s in out)[len(out) // 2])


def plans() -> list[dict]:
    cache = OUT / "plans.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    got = []
    for stem in ("mid_career_tight", "near_retiree", "young_saver"):
        raw = yaml.safe_load((ROOT / "data" / "inputs" / "households" / f"{stem}.yaml").read_text(encoding="utf-8"))
        body = json.dumps(dict(household=raw["household"], goals=raw["goals"], settings=dict(branching=[4, 3, 3], retirement_check=True))).encode()
        call = lambda p, b=None: json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8000" + p, data=b, headers={"content-type": "application/json"}), timeout=300))
        jid = call("/api/plans", body)["id"]
        while (j := call(f"/api/plans/{jid}", None))["status"] not in ("done", "error"):
            time.sleep(0.5)
        got.append(j["result"])
    cache.write_text(json.dumps(got), encoding="utf-8")
    return got


def explanations(model: str) -> dict:
    client = OllamaClient("http://127.0.0.1:11434", model)
    rows, hindi = [], []
    for i, res in enumerate(plans()):
        for lang in ("en", "hi"):
            t = time.time()
            facts = build_facts(res)
            try:
                e = explain(res, client, lang)
                ok = e["source"] == "model"
                note = e["note"]
            except Exception as exc:                       # noqa: BLE001 - a failed call is a result here, not a crash
                e, ok, note = dict(text=""), False, str(exc)
            rows.append(dict(plan=i, language=lang, passed=ok, note=note, seconds=round(time.time() - t, 1)))
            if lang == "hi":
                hindi.append(e.get("text", ""))
            print(f"  {model:14s} explain plan {i} [{lang}] {'PASS' if ok else 'fell back'} {rows[-1]['seconds']:5.1f}s  {note or ''}", flush=True)
    by = lambda lang: [r for r in rows if r["language"] == lang]
    return dict(rows=rows, english_pass=sum(r["passed"] for r in by("en")), hindi_pass=sum(r["passed"] for r in by("hi")), plans=len(by("en")),
                english_seconds=round(sum(r["seconds"] for r in by("en")) / max(1, len(by("en"))), 1), hindi_texts=hindi)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--tasks", default="intake,explain")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for model in a.models.split(","):
        res: dict = {}
        f = OUT / f"{model.replace(':', '_')}.json"
        if f.exists():
            res = json.loads(f.read_text(encoding="utf-8"))
        if "intake" in a.tasks:
            res["intake"] = intake(model, CASES)
        if "unseen" in a.tasks.split(","):
            res["unseen"] = intake(model, UNSEEN)
        if "unseen2" in a.tasks.split(","):
            res["unseen2"] = intake(model, UNSEEN2)
        if "fresh" in a.tasks:
            res["fresh"] = intake(model, FRESH)
        if "heldout" in a.tasks:
            res["heldout"] = intake(model, HELD)
        if "explain" in a.tasks:
            res["explain"] = explanations(model)
        f.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"== {model}: " + ", ".join(f"{k}: " + json.dumps({x: y for x, y in v.items() if x not in ('cases', 'rows', 'hindi_texts')}) for k, v in res.items()), flush=True)

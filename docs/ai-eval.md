# The optional AI assistant: what it does and how it was tested

Written 2026-12-14. Everything here was measured on one laptop (15.5 GB RAM, no usable GPU, models run on the CPU through
Ollama), with 4 local models. Raw results are in `results/ai_eval/` and the script is `scripts/eval_assistant.py`.

## What it is

Two optional helpers, both off unless the server is given the address of an Ollama server (`GOALWISE_OLLAMA_URL`):

1. **Describe your situation** (page: Plan). You type a few sentences; a model turns them into a *draft* form. Nothing is solved
   and nothing is loaded until you press "Load into the form". The review card lists what was understood, what was assumed and what
   to check.
2. **Explain this in plain words** (results page). A short summary of a finished plan.

The model is never the source of a number the planner uses. Rules that enforce this (`src/api/intake.py`, `src/api/explain.py`):

* A figure from the model (amount, age, year) is accepted only if it also appears in your own text. Otherwise it is dropped and
  listed under "Please check".
* Plain code, not the model, reads what small models got wrong: retirement age, monthly or yearly saving, money already held in
  funds, deposits or gold, the monthly amount wanted after retiring, and which amounts are debts or money kept aside (these are not
  savings).
* Goal priorities, inflation series and postponement are set by goal type in code, and everything defaulted is listed under "Assumed".
* The explanation is written from the plan's own facts by code (always available, no model needed). A model may reword it, and its
  wording is used only if every number in it is among the facts, it gives no advice or promise, and it is a sensible length.
  Otherwise the plain summary is shown and the page says why.
* Your text goes only to the Ollama server you configured. It is not stored or logged by goalwise.

## How it was tested, and what the numbers mean

I wrote the test descriptions myself (they are not from real users): 14 "development" cases (several of which I looked at while
building the readers), 6 "held-out" cases and 6 "fresh" cases (all later looked at while fixing repeated misses), and finally
**8 "unseen" cases that were written after all fixes and run once, with nothing changed afterwards**. A field counts as right only
if it matches exactly (age, yearly saving, money already held, retirement age and spending, each goal's kind, amount and years).
"Invented" means a goal or figure that is not in the text.

Final code, share of fields exactly right (invented values in brackets), median seconds per description:

| Model | Development (69 fields) | Held-out (29) | Fresh (30) | Unseen (38) | Seconds |
|---|---|---|---|---|---|
| `qwen3:4b` | 100% (0) | 100% (0) | 100% (0) | **100% (0)** | 15 |
| `gemma3:4b` | 97.1% (1) | 100% (0) | 93.3% (2) | 94.7% (2) | 18 |
| `qwen2.5:7b` | 100% (0) | 100% (0) | 96.7% (1) | not run | 21 |
| `llama3.2` | 98.6% (0) | 100% (0) | 90.0% (1) | not run | 8 |

How to read this:

* **Only the unseen column is an honest estimate**, and it is 38 fields in 8 cases: 38 of 38 right is compatible with a true rate
  anywhere above roughly 91%. The first three columns were used to find and fix problems, so they are optimistic.
* Before the fixes (same models, same cases) the development and fresh figures were 92.8-95.7% and 86.7-96.7%. Almost all of the
  improvement came from plain-code readers, not from a better model; without them the four models differ more and all of them
  miss holdings, debts and set-aside money.
* When a model is wrong the form shows it (a figure not found in your text is dropped, an unclear goal is listed under "check"),
  but a model can still read a figure that is in the text *and wrong in context*. Always read the review card.
* Typical misses of the weaker models: a car or education goal labelled "other", a goal dropped, and a medical reserve of
  5 lakh counted as an existing saving (now caught by the debt/set-aside rule).

### A second fresh set: 20 awkward descriptions (14 December 2026)

After the table above I wrote 20 new descriptions with deliberately awkward wording (totals followed by a breakdown, "30L", "1cr I can't
sell", Hinglish amounts such as "55 hazaar", "I will retire in 15 years", a monthly saving plus a yearly bonus, salary quoted next to the
saving) and fixed the expected answers **before** running them, once, on unchanged code (`qwen3:4b`, `results/ai_eval/unseen2_before_fixes.json`):

| | Fields right | Invented | Cases fully right | Seconds |
|---|---|---|---|---|
| Before any fix (the honest, unseen figure) | **74 of 84 = 88.1%** | 1 | 13 of 20 | 14.2 |
| After the fixes below (no longer unseen) | 81 of 84 = 96.4% | 1 | 18 of 20 | 14.7 |

What went wrong, and what was changed (all in plain code, `src/api/intake.py`; the model was not changed):

* A total followed by its breakdown ("22 lakh across equity and gold (15 lakh equity, 7 lakh gold)", "2.5 crore ... (1.5 cr equity, 1 cr debt)") was
  counted twice. A figure now counts once when a cue such as "across", "total", "(" or ":" follows it and the next two to four figures add up to it.
  A bare coincidence (10 = 5 + 5 with no cue) is not dropped.
* "30L" and "55 hazaar" were not read as amounts; "har mahine" (every month) was not read as a period.
* A full stop inside "1.2 lakh" ended the sentence, so a retirement spending figure came out as 1.44M instead of 1.2 lakh a month.
* "I will retire in 15 years" gave no retirement age; it is now age plus the years, and the review card says so.
* "put 20k into SIPs" was read as money already held; it is a saving.
* When the text names two regular amounts (30,000 a month and a 6 lakh yearly bonus) the form now says so under "check" instead of picking one.
* A first attempt at the period-before-the-amount rule broke one older case ("thirty thousand a month into SIP, 1.5 lakh in FDs": the "a month"
  from the first clause was attached to the second figure). It was caught by re-running every set, fixed by splitting at commas, and has a test.

Still wrong after the fixes (3 fields in 2 cases, both visible in the review card):

* "monthly and lump": the model reads only the 30,000 a month, so the yearly saving is 3.6 lakh instead of 9.6 lakh. The form lists "more than one regular
  amount ... please check". The model also gave the wedding as 2.8 crore (the text says 28 lakh); the number check dropped it, and the form says the goal was
  not added.
* "next year": the expectation was "a 6 lakh medical goal in 1 year", but the app gives medical goals no timing, so the draft holds a medical reserve with no
  year. This is arguably a wrong expectation of mine, not a model error; it is still counted as 2 misses here.

After these changes the development, held-out, fresh and unseen sets still score 100% (re-run in full), and 342 automated tests pass.

### Explanations (3 plans, English)

| Model | Passed the number check | Seconds | Notes |
|---|---|---|---|
| `gemma3:4b` | 3 of 3 | 12 | one odd phrase ("puts ₹6 lakh to work" became "allocates ₹6 lakh to work"), leaves some goals out |
| `llama3.2` | 3 of 3 | 13 | "Three of the goals, child marriage and home upgrade, ..." lists two names for three goals |
| `qwen2.5:7b` | 3 of 3 | 29 | one summary said a retirement target "would last about 133% of the average lifespan": every number was real and the sentence meant nothing |
| `qwen3:4b` | 0 of 3 | 52 | writes its reasoning into the answer, so the check rejects it |

**The number check does not check meaning.** It cannot catch a sentence that combines true numbers into a false or meaningless
claim (the 133% sentence passed). That is why the card says a model wrote the sentences and sends the reader to the figures list
under it, and why the plain code-written summary is the fallback. I read six summaries by hand; this is not a measurement of how
often wording is loose.

The same fact (the retirement "corpus" sentence) was garbled by two different models, `qwen2.5:7b` ("133% of the average lifespan")
and, in the live app, `gemma3:4b` ("a retirement corpus of 133%"). So that one fact is no longer shown to the model; it stays in the
figures list and in the code-written summary. After that change `gemma3:4b` wrote accurate summaries for all three evaluation plans.
Remaining small flaws I saw: an opener such as "One goal, education for child 1, is fully funded in 60%..." that reads as if one
goal were on track, and some summaries that leave a goal out. The model also leaves out the "which goal gives way first" detail more
often than the code-written summary does.

### Hindi was tried and removed

Hindi text from `gemma3:4b` first passed the number check, but reading it showed "Child marriage" rendered with the term for the
social practice of child marriage, "Retirement" as "old age", and an invented claim that things were "going according to plan".
I then required every goal name to appear unchanged. After that rule, **0 of 12** Hindi attempts (4 models x 3 plans) passed. The
page no longer offers Hindi (the API still accepts `language: "hi"` and applies the same rule, which makes it fall back to the
English summary). Hindi would need a reviewer who reads Hindi and, probably, a template written by that person rather than a model.

## Defaults and how to switch it on

| Job | Default | Why |
|---|---|---|
| Reading a description | `qwen3:4b` | most accurate on the unseen cases, 0 invented values on every set, 15 s |
| Writing a summary | `gemma3:4b` | passes the check on all plans in about 12 s; `qwen3:4b` cannot write one |

```
ollama pull qwen3:4b
ollama pull gemma3:4b
set GOALWISE_OLLAMA_URL=http://127.0.0.1:11434          (PowerShell: $env:GOALWISE_OLLAMA_URL = "http://127.0.0.1:11434")
python -m uvicorn src.api.main:app --port 8000
```

`GOALWISE_OLLAMA_MODEL` changes the model that reads descriptions and `GOALWISE_OLLAMA_EXPLAIN_MODEL` the one that writes summaries.
If you set only the first, that model does both jobs; **`gemma3:4b` alone** is a reasonable single-model choice (one 3.4 GB download,
94.7% on the unseen cases, 12 s explanations).

## Limits you should know about

* It needs an Ollama server with enough memory for the models (about 6 GB for both). The Docker setup does not include one, so the
  assistant is off in Docker unless you point `GOALWISE_OLLAMA_URL` at a server you run.
* One assistant request is served at a time (the models are CPU-bound); a second one gets "busy, try again" and, for an
  explanation, the plain summary.
* A description takes about 15 to 20 s and a model-written summary about 12 s on this laptop once the model is loaded; the first
  call after a pause can take 20 s longer while the model loads (measured cold: 29 s for a description). The web server's proxy
  used to cut requests off at 30 s, so a cold first request failed with "HTTP 500" in the live app (found on 2026-12-14, not by the
  unit tests); `web/next.config.ts` now sets `experimental.proxyTimeout` to 5 minutes. If you put another proxy in front of the app,
  give it a timeout above about 60 s for `/api/ai/*`.
* Only English. Loans, EMIs, EPF/PPF/NPS balances and rent are flagged as not modelled instead of being used.
* This is a convenience for filling a form and reading a result. It is not advice, and it does not make the planner more accurate.

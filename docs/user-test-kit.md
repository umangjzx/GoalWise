# User test and expert review kit

Two checks the tool has not had yet: real people using it, and a finance-literate person reading the content. Everything so far was
checked by the author and by an AI assistant walking the pages, which finds wrong numbers and unclear wording but cannot show how a
newcomer reads the pages.

**What this can and cannot show.** Five people give a list of problems to fix and a sense of whether the "answer first" layout works.
It does not give a percentage or prove the tool is better than anything else. Report counts ("3 of 5 hesitated at the 10th percentile
label"), not rates.

---

## Part 1. Observed user test (about 30 minutes each, 5 people)

### Who
Five adults who are not in your degree: ideally one with a loan or SIP, one who has never invested, one student, one parent, one
working person with a salary. Do not pick people who will be polite for the sake of it.

### Setup
1. Start the API and the web app (see the README). Use a laptop, and keep one phone-sized run for at least one person.
2. Open `http://localhost:3000` in a fresh private window so nobody sees your saved inputs.
3. Tell them: "I am testing the tool, not you. There are no wrong answers. Please think aloud. I will not help unless you are stuck for
   a full minute."
4. Ask permission to take notes. Write no names. Use P1 to P5.
5. They may enter made-up numbers or their own. Their own numbers stay in their browser; only the two answers and a comment are sent
   when they use the "Was this result clear?" box.

### Tasks (read each one aloud; do not name the tool or the page)
| # | Say this | Where they should end up | Done when they can tell you |
|---|----------|--------------------------|------------------------------|
| 1 | "You save ₹10,000 a month for 15 years and want ₹30 lakh in today's money. Is that realistic?" | Quick Check | the chance of reaching it, and what "typical" and "bad case" mean |
| 2 | "A friend says to take a ₹15 lakh education loan for a course. Starting pay would be ₹6 lakh a year. Is it manageable?" | Decisions: Education loan | whether the EMI is comfortable, and one thing that would make it fit |
| 3 | "You have ₹10,000 spare each month and a home loan at 8.75%. Pay the loan down or invest?" | Decisions: Prepay vs invest | the verdict in their own words, and that investing can lose |
| 4 | "You got ₹6 lakh as a bonus. Invest it all now or spread it out?" | Decisions: Lump sum vs SIP | what staggering costs and what it buys |
| 5 | "You have a child's education in 4 years, a home in 3, and retirement in 22, with one budget. Plan it." | Full plan (a sample household is fine) | which goal is at risk and one change that helps |

Order: 1, then 2 or 3 or 4 (rotate across people), then 5 for those with time.

### What to watch for (write a tick or a short note per task)
- **Finding it:** how long to the right page; did they use the "Which tool?" notes or the nav?
- **Filling in:** any field they misread (yearly vs monthly pay, "step-up", "moratorium").
- **Hesitation:** a pause of more than five seconds, a re-read, or a "hmm".
- **Misreading:** they say something the page does not mean. Write their exact words.
- **Trust:** do they believe the number? Do they ask "is this guaranteed?".
- **Stuck:** you had to help. Note what you said.

### Questions after each task (ask in this order, do not lead)
1. "In your own words, what is this telling you?"
2. "What would you do next?"
3. "Was anything confusing or missing?"
4. "On a scale of 1 to 5, how sure are you of that answer?" (1 = not sure, 5 = very sure.)

### Questions at the end
- "What would make you trust this more, or less?"
- "Would you use it again? For what?"
- "Anything that felt wrong or too technical?"

### Note sheet (copy one per person)
```
Person: P_    Age band: __    Has loan/SIP? __    Device: laptop / phone
Task | Time to start | Misread / stuck (exact words) | Their summary | Next action | Sure 1-5
1
2
3
4
5
End: trust more/less -> ____   use again -> ____   too technical -> ____
```

### After the sessions
1. List every problem as one line: **what happened, who, which page**.
2. Mark severity: **A** = gave a wrong idea of the result or blocked the task; **B** = slowed them; **C** = minor wording.
3. Fix every A. Fix B where the fix is small. Note C for later.
4. Run `python scripts/summarise_feedback.py` to see the in-page answers, which add to your notes.
5. Re-run tasks that failed on one or two new people to see if the fix helped. That is your before-and-after evidence.

---

## Part 2. Expert review (1 hour, one finance-literate person)

Ask someone who works in or studies personal finance (a CA, a CFP, a finance lecturer or a banker). Give them the app and this list. The
point is to find content that is wrong or risky, not to approve the whole tool.

### Please check these specific claims
| Claim in the tool | Where | What to confirm |
|---|---|---|
| EMI over 40% of take-home pay is "heavy", 25% or less is "comfortable" | `src/model/eduloan.py` | Reasonable lender rules of thumb? Better thresholds? |
| Interest builds up during study and the break and is added to the loan | `src/model/eduloan.py` | Matches how Indian banks treat it? Simple interest, not compounded? |
| Education-loan interest deductible for up to 8 years, old regime only (Section 129 of the Income-tax Act 2025, formerly 80E) | `src/model/eduloan.py`, `data/rates.yaml` | Current, correctly numbered and worded? These rate and rule figures were read from news and advice sites, not the Income Tax Department's pages (403); please confirm every `secondary` entry in `data/rates.yaml` |
| Equity gains taxed at 12.5% above ₹1.25 lakh a year; the Quick Check applies a flat rate | `web/components/QuickCheck.tsx`, `src/model/quickcheck.py` | Current rule? Is a flat rate an acceptable simplification? |
| PPF rate used as a "guaranteed" benchmark (7.1%) | `web/components/QuickCheck.tsx` | Current and labelled as changing? |
| Prepay vs invest ignores tax benefit on loan interest and assumes a fixed rate | `src/model/prepayvsinvest.py` | Is the omission clearly stated and does it bias the answer? |
| Prepay vs invest compares at the loan's term, with the freed EMI invested after early payoff | `src/model/prepayvsinvest.py` | A fair comparison? |
| Lump sum vs SIP: parked money earns debt-fund returns | `src/model/lumpvssip.py` | Reasonable? |
| "Take this to an adviser" card and SEBI INA verification steps | `web/components/AdviserCard.tsx` | Accurate and safe wording? |
| The guide on the Learn page (options, pros and cons) | `web/app/learn/page.tsx` | Any statement that is wrong, outdated or reads like advice? |
| Historical returns tilt toward gold; "Blended" pulls them back | `README.md`, planner results | Is this honest and understandable? |

### Questions
1. Is there anything here a layperson could take as a recommendation to buy a product?
2. Which number or sentence would you not want a student to rely on?
3. What common decision is missing that you would expect from a tool like this?
4. Does the planner's output (priorities, chance each goal is funded) match how you would explain a plan to a client?

Record each point as: **claim, their correction, severity, what you changed**.

---

## How to report this honestly
- State the method: "5 observed sessions, 30 minutes each, tasks as above" and "1 expert review of the listed claims".
- Give counts and quotes. Do not give percentages or call the tool "validated".
- List what changed because of the feedback. That is the strongest evidence you can show.
- State the limits: small sample, made-up or self-chosen numbers, no long-term follow-up.

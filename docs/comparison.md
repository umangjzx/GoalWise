# How goalwise compares with other tools

Checked on 2026-12-09 by reading each vendor's own public pages (not review blogs). It is a feature comparison from the outside. It is
not a test of accuracy, and I did not use any competitor's tool with real inputs. Where a page could not be read, the cell says so, and
those cells must not be read as "no".

## What was and was not verified

| Tool | Read | Could not verify |
|---|---|---|
| Groww | calculators index, SIP calculator, retirement calculator | the other calculators, which were listed by title only |
| INDmoney | calculators index, SIP calculator, retirement calculator | the education-loan EMI calculator, which was listed by title only |
| ET Money | nothing (the fetch was refused) | everything |
| Kuvera | nothing (the page is JavaScript-rendered and returned only a loading screen) | everything |
| Scripbox, Fisdom | not checked | everything |
| Fidelity Planning & Guidance | methodology page (a model-extracted summary of section 4) | the exact return model; whether several goals are handled together |
| ProjectionLab | pricing, Monte Carlo page, home page | how its goals interact; any India support |
| Boldin | home page only | pricing, whether Monte Carlo is free, whether goals are simulated together |
| Empower | retirement planner page | Monte Carlo, price |
| FIRECalc, cFIREsim | home pages and FAQs | whether the FAQ text is current (FIRECalc's footer reads 2000-2011) |
| Portfolio Visualizer | home page, Monte Carlo page, pricing | its separate "Financial Goals" tool |

## Comparison on what the pages show

"Not seen" means the page I read does not mention it. It does not prove the tool lacks it.

| | Range or probability, not one number | Several goals sharing one budget, with priorities | Built for India (rupees, Indian rules and returns) | Loan or lump-sum decisions compared | Free, no login |
|---|---|---|---|---|---|
| **goalwise** | Yes, simulated futures from Indian history | Yes, one optimiser across goals with priorities and a tail-risk limit | Yes (80E, equity-gain tax, EPF/PPF/NPS, Indian inflation series) | Yes: education loan, prepay vs invest, lump sum vs SIP | Yes, no sign-up |
| Groww | No (one number at an assumed return) | No (one goal per calculation) | Yes | Not seen | Yes |
| INDmoney | No (one number at an assumed return) | No (one goal; a toggle solves the SIP for one goal amount) | Yes | Education-loan EMI calculator is listed; not opened | Yes |
| ET Money, Kuvera | Could not verify | Could not verify | Indian apps (pages not read) | Could not verify | Could not verify |
| Fidelity Planning & Guidance | Yes (Monte Carlo, "probability of success") | Not explicit; looks like one retirement income goal | No (US tax only) | Not seen | Could not verify |
| ProjectionLab | Yes (Monte Carlo, free plan; "2,000 historical trials") | Milestone-based goals; how they compete for money not verified | No India support listed (Canada, UK, Australia and others are) | Not seen | Free tier; premium $129 a year |
| Boldin, Empower | Boldin mentions Monte Carlo; Empower could not be verified | Could not verify | Not mentioned | Not seen | Could not verify |
| FIRECalc, cFIREsim | Yes (replays every historical start year from 1871) | No (one retirement plan per run) | No (US data) | Not seen | Free |
| Portfolio Visualizer | Yes (Monte Carlo, four return models) | Multi-stage planning is in a separate tool, not read | Asset classes are not India-specific | Not seen | Free tier; paid $30 to $55 a month |

## Where goalwise differs, from what was checked

1. **Indian households.** Rupees, Indian inflation series for education, health and housing, 80E, the equity-gain rule, and EPF/PPF/NPS
   are built in. Of the global tools whose pages I read, none mentions India.
2. **Several goals competing for one budget.** The planner optimises all goals together, with priorities, a limit on how badly the worst
   futures can cut a goal, and goals that can be postponed. None of the pages I read describes this. I did not test whether the tools
   that I could not read do it.
3. **Decisions, not just projections.** The education-loan stress test, prepay-versus-invest odds and lump-sum-versus-SIP odds. I saw
   none of these on the Indian calculators I could read, but two of those sites list calculators by title that I did not open.
4. **Answer first, with the downside.** Each result opens with a plain verdict and shows the bad case beside the typical case.
5. **Open method.** The assumptions and limits are written down, and the code and tests are inspectable.

## Where goalwise is weaker, honestly

- **No real users and no expert review yet.** The established tools have had both at scale. See `user-test-kit.md`.
- **No account linking, portfolio tracking, or buying.** Apps like INDmoney and Empower track real holdings. goalwise works from numbers the
  user types in.
- **Short and tilted history.** Returns come from about 25 years of Indian data, in which gold did unusually well. FIRECalc and cFIREsim
  replay US history back to 1871, a far longer record, though not an Indian one.
- **A smaller simulation in the planner.** It optimises on 120 futures, against 4,000 in the other tools, because it solves for every goal
  and trade at once.
- **Simplified tax and products.** One flat tax rate in places, no loan-interest tax benefit in prepay-versus-invest, no fund-level advice.
- **Modest headline result.** On leftover wealth the optimiser ends 8% to 55% below a fixed 60/40 mix in all six simulated households. Switching
  off the tail-risk limit, a larger wealth reward and a second goals-first solve were each tested and none closed the gap without giving up goals
  (see the README, "What the leftover-wealth gap to 60/40 is"). Its case is protecting high-priority goals, shown on those six only.
- **Less polish and fewer features than commercial planners** such as ProjectionLab, which has multiple plans, compare mode, and many tax
  presets.
- **Slower.** A full plan takes about 10 to 15 seconds on a quiet laptop (up to about 25 when it is busy). The fix list's four what-if plans run
  side by side and finish in about the same time; with one solver they would take four times as long.

## What it supports saying

> Of the tools whose own pages I could read, goalwise is the only one I found that combines Indian household inputs, simulated ranges, one
> optimiser across several prioritised goals, and loan and lump-sum decision tools, in a free tool with no sign-up. This is a comparison of
> features from public pages, not of accuracy, and several competitors could not be read.

It does not support "the best tool", "more accurate than", or "no other tool does this".

## Sources (pages read)

- Groww: https://groww.in/calculators, https://groww.in/calculators/sip-calculator, https://groww.in/calculators/retirement-calculator
- INDmoney: https://www.indmoney.com/calculators, https://www.indmoney.com/calculators/sip-calculator, https://www.indmoney.com/calculators/retirement-calculator
- Fidelity: https://www.fidelity.com/go/guidance/retirement-methodology
- ProjectionLab: https://projectionlab.com/pricing, https://projectionlab.com/monte-carlo, https://projectionlab.com/
- Boldin: https://boldin.com/
- Empower: https://www.empower.com/tools/retirement-planner
- FIRECalc: https://firecalc.com/, https://firecalc.com/dev/faq.php
- cFIREsim: https://alistair-marshall.github.io/cFIREsim-open, https://alistair-marshall.github.io/cFIREsim-open/faq.html
- Portfolio Visualizer: https://www.portfoliovisualizer.com/, https://www.portfoliovisualizer.com/monte-carlo-simulation, https://www.portfoliovisualizer.com/pricing

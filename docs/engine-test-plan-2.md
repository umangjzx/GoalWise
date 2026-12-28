# Second engine test: a fairer 60/40, and a new rule for change 1

Written 28 December 2026, after the first test (`engine-test-results.md`) and **before** anything below was built or run.

## Why

1. The optimiser's lead came from households that cannot afford everything. The 60/40 it was compared with pays goals as they fall due, so it spends
   on a home and then runs short for education. A sensible family would hold money back. The claim has to survive that comparison.
2. Change 1 (no shortfall tolerance on a high-priority bill due now) raised high-priority funding but failed a rule that did not allow for money being
   gone, or being held for another high-priority goal. It gets a new rule and new households. The first result stands as a fail.

## The fairer opponent: "60/40, important goals first"

Same 60% equity, 40% debt mix, rebalanced yearly, in one pool. Only the payment rule differs:

- **Protected goals** (high-priority) are paid when due, as far as the money goes. This is the same as now.
- **Other lump-sum goals** (the home) are paid only from money not needed for goals that matter more: every protected goal still to come, and every goal with a
  higher priority number.
- **Money to hold back** is worked out as a careful family could with a SIP calculator: grow each such goal at 6% inflation, discount it at the 8% a year the existing SIP
  strategies assume for 3 to 6 years ahead, and subtract the savings still to be made before it is due, discounted the same way. With several goals, take the largest
  amount needed at any of their due dates. One full medical bill is held back until it has happened. Retirement counts as its corpus.
- A flexible goal waits while it cannot be paid in full from the free money. In its last possible year it gets whatever is free.

It uses no simulation and no optimiser, only today's costs and wealth. The three numbers above will not be adjusted after seeing results.

## Strategies

| | Mix | Important goals |
|---|---|---|
| 60/40 | fixed | paid as goals fall due |
| **60/40, important goals first** | fixed | money held back |
| A. Current app default | optimiser | 25% tolerance on every protected goal |
| B. Change 1 | optimiser | no tolerance on a protected bill due now |

Change 2 (Bayes-Stein) is dropped after the first test.

## Households and windows

24 new households, same generator and rules as the first test, seed 20261229, eight at each need level (0.7, 1.0, 1.4 times resources). RETIREMENT goes to the 12 oldest and,
as in the app, is not marked protected. Starts FY2008 to FY2016, 10 years, 3 event draws. Solver settings as in the restarted first run (8 solvers, 30 s,
180 s for the retry). The 18 households already used are re-run for the new 60/40 only and reported separately, because their other results are known.

## Questions and rules, fixed now

"Clear" means more than 2.3 standard errors over the 9 start years. Main measures as before: share of paths with every protected goal fully funded, and
the priority-weighted score.

**Question 1. Adopt change 1?** Yes only if all three hold:
- the share with every protected goal funded is clearly higher for B than for A;
- B's score is no more than 0.005 below A's;
- average retirement funding, in households with that goal, is no more than 5 points below A's.

**Question 2. Is the optimiser better than the fairer 60/40?** Use B if question 1 says yes, otherwise A.
- **Better:** one main measure clearly ahead and the other no more than 0.01 behind.
- **Behind:** one main measure clearly behind, and not "better".
- **Level:** anything else.

**Question 3. Is it better for stretched households?** The same rule on the eight households at 1.4 only. This is the claim we now want to make, so it is tested directly.

**What each answer to question 3 means for the report**

| Result | What we may say |
|---|---|
| Better | Goalwise protects important goals better than 60/40, even when the 60/40 family holds money back for them |
| Level | The gain comes from putting important goals first. Goalwise works out how, but a careful family could do about as well with a simple rule |
| Behind | A simple rule does better than the optimiser for these families, and the report must say so |

## Commitments

One full run. No change to settings or rules after seeing results; a bug fix means a full re-run, reported as such. Every household is reported. Fallbacks to 60/40 above 2% of a
strategy's yearly decisions are reported beside its result. The new payment rule gets its own tests, including a hand-worked example, before the run.

**Cost.** The first test took about an hour for 12 households with three optimiser versions. With 24 households and two versions, about 1.5 to 2 hours.

## Known limits

- Same nine overlapping windows and one market history as before.
- The change 1 rule was written knowing the first results. In those, retirement funding fell 21 points in stretched households, so the retirement condition may well fail.
  It is there because that loss matters to a family, not to make the result come out either way.
- Question 3 rests on eight households.
- The fairer 60/40 is one reasonable version of a careful family, not the best possible simple rule.

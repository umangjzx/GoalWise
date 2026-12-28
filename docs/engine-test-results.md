# Engine test: results

> **Later result:** the second test (`engine-test-2-results.md`) found that a 60/40 family that holds money back for important goals protects them more often than the
> optimiser does, and that change 1 passes its new rule on new households. Read the claim at the end of this page together with that result.

Run on 28 December 2026 by the rules in `engine-test-plan.md`, which were committed before the run. Tables: `results/engine_test_new/`,
`results/engine_test_existing/`. Reprint: `python scripts/engine_test.py --set new --report`.

A is the current app default, B adds change 1 (no shortfall tolerance on a high-priority bill due now), D adds change 2 as well (Bayes-Stein averages).

## Main test: 12 new households, 324 paths per strategy

| | 60/40 | A | B | D |
|---|---|---|---|---|
| Priority-weighted score | 0.875 | 0.895 | 0.899 | 0.886 |
| All high-priority goals fully funded | 47.2% | 44.4% | 62.3% | 59.6% |
| Average worst-10% shortfall | 0.388 | 0.307 | 0.324 | 0.343 |
| Median leftover wealth, today's Rs lakh | 26.7 | 23.4 | 19.7 | 18.8 |

| Difference | Score (SE) | All high-priority funded (SE) |
|---|---|---|
| B - A | +0.004 (0.002), clear | +17.9 points (4.4), clear |
| D - B | -0.013 (0.002), clear | -2.8 points (2.9), not clear |
| D - 60/40 | +0.012 (0.007), not clear | +12.4 points (5.3), clear |
| B - 60/40 | +0.025 (0.005), clear | +15.1 points (4.2), clear |

**Verdicts by the rules**

| Question | Verdict | Why |
|---|---|---|
| Adopt change 1? | **No** | B had to pay in full all 139 affordable bills that A underpaid; it paid 123 |
| Adopt change 2? | **No** | Score 0.013 below B; the limit was 0.005 |
| Does D beat 60/40? | **Yes** | High-priority funding is clearly ahead and the score is not behind |

No yearly decision fell back to 60/40.

## Second check: the six existing households, 162 paths per strategy

Nothing is clearly different from anything else. Scores: 60/40 0.909, A 0.907, B 0.909, D 0.907. All high-priority goals funded: 76.5%, 79.0%, 80.9%, 78.4%.
B paid all 7 bills that A underpaid. By the rules, D is level with 60/40. Five of A's and of B's 1,620 yearly decisions, and two of D's, fell back to 60/40 (0.3% or less).

## Looking closer (done after seeing the results, so weaker evidence)

**Where the lead over 60/40 comes from.** B minus 60/40, by how much the household needs relative to what it has:

| Need / resources | Score (SE) | All high-priority funded (SE) |
|---|---|---|
| 0.7 | -0.001 (0.004) | +0.9 points (4.5) |
| 1.0 | -0.001 (0.010) | +6.5 points (5.5) |
| 1.4 | +0.076 (0.006) | +38.0 points (7.9) |

The whole score lead is in the four stretched households. There 60/40 pays goals as they fall due, so it funds 78% of the home and only 64% of education
and 37% of retirement; B funds 21%, 96% and 75%. This is a gain from respecting priorities, not from better investing. A 60/40 mix that held
money back for important goals was not tested and might close much of it.

**What change 1 costs.** In the stretched households retirement funding falls from 95% (A) to 75% (B). Retirement is not marked high-priority in the generated
households, so it has no limit protecting it.

**The 16 bills B paid short.** In 10, B no longer had enough money for the bill by then. The other 6 come from three distinct decisions, replayed with
`scripts/replay_underpaid_bills.py`:

| Decision | As run | Almost exact solve | No limit on later goals |
|---|---|---|---|
| h01, start 2009, year 5 | 90.1% | 90.1% | 100% |
| h10, start 2012, year 2, draws 0 and 1 | 99.7% | 99.7% | 100% |
| h10, start 2012, year 2, draw 2 | 90.6% | 90.6% | 100% |

So the optimiser was holding money for other high-priority goals still to come (a second child's education and a possible medical bill; the replay did not separate them). It is not a solver error.
The rule did not foresee either case. It is not being changed after the fact: change 1 failed it.

## What can be said

> When a family cannot afford everything, Goalwise protects its important goals much better than a 60/40 mix that pays goals as they fall due. When it can
> afford most of them, the two are about level.

Limits: generated households, nine overlapping windows from one market history, and the "beats" verdict belongs to version D, which is not being adopted.
B's lead over 60/40 was calculated the same way but was not one of the questions fixed in advance.

## Status

Both changes stay switched off. Adopting change 1 would need a new rule, written first, and new households.

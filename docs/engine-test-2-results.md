# Second engine test: results

Run on 28 December 2026 by the rules in `engine-test-plan-2.md`, committed before anything was built or run. Tables: `results/engine_test_2/` (24 new households),
`results/engine_test_2_seen/` (the 18 used before). Reprint the verdicts: `python scripts/engine_test_2.py --report`.

**Interruption.** One solver process was terminated abruptly during the last household (k24) and the run stopped. The cause is unknown. No verdict had been calculated. The 23
finished households were kept and k24 was run again with the same committed code, households and rules; it finished without errors.

## Main test: 24 new households, 648 paths per strategy

A is the current app default. B adds change 1 (no shortfall tolerance on a protected bill due now). "Careful 60/40" is the new opponent, which holds money back for
more important goals before paying for the home.

| | 60/40 | Careful 60/40 | A | B |
|---|---|---|---|---|
| Every protected goal fully funded | 61.4% | **81.3%** | 66.2% | 72.7% |
| Priority-weighted score | 0.903 | 0.902 | 0.903 | 0.908 |
| Average worst-10% shortfall | 0.311 | 0.309 | 0.328 | 0.309 |
| Median leftover wealth, today's Rs lakh | 22.4 | 31.8 | 25.4 | 24.9 |
| Average share funded: education | 92% | 97% | 95% | 96% |
| medical | 97% | 99% | 96% | 99% |
| retirement | 78% | 92% | 89% | 88% |
| home | 88% | 51% | 67% | 65% |

## Verdicts by the rules

| Question | Verdict | Why |
|---|---|---|
| 1. Adopt change 1? | **Yes** | Protected goals +6.5 points (SE 1.2, clear); score +0.005 (at least -0.005 needed); retirement -1.4 points (at most 5 allowed) |
| 2. Is the optimiser (B) better than the careful 60/40? | **Behind** | Protected goals -8.6 points (SE 1.3, clear); score +0.006 (SE 0.004, not clear) |
| 3. The same for the eight stretched households? | **Behind** | Protected goals -8.3 points (SE 2.6, clear); score +0.010 (SE 0.005, not clear) |

Five of B's and five of A's 6,480 yearly decisions fell back to 60/40 (0.1%).

## Looking closer (done after seeing the results, no rule attached)

- **Not near misses.** Counting a protected goal as met at 95%, 90% or 80% paid, B is still 6 to 7 points behind the careful 60/40.
- **At every need level.** B minus careful 60/40 on protected goals: -12.0 points at 0.7, -5.6 at 1.0, -8.3 at 1.4 times resources.
- **What the careful family gives up is the home**: 51% funded on average against 65% for B, and 10% against 40% in stretched households. That is why the scores are level.
  The optimiser spreads money over more goals; the careful rule protects the important ones more firmly.
- **Why B still misses protected bills:** of 194 it underpaid, 172 came when the money had already gone and 22 when it had enough. The 25% tolerance still applies to protected
  goals that lie ahead, which is a likely reason but was not tested.
- **Against the plain 60/40**, B funds every protected goal in 11.3 points more of the paths (SE 2.1, clear), with a level score. The careful rule gains 19.9 points (SE 2.0).
- **The 18 earlier households** give the same picture. Protected goals, B minus careful 60/40: -13.0 points (SE 3.2, clear) on the first test's 12, and -3.7 (SE 1.9, not clear) on the
  original six, where B's score is ahead by 0.020 (SE 0.008, clear).

## What can be said

> Most of the gain over an ordinary 60/40 comes from putting important goals first. Goalwise does this better than a 60/40 family that pays goals as they fall due, but a careful
> family that holds money back with a simple rule protects its important goals more often still. Goalwise funds more of the home in exchange, and the overall scores are level.

The first test's stronger wording, that Goalwise "protects its important goals much better than a 60/40 mix", should only be used with "that pays goals as they fall due", and
followed by this result.

## Limits

Generated households; nine overlapping windows from one market history; eight households behind question 3; one version of a careful family. The score gives credit for part-funded
homes and the protected-goal measure does not, so which strategy looks better depends on how much a family values the home.

## Status

Change 1 was switched on in the app on 28 December 2026 (`build_case` in `src/api/service.py`): a protected fixed-date goal due this year (year 0) gets a 0% shortfall
limit unless the request sets its own. A plan with no such goal is unchanged; the rule matters when a bill has arrived and the plan is made again. The back-test code keeps it
off by default (`due_now_strict`), so the saved results, including the back-test page of the app, are still those of the earlier settings and can be reproduced.

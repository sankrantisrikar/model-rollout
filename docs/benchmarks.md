# Benchmarks

Everything here is simulated traffic. The tables are generated from `results/` by `python -m bench.report`, and CI checks that they match.

## Runs

<!-- table:runs -->
| File | Date (UTC) | Commit | Time | Load average |
| --- | --- | ---: | ---: | ---: |
| `results/compare.json` | 2026-12-23 22:46 | `eacce53` | 242 s | 4.2 → 5.6 |
| `results/peeking.json` | 2026-12-23 22:46 | `eacce53` | 33 s | 5.6 → 5.4 |
<!-- end -->

Apple M4, 10 cores, 16 GB, three worker processes. The machine was shared, so the load average is listed. It affects the running time only: every result is a seeded simulation and does not depend on speed.

## The simulated world

120 requests a minute from 60,000 people. 30 minutes of shadow, then at most 480 minutes of canary. The latency spike and the drift begin at minute 70. Rates below were measured on 40 separate seeds, after minute 70.

<!-- table:truth -->
| Scenario | Unsolved, old | Unsolved, new | Difference in points | Slow, old | Slow, new |
| --- | ---: | ---: | ---: | ---: | ---: |
| Healthy | 20.7% | 20.6% | -0.06 ± 0.02 | 0.8% | 0.8% |
| Small regression | 20.7% | 24.9% | +4.20 ± 0.03 | 0.8% | 0.8% |
| Large regression | 20.7% | 36.6% | +15.96 ± 0.05 | 0.8% | 0.8% |
| Latency spike | 20.7% | 20.6% | -0.06 ± 0.02 | 0.8% | 23.0% |
| Input drift | 27.0% | 26.9% | -0.06 ± 0.02 | 0.8% | 0.8% |
<!-- end -->

"Slow" means over 300 ms. In the drift scenario both versions get worse by about 6 points and the difference stays at zero.

The policy settings were fixed in [decisions.md](decisions.md) before any run. The model regressions were sized before any policy ran. Seeds 10,000 to 11,999 are used here; seeds below 10,000 were used while writing the code.

## Good versions

<!-- table:good -->
| Good version | Policy | False rollback (95%) | Minutes to promote |
| --- | --- | ---: | ---: |
| Healthy | Fixed schedule | 0.0% (0.0 to 0.2) | 90 (90 to 90) |
| Healthy | Repeated z-test | 14.1% (12.7 to 15.7) | 71 (68 to 89) |
| Healthy | **Guarded** | 3.0% (2.3 to 3.8) | 104 (72 to 168) |
| Input drift | Fixed schedule | 0.0% (0.0 to 0.2) | 90 (90 to 90) |
| Input drift | Repeated z-test | 66.8% (64.7 to 68.8) | 72 (68 to 97) |
| Input drift | **Guarded** | 2.9% (2.3 to 3.8) | 111 (73 to 194) |
<!-- end -->

## Bad versions

"Missed" means promoted. Minutes count from the start of the harm (minute 30 or 70) to the rollback: median, with the 10th to 90th percentile. "Users on it" counts from the start of the harm to minute 510, for all rollouts.

<!-- table:bad -->
| Bad version | Policy | Missed (95%) | Minutes to detect | Users on it |
| --- | --- | ---: | ---: | ---: |
| Small regression | Fixed schedule | 100.0% (99.8 to 100.0) | never | 33,749 ± 5 |
| Small regression | Repeated z-test | 3.1% (2.4 to 4.0) | 61 (38 to 84) | 1,999 ± 252 |
| Small regression | **Guarded** | 0.1% (0.0 to 0.4) | 91 (59 to 144) | 2,734 ± 88 |
| Large regression | Fixed schedule | 100.0% (99.8 to 100.0) | never | 33,749 ± 5 |
| Large regression | Repeated z-test | 0.0% (0.0 to 0.2) | 38 (35 to 40) | 226 ± 2 |
| Large regression | **Guarded** | 0.0% (0.0 to 0.2) | 33 (25 to 48) | 258 ± 7 |
| Latency spike | Fixed schedule | 100.0% (99.8 to 100.0) | never | 33,554 ± 5 |
| Latency spike | Repeated z-test | 0.0% (0.0 to 0.2) | 1 (1 to 2) | 43 ± 1 |
| Latency spike | **Guarded** | 0.0% (0.0 to 0.2) | 4 (3 to 6) | 130 ± 2 |
<!-- end -->

The interval of the median itself:

<!-- table:median -->
| Scenario | Policy | Detections | Median minutes (95%) |
| --- | --- | ---: | ---: |
| Small regression | Repeated z-test | 1938 | 61 (60 to 62) |
| Small regression | **Guarded** | 1987 | 91 (89 to 94) |
| Large regression | Repeated z-test | 2000 | 38 (37 to 38) |
| Large regression | **Guarded** | 1989 | 33 (32 to 33) |
| Latency spike | Repeated z-test | 1943 | 1 (1 to 1) |
| Latency spike | **Guarded** | 1962 | 4 (4 to 5) |
<!-- end -->

## Reasons and side effects

<!-- table:details -->
| Scenario | Policy | Reason for the last decision | Rolled back before the harm | Ran out of time | Extra unsolved questions |
| --- | --- | ---: | ---: | ---: | ---: |
| Healthy | Fixed schedule | schedule 2000 |  | 0 | -33 ± 1 |
| Healthy | Repeated z-test | within tolerance 1717, slow 69, unsolved 214 |  | 0 | -29 ± 1 |
| Healthy | **Guarded** | within tolerance 1940, slow 20, unsolved 40 |  | 0 | -31 ± 1 |
| Small regression | Fixed schedule | schedule 2000 | 0 | 0 | 2,083 ± 3 |
| Small regression | Repeated z-test | within tolerance 62, slow 50, unsolved 1888 | 0 | 0 | 107 ± 16 |
| Small regression | **Guarded** | within tolerance 2, slow 20, unsolved 1978 | 11 | 0 | 124 ± 4 |
| Large regression | Fixed schedule | schedule 2000 | 0 | 0 | 7,935 ± 5 |
| Large regression | Repeated z-test | slow 9, unsolved 1991 | 0 | 0 | 37 ± 0 |
| Large regression | **Guarded** | slow 20, unsolved 1980 | 11 | 0 | 42 ± 1 |
| Latency spike | Fixed schedule | schedule 2000 | 0 | 0 | -33 ± 1 |
| Latency spike | Repeated z-test | slow 1951, unsolved 49 | 57 | 0 | 0 ± 0 |
| Latency spike | **Guarded** | slow 1982, unsolved 18 | 38 | 0 | 0 ± 0 |
| Input drift | Fixed schedule | schedule 2000 |  | 0 | -31 ± 1 |
| Input drift | Repeated z-test | within tolerance 664, slow 74, unsolved 1262 |  | 0 | -11 ± 1 |
| Input drift | **Guarded** | within tolerance 1941, slow 20, unsolved 39 |  | 0 | -28 ± 1 |
<!-- end -->

- Some rollbacks are right for the wrong reason. In the regression scenarios, "slow" was a false alarm that happened to stop a bad version.
- "Rolled back before the harm" counts false alarms that came during shadow mode or, in the latency scenario, before minute 70. They are not counted as detections.
- "Extra unsolved questions" is the average number compared with staying on the old version, up to minute 510.

## Same traffic, different mistakes

In how many of the 2,000 rollouts did only one of the two policies make the mistake?

<!-- table:paired -->
| Scenario | Mistake | Only the z-test | Only ours | p (exact McNemar) |
| --- | --- | ---: | ---: | ---: |
| Healthy | False rollback | 242 | 19 | < 0.001 |
| Small regression | Missed | 60 | 0 | < 0.001 |
| Large regression | Missed | 0 | 0 | 1.000 |
| Latency spike | Missed | 0 | 0 | 1.000 |
| Input drift | False rollback | 1282 | 5 | < 0.001 |
<!-- end -->

## Drift attention

300 rollouts per row. The monitor compares the last 1,200 questions with the training questions.

<!-- table:drift -->
| Scenario | Attention raised (95%) | Minutes after the drift began |
| --- | ---: | ---: |
| Healthy | 0.0% (0.0 to 1.3) | never |
| Small regression | 0.0% (0.0 to 1.3) | never |
| Large regression | 0.0% (0.0 to 1.3) | never |
| Latency spike | 0.0% (0.0 to 1.3) | never |
| Input drift | 100.0% (98.7 to 100.0) | 7 (6 to 7) |
<!-- end -->

## Reading a test many times

Two identical versions, 50% share, 20,000 votes, 4,000 runs. Intended rate of false alarms: 2.5%.

<!-- table:peeking -->
| Times read | z-test, false alarms | Ours, false alarms |
| ---: | ---: | ---: |
| 1 | 2.9% (2.4 to 3.4) | 0.1% (0.0 to 0.2) |
| 5 | 7.1% (6.4 to 8.0) | 0.2% (0.1 to 0.5) |
| 20 | 12.9% (11.9 to 13.9) | 0.5% (0.4 to 0.8) |
| 100 | 18.1% (16.9 to 19.3) | 0.9% (0.7 to 1.3) |
| 500 | 22.4% (21.2 to 23.7) | 1.3% (1.0 to 1.7) |
<!-- end -->

Our test stays under its limit but does not reach it, so it is cautious.

## The price of reading at any time

Votes needed in total at a 50% share. The z-test column is the textbook sample size for one single reading, not a simulation. Ours is from 1,000 runs, read every 40 votes.

<!-- table:price -->
| True harm | z-test read once, 80% power | Ours, 80% found by | Ours, half found by |
| --- | ---: | ---: | ---: |
| +4 points | 3,425 | 6,368 | 3,760 |
| +8 points | 902 | 1,728 | 1,040 |
| +16 points | 243 | 520 | 340 |
<!-- end -->

For the same 80% power, ours needs about twice the votes. Half of its runs finish with 10 to 40% more votes than the single reading needs.

## What to be careful with

- The z-test waits for 100 votes of the new version before its first reading, a common rule. Ours has no minimum. That is why ours is faster on the large regression.
- The two tests differ in two ways at once: repeated reading, and pooling votes from different times. The healthy scenario shows mostly the first. The drift scenario adds the second.
- The fixed schedule promotes every version, good or bad, by construction.
- One world, one set of rates. Other base rates, delays or traffic would change every number.

# Benchmarks

Everything here is simulated traffic. The tables are generated from `results/` by `python -m bench.report`, and CI checks that they match.

## Runs

<!-- table:runs -->
<!-- end -->

Apple M4, 10 cores, 16 GB, three worker processes. The machine was shared, so the load average is listed. It affects the running time only: every result is a seeded simulation and does not depend on speed.

## The simulated world

120 requests a minute from 60,000 people. 30 minutes of shadow, then at most 480 minutes of canary. The latency spike and the drift begin at minute 70. Rates below were measured on 40 separate seeds, after minute 70.

<!-- table:truth -->
<!-- end -->

"Slow" means over 300 ms. In the drift scenario both versions get worse by about 6 points and the difference stays at zero.

The policy settings were fixed in [decisions.md](decisions.md) before any run. The model regressions were sized before any policy ran. Seeds 10,000 to 11,999 are used here; seeds below 10,000 were used while writing the code.

## Good versions

<!-- table:good -->
<!-- end -->

## Bad versions

"Missed" means promoted. Minutes count from the start of the harm (minute 30 or 70) to the rollback: median, with the 10th to 90th percentile. "Users on it" counts from the start of the harm to minute 510, for all rollouts.

<!-- table:bad -->
<!-- end -->

The interval of the median itself:

<!-- table:median -->
<!-- end -->

## Reasons and side effects

<!-- table:details -->
<!-- end -->

- Some rollbacks are right for the wrong reason. In the regression scenarios, "slow" was a false alarm that happened to stop a bad version.
- In the latency scenario, a rollback before minute 70 is a false alarm too. It is not counted as a detection.
- "Extra unsolved questions" is the average number compared with staying on the old version, up to minute 510.

## Same traffic, different mistakes

In how many of the 2,000 rollouts did only one of the two policies make the mistake?

<!-- table:paired -->
<!-- end -->

## Drift attention

300 rollouts per row. The monitor compares the last 1,200 questions with the training questions.

<!-- table:drift -->
<!-- end -->

## Reading a test many times

Two identical versions, 50% share, 20,000 votes, 4,000 runs. Intended rate of false alarms: 2.5%.

<!-- table:peeking -->
<!-- end -->

Our test stays under its limit but does not reach it, so it is cautious.

## The price of reading at any time

Votes needed in total at a 50% share. The z-test column is the textbook sample size for one single reading, not a simulation. Ours is from 1,000 runs, read every 40 votes.

<!-- table:price -->
<!-- end -->

Ours needs about twice the votes for the same 80% power, but half of the runs finish much earlier.

## What to be careful with

- The z-test waits for 100 votes of the new version before its first reading, a common rule. Ours has no minimum. That is why ours is faster on the large regression.
- The two tests differ in two ways at once: repeated reading, and pooling votes from different times. The healthy scenario shows mostly the first. The drift scenario adds the second.
- The fixed schedule never misses a good version and never stops a bad one, by construction.
- One world, one set of rates. Other base rates, delays or traffic would change every number.

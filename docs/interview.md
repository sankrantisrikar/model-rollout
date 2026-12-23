# Interview notes

## The project in 30 seconds

A new model gets 5% of users, then 25%, then 50%. Every minute the controller asks whether it is worse. An ordinary test breaks when you read it every minute, so I used evidence that stays valid at any time. In 2,000 simulated rollouts it stopped 3% of good versions, where a repeated z-test stopped 14%, and 67% when the traffic changed. The price is time: a small regression takes about 90 minutes to catch instead of 60.

## Critical code, in reading order

1. `SequentialTest.add` in `rollout/evidence.py`. Turns a vote into `z`, whose average is the difference between the versions.
2. `Wealth.add`. Multiplies the money by `1 + bet * z`. The bet is small enough that money never reaches zero.
3. `_past_rate`. Uses only votes before the current one. Including the current one would break the guarantee.
4. `Tested.decide` in `rollout/policy.py`. All rules in one short function. Drift is not an argument.
5. `Router.handle` in `rollout/router.py`. Reads the route once, so a request belongs to one route.
6. `Store.finish_minute` and `Controller._process`. Commit first, then switch the router.
7. `Controller._recover`. Rebuilds everything from stored votes.

## Likely questions

**Why does reading a z-test every minute fail?** Each reading is another chance to cross the line by luck. The 2.5% holds for one reading. With 500 readings it became about 22%.

**Why does yours not fail?** If the new version is not worse, the gambler's money does not grow on average. Ville's inequality says such money ever reaches 40 with probability at most 1/40. "Ever" covers all readings.

**Why weight by the share?** At 5% share, one vote of the new version stands for 20 users. After weighting, `z` averages to the difference at that moment, whatever the share is. So votes from different stages can be added up, and a hard hour affects both sides.

**Why several bet sizes?** The best bet depends on how bad the version is, which is unknown. Six sizes share the money. The best one dominates and the rest cost at most a factor of six.

**Why one vote per user?** Requests of one person are related. Also, a new user's version is a fresh coin toss given the past. For a returning user it is already known, and the bet would no longer be fair.

**Why not use labels in shadow mode?** Users rate only the article they saw. When the versions disagree, nobody knows whether the other article would have helped. If the outcome did not depend on the answer, paired labels in shadow would be better than a canary.

**How do late labels bias a canary?** While the share grows, the new version's users are younger on average, so fewer of their reports have arrived. The new version looks too good. Reading each vote after the same 20 minutes removes that.

**What happens if the controller crashes?** Before the commit, nothing happened and the minute is processed again. After the commit, the decision is stored but the router may still use the old route until the restart. The demo shows five such minutes.

**Is the guard faster than the z-test?** No, except for large harm, where it needs no minimum number of votes. It is more trustworthy, not faster.

**What went wrong during the build?** The planted-bug check found a gap: when a retry overtook a slow first try during a rollback, no test checked that both callers got the same answer. The code was right, the test was missing.

## Answer these without help

1. Show that `z` averages to the difference in rates, for any share. Which step needs the version to be a coin toss given the past?
2. A teammate wants to raise the share when evidence looks good and lower it when it looks bad. Does the guarantee survive? What must be true about when the share is chosen?
3. Reports now take up to two days. What would you change in the stages, the label window and the metric, and what would each change cost?

## Resume bullets

- Built a guarded model-release controller (shadow, sticky canary, automatic rollback) with an anytime-valid sequential test; in 2,000 simulated rollouts per scenario it cut false rollbacks from 14.2% to 3.0% against a repeated z-test, and from 66.8% to 3.0% under input drift, while missing 0.1% of small regressions.
- Made rollbacks crash-safe with transactional decisions and evidence rebuilt from stored votes; verified with SIGKILL and concurrent-traffic tests, and with 18 of 18 planted bugs caught.

# Design decisions

Sections 1 to 10 were written before any code or result existed. Later changes are listed at the end, with the reason.

## 1. The question

How fast can a guarded rollout stop a bad model without stopping good ones?

Two mistakes matter, and they pull against each other: rolling back a good version (**false rollback**) and promoting a bad one (**missed regression**). Speed is measured in minutes and in users exposed.

## 2. The product being simulated

A help page. A person asks a question, a small model picks one of four articles, and the person may later report "this did not solve it". People, questions, reports and response times are synthetic. The models are real: softmax regressions trained locally with numpy and stored as versioned files with a checksum.

**Why this product.** Only the article that was shown gets feedback. When two versions pick different articles, shadow mode shows that they differ but not who is right. So a canary with real users is needed, and exposure has a cost. If the outcome did not depend on the answer shown, shadow mode with paired labels would be enough and a canary would be the wrong tool.

## 3. Stages

Shadow (30 minutes, the new version answers in secret) → 5% → 25% → 50% → 100%.

- 5% needs 100 finished challenger votes to advance, 25% needs 300.
- 50% → 100% needs proof that the new version is not worse by more than the tolerance.
- No proof after 480 minutes of canary: the old version stays. This is reported as "ran out of time", not as a detection.

## 4. Routing

`sha256(rollout id + user id)` gives each user a fixed position between 0 and 1. Below the current share means the new version. So a user keeps the same version, raising the share only adds users, and a new rollout reshuffles everyone.

## 5. What counts as one observation

**One vote per user**: the first request after the canary starts. The same person's requests are related, and counting them all would make the evidence look stronger than it is. It also keeps the test exact: a new user's position is unknown until that moment, so their version is a fresh coin toss with the current share as its probability.

**Late labels.** A report counts if it arrives within 20 minutes. A vote is read only when its 20 minutes are over, for both versions. Counting earlier would compare a young challenger group with an older champion group. Reports after 20 minutes are stored and counted, but never change a vote.

## 6. The test

Two guards: **unsolved** (read after 20 minutes) and **slow or failed** (over 300 ms, or an exception; read at once).

For each vote, `z = (y - centre) * (1/share if challenger, else -1/(1 - share))`. Its average is exactly the difference between the versions, whatever the share is at that moment. `centre` is the past average, which only cuts noise.

Evidence is the wealth of a gambler who bets on "the challenger is worse": `wealth *= 1 + bet * z`, with the bet chosen before the outcome is seen. If the challenger is not worse, wealth is a non-negative supermartingale. Ville's inequality then says it reaches `1/alpha` with probability at most `alpha`, **over the whole rollout, however often anyone looks**. Six bet sizes each get a sixth of the money, so none has to be tuned.

| Decision | Null hypothesis | Level |
|---|---|---|
| Roll back | Not worse than the old version | 0.025 per guard, 0.05 in total |
| Promote | Worse by at least the tolerance: 3 points unsolved, 2 points slow | 0.05; both guards must pass |

A version that is worse by less than the tolerance may end either way. That is what a tolerance means.

## 7. Policies compared

All see the same traffic.

- **Fixed schedule**: 30 minutes per stage, no guard.
- **Repeated test**: the same stages, votes, levels and minimums as ours, but a normal two-sample z-test read every minute. Only the mathematics differs.
- **Guarded**: this project.

## 8. Scenarios

Healthy, small regression, large regression, latency spike and input drift. In the drift scenario, harder questions arrive and *both* versions do worse, so the new version is not to blame. Sizes of the regressions are set by how the models are trained and are measured before any policy runs. No policy setting is tuned on the results.

## 9. Drift

Population stability index of recent inputs against the training inputs. Above 0.2 raises attention. The policy never receives it, so it cannot cause a rollback.

## 10. Safety of the machinery

- SQLite holds the truth. A decision, the new route and the last processed minute are written in one transaction. The router changes after the commit. After a crash, the router loads the stored route and the evidence is rebuilt from the stored votes.
- A request reads the route once. Its id is unique, so a retry returns the stored answer.
- If the challenger raises an exception, the champion answers, and the failure counts against the challenger.
- Shadow calls run on their own thread with a bounded queue, after the user's answer exists.

**Two ways to run.** The live path handles one request at a time through the router, store and controller. Benchmarks need tens of thousands of rollouts, so a vectorised simulator uses the same evidence and policy code. A test requires both to make identical decisions.

**Out of scope:** several machines, a real network, monitoring after promotion, and several challengers at once.

## Changes made while building

- **A rollback before the harm is not a detection.** The first benchmark run counted lucky false alarms before minute 70 as very fast detections in the latency scenario. They are now counted separately. The policies did not change.
- **A missing test.** The first planted-bug run missed one bug: a retry that overtakes a slow first try could give the two callers different answers. The code was right. A test now covers it.
- **Fault shown in the demo.** The crash after the commit leaves the router on the old route until the restart. We kept this and show it, because a second path that switches the router would need its own crash handling.
- **Not built:** a comparison with one vote per request instead of per user. The reason for one vote per user is in section 5, but we did not measure its size.

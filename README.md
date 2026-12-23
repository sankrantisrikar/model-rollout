# Model Rollout

Releases a new machine-learning model to a few users first, and takes it back by itself when the evidence says it is worse.

[![tests](https://github.com/sankrantisrikar/model-rollout/actions/workflows/ci.yml/badge.svg)](https://github.com/sankrantisrikar/model-rollout/actions/workflows/ci.yml)

![The guided demo: shadow mode, a good version promoted, the same version wrongly stopped by a z-test, a bad version and a slow version rolled back, drift without a rollback, and a controller crash](docs/media/demo.gif)

This is a real recording of the app running locally ([video](docs/media/demo.mp4)). You can also [click through a recorded run](https://sankrantisrikar.github.io/model-rollout/demo/). That page replays saved results, with no server behind it.

```bash
git clone https://github.com/sankrantisrikar/model-rollout.git
cd model-rollout
make demo
```

Needs Python 3.13. No API key and no account. All traffic is simulated.

## The problem

A new model can look fine in offline tests and still be worse for users. So teams send it a small share of traffic and watch. Two things go wrong:

- **They watch too often.** An ordinary significance test is made to be read once. Read every minute, it will sooner or later call a good model bad.
- **They compare different hours.** While the share grows, most of the new model's users arrive late. If the questions got harder in the meantime, the new model takes the blame.

The question here: **how fast can a guarded rollout stop a bad model without stopping good ones?**

## How it works

```mermaid
flowchart LR
    u["User request"] --> r["Router<br>same user, same version"]
    r -->|"share, e.g. 5%"| n["New version"]
    r -->|"everyone else"| o["Old version"]
    r -.->|"shadow copy, answer never shown"| n
    n --> s[("SQLite<br>requests, late reports,<br>decisions")]
    o --> s
    s --> e["Evidence<br>one vote per user"]
    e --> p{"Policy, every minute"}
    p -->|"advance, promote or roll back"| r
    d["Input drift"] -.->|"attention only"| h["A person"]
```

The product is a help page: a small model picks an article, and the user may report "this did not solve it" some minutes later.

1. **Shadow, 30 minutes.** The new version answers in secret. This finds slow and failed answers. It cannot find wrong ones, because only an article that was shown gets feedback.
2. **Canary at 5%, 25%, 50%.** Each user votes once. A vote is read 20 minutes later, so late reports count equally for both versions.
3. **Decision.** The evidence works like a gambler's money: bet that the new version is worse, at fair odds if it is not. Turning 1 into 40 has a chance of at most 1 in 40 for a good version, **however often you look**. At 40 the version is rolled back. A second bet must show that it is not worse by more than the tolerance before it gets everyone.

The core is about 60 lines: [`rollout/evidence.py`](rollout/evidence.py).

![A rollback: the traffic share, and the evidence line crossing its boundary](docs/media/rollout.png)

## Results

2,000 simulated rollouts per row. All three policies see the same traffic. The z-test has the same stages, votes and error levels as ours; only the mathematics differs. It waits for 100 votes of the new version before its first reading, as is common, and has no shadow check.

**Good versions: how often are they stopped by mistake?**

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

**Bad versions: how often are they missed, and how long does it take?** Minutes are the median, with the 10th to 90th percentile. "Users on it" is an average ± its 95% interval.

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

What this says:

- **The guard rarely stops a good version, and drift does not fool it.** The repeated z-test blames the new version for harder questions in two of three rollouts.
- **It has a price: time.** A small regression takes about 90 minutes, half an hour longer than with the z-test, and a good version waits longer for promotion. A slow version is caught in 4 minutes instead of 1.
- **Any guard beats none.** On a fixed schedule, a bad version reaches almost every active user.

**Why reading often matters.** Two identical versions, 20,000 votes, 4,000 runs per row, intended false-alarm rate 2.5%:

<!-- table:peeking -->
| Times read | z-test, false alarms | Ours, false alarms |
| ---: | ---: | ---: |
| 1 | 2.9% (2.4 to 3.4) | 0.1% (0.0 to 0.2) |
| 5 | 7.1% (6.4 to 8.0) | 0.2% (0.1 to 0.5) |
| 20 | 12.9% (11.9 to 13.9) | 0.5% (0.4 to 0.8) |
| 100 | 18.1% (16.9 to 19.3) | 0.9% (0.7 to 1.3) |
| 500 | 22.4% (21.2 to 23.7) | 1.3% (1.0 to 1.7) |
<!-- end -->

Methods, all tables and raw files: [docs/benchmarks.md](docs/benchmarks.md).

## What was tested

100 automated tests, including these attempts to break it:

| Attempt | Result |
|---|---|
| Crash the controller before and after the commit of every change | Same decisions after a restart |
| Kill the process (SIGKILL) during a rollback | A new process finishes it from the file |
| Roll back while four threads send requests, some twice | One version per request, and no request that begins after the rollback reaches the new version |
| Make the new version raise an exception | The old version answers. The failure counts against the new one |
| Break or freeze the shadow copy | Users notice nothing |
| Send requests, reports and controller ticks twice, or late | Counted once; a report after 20 minutes never changes a vote |
| Feed the drift monitor a permanent alarm | Attention is raised, and every decision stays the same |
| Compare the fast simulator with the real router, store and controller | Same decisions in all 15 combinations of scenario and policy |
| Plant 18 bugs one at a time ([script](scripts/mutation_check.py)) | All caught. The first attempt missed one, so a test was added |

## Design trade-offs

| Choice | Gains | Costs |
|---|---|---|
| Evidence that can be read at any time | Honest error rates with a check every minute | More votes than a test read once |
| One vote per user | No false certainty from one busy user | Later requests are not used |
| Wait 20 minutes for every vote | Late reports cannot favour one version | No quality evidence in the first 20 minutes |
| Compare users of the same moment | Drift hits both sides equally | Early votes at 5% carry a lot of noise |
| Drift is only a warning | Good versions survive a change in traffic | Someone has to look |
| SQLite, one process | Easy to read, crash-safe | Not built for many machines |

## Limitations

- **Everything is simulated except the software.** People, questions, reports and response times are invented. The rates show how the policies compare in this world, not what to expect in yours.
- Real regressions are not known in advance. We chose +4 and +16 points.
- A version that is worse by less than the tolerance (3 points) can be promoted. That is what the tolerance means.
- Nothing is watched after promotion.
- If the controller crashes between storing a rollback and telling the router, users keep getting the bad version until it restarts. The demo shows this.
- The guarantee needs users who do not influence each other, and a share that is decided before each request.
- One machine, one new version at a time, and no speed test of the router.

## Commands

| Command | What it runs |
|---|---|
| `make demo` | The page, on a free local port |
| `make test` | All tests. Browser tests are skipped if no browser is installed |
| `make lint` | Style, and that every table matches its result file |
| `make bench` | Both benchmarks, about 5 minutes, then refreshes the tables |
| `make models` | Trains the four model versions again |
| `make mutants` | Plants 18 bugs and checks that the tests notice |
| `make record` | Re-creates the screenshot, video and replay |

`rollout/` is the library, server and page. `models/` holds the versioned models. `bench/` writes `results/`. Design history is in [docs/decisions.md](docs/decisions.md), interview notes in [docs/interview.md](docs/interview.md).

## Credits and license

Built by Srikar Sankranti with substantial help from Claude, Anthropic's AI model, which wrote much of the code, tests and documentation under my direction.

The evidence follows the idea of testing by betting (Ville's inequality; Shafer 2021, Waudby-Smith and Ramdas 2024). The code is under the [MIT License](LICENSE).

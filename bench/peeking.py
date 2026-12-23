"""Two identical versions, read more and more often: how often does each test cry wolf?
Then the price of being able to read at any time.  python -m bench.peeking"""
from __future__ import annotations

import os
import time
from itertools import repeat

import numpy as np

from rollout.evidence import RepeatedZTest, SequentialTest
from rollout.policy import ALPHA_ROLLBACK, TOLERANCE, UNSOLVED

from .common import rate, run_all, save

VOTES, RUNS, POWER_RUNS = 20_000, 4000, 1000
LOOKS = (1, 5, 20, 100, 500)
OLD_RATE = 0.206  # close to the simulated help page
HARMS = (0.04, 0.08, 0.16)


def make_votes(seed: int, harm: float) -> tuple:
    rng = np.random.default_rng([seed, int(harm * 1000), 99])
    new = (rng.random(VOTES) < 0.5).astype(int)
    y = (rng.random(VOTES) < OLD_RATE + harm * new).astype(int)
    return new, y, np.full(VOTES, 0.5)


def first_alarm(seed: int, harm: float, looks: int, ours: bool) -> int | None:
    """Votes read when the test first says "worse", if it ever does."""
    test = (SequentialTest if ours else RepeatedZTest)(TOLERANCE[UNSOLVED])
    data, step = make_votes(seed, harm), VOTES // looks
    for begin in range(0, VOTES, step):
        test.add(*(column[begin:begin + step] for column in data))
        if test.shows_worse(ALPHA_ROLLBACK):
            return begin + step
    return None


def one_look_votes(harm: float) -> int:
    """Votes a single z-test needs in total for 80% power, if it is read exactly once."""
    rates = OLD_RATE, OLD_RATE + harm
    return round(2 * (1.960 + 0.8416) ** 2 * sum(p * (1 - p) for p in rates) / harm**2)


def main() -> None:
    started, load = time.time(), os.getloadavg()
    false_alarms = []
    for looks in LOOKS:
        row = {"looks": looks}
        for name, ours in (("repeated", False), ("guarded", True)):
            alarms = run_all(first_alarm, range(RUNS), repeat(0.0), repeat(looks), repeat(ours))
            row[name] = rate(sum(alarm is not None for alarm in alarms), RUNS)
        false_alarms.append(row)
        print(looks, row["repeated"]["rate"], row["guarded"]["rate"], flush=True)
    price = []
    for harm in HARMS:
        alarms = run_all(first_alarm, range(POWER_RUNS), repeat(harm), repeat(500), repeat(True))
        votes = np.array([VOTES * 10 if alarm is None else alarm for alarm in alarms])
        price.append({"harm": harm, "one_look": one_look_votes(harm), "ours_median": float(np.median(votes)),
                      "ours_80_percent": float(np.quantile(votes, 0.8)),
                      "found": rate(int((votes <= VOTES).sum()), POWER_RUNS)})
    settings = {"votes": VOTES, "share": 0.5, "old_rate": OLD_RATE, "alpha": ALPHA_ROLLBACK, "runs": RUNS,
                "power_runs": POWER_RUNS}
    save("peeking", started, load, settings, {"false_alarms": false_alarms, "price": price})


if __name__ == "__main__":
    main()

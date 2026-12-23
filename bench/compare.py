"""Three policies on the same simulated traffic, many seeds per scenario.  python -m bench.compare"""
from __future__ import annotations

import os
import time
from collections import Counter
from itertools import repeat
from math import comb

import numpy as np

from rollout.drift import ALERT, DriftMonitor
from rollout.fast import compare_policies
from rollout.policy import POLICIES
from rollout.world import CANARY_MINUTES, HORIZON, ONSET, PEOPLE, PER_MINUTE, SCENARIOS, make_traffic, questions

from .common import mean, median, rate, run_all, save

SEEDS = 2000
FIRST_SEED = 10_000  # seeds below this were used while writing the code
DRIFT_SEEDS = 300


def one_rollout(scenario: str, seed: int) -> dict:
    chosen = SCENARIOS[scenario]
    runs = compare_policies(chosen, make_traffic(chosen, seed), f"rollout-{seed}")
    return {name: summary for name, (_, summary) in runs.items()}


def first_alert(scenario: str, seed: int) -> int | None:
    """The minute the drift monitor raises attention, if ever."""
    traffic = make_traffic(SCENARIOS[scenario], seed)
    monitor = DriftMonitor(questions(np.random.default_rng(0), 20_000))
    starts = np.searchsorted(traffic.minute, np.arange(HORIZON + 1))
    for minute in range(HORIZON):
        monitor.see(traffic.x[starts[minute]:starts[minute + 1]])
        if monitor.level() >= ALERT:
            return minute
    return None


def true_rates(scenario: str) -> dict:
    """What the models really do in this world, measured on separate large samples."""
    seeds = range(1000, 1040)
    unsolved, slow = [], []
    for seed in seeds:
        traffic = make_traffic(SCENARIOS[scenario], seed)
        late = traffic.minute >= ONSET
        bad = (traffic.report_delay >= 0) & (traffic.report_delay <= 20)
        unsolved.append(bad[:, late].mean(axis=1))
        slow.append((traffic.latency > 300)[:, late].mean(axis=1))
    unsolved, slow = np.array(unsolved), np.array(slow)
    return {"unsolved_old": mean(unsolved[:, 0]), "unsolved_new": mean(unsolved[:, 1]),
            "unsolved_difference": mean(unsolved[:, 1] - unsolved[:, 0]),
            "slow_old": mean(slow[:, 0]), "slow_new": mean(slow[:, 1])}


def summarise(runs: list[dict], harmful: bool) -> dict:
    n, ended = len(runs), Counter(run["ended"] for run in runs)
    stopped = [run for run in runs if run["ended"] == "rolled back"]
    result = {key.replace(" ", "_"): rate(ended[key], n) for key in ("rolled back", "promoted", "ran out of time")}
    result["reasons"] = dict(Counter(run["reason"] for run in runs))
    result["users_on_new"] = mean([run["exposed"] for run in runs])
    result["extra_unsolved"] = mean([run["extra_unsolved"] for run in runs])
    if harmful:
        # A rollback before the harm began is a lucky false alarm, not a detection.
        result["stopped_before_harm"] = rate(sum(run["minutes"] <= 0 for run in stopped), n)
        result["minutes_to_detect"] = median([run["minutes"] for run in stopped if run["minutes"] > 0])
    result["minutes_to_promote"] = median([run["minutes"] for run in runs if run["ended"] == "promoted"])
    return result


def paired_test(runs: list[dict], ending: str) -> dict:
    """Exact McNemar test: on the same traffic, how often did only one of the two policies end this way?"""
    pairs = Counter((run["repeated"]["ended"] == ending, run["guarded"]["ended"] == ending) for run in runs)
    only_repeated, only_guarded = pairs[True, False], pairs[False, True]
    n, k = only_repeated + only_guarded, min(only_repeated, only_guarded)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n)
    return {"ending": ending, "only_repeated": only_repeated, "only_guarded": only_guarded, "p": p}


def main() -> None:
    started, load = time.time(), os.getloadavg()
    seeds = range(FIRST_SEED, FIRST_SEED + SEEDS)
    results = {}
    for name, scenario in SCENARIOS.items():
        runs = run_all(one_rollout, repeat(name, SEEDS), seeds)
        alerts = run_all(first_alert, repeat(name, DRIFT_SEEDS), seeds[:DRIFT_SEEDS])
        seen = [minute + 1 - ONSET for minute in alerts if minute is not None]
        results[name] = {
            "title": scenario.title, "harmful": scenario.harmful, "truth": true_rates(name),
            "policies": {policy: summarise([run[policy] for run in runs], scenario.harmful) for policy in POLICIES},
            "repeated_against_guarded": paired_test(runs, "promoted" if scenario.harmful else "rolled back"),
            "drift_attention": rate(len(seen), DRIFT_SEEDS), "drift_attention_minutes": median(seen),
        }
        print(name, {policy: r["rolled_back"]["rate"] for policy, r in results[name]["policies"].items()}, flush=True)
    settings = {"seeds": SEEDS, "first_seed": FIRST_SEED, "drift_seeds": DRIFT_SEEDS, "people": PEOPLE,
                "requests_per_minute": PER_MINUTE, "canary_minutes": CANARY_MINUTES, "harm_or_drift_onset": ONSET}
    save("compare", started, load, settings, {"scenarios": results})


if __name__ == "__main__":
    main()

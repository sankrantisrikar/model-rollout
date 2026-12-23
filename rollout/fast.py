"""Vectorised rollout for benchmarks. Same evidence and policy code as the live path, no storage.

tests/test_live.py requires both paths to make identical decisions.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .policy import LABEL_WINDOW, POLICIES, PROMOTED, ROLLED_BACK, SHADOW, SLOW, UNSOLVED, Tested, share_of
from .routing import position
from .world import PEOPLE, SHADOW_MINUTES, SLOW_MS, Scenario, Traffic


@dataclass(frozen=True)
class Prepared:
    """What does not depend on the policy, so three policies can share it."""
    traffic: Traffic
    starts: np.ndarray  # index of the first request of each minute, plus the end
    place: np.ndarray  # each request's user position
    first: np.ndarray  # first request of its user in shadow, or first since the canary began
    unsolved: np.ndarray
    slow: np.ndarray


def prepare(traffic: Traffic, rollout: str) -> Prepared:
    minutes = int(traffic.minute[-1]) + 1
    starts = np.searchsorted(traffic.minute, np.arange(minutes + 1))
    place = np.array([position(rollout, user) for user in range(PEOPLE)])[traffic.user]
    first = np.zeros(len(traffic), dtype=bool)
    canary = starts[SHADOW_MINUTES]
    for begin, end in ((0, canary), (canary, len(traffic))):
        first[begin + np.unique(traffic.user[begin:end], return_index=True)[1]] = True
    delay = traffic.report_delay
    return Prepared(traffic, starts, place, first, ((delay >= 0) & (delay <= LABEL_WINDOW)).astype(int),
                    (traffic.latency > SLOW_MS).astype(int))


def simulate(ready: Prepared, policy: Tested) -> dict:
    """Run one rollout. Returns the stage of every minute and the list of decisions."""
    minutes = len(ready.starts) - 1
    stages = np.full(minutes, SHADOW)
    stage, decisions = SHADOW, []
    for minute in range(minutes):
        stages[minute] = stage
        if stage in (PROMOTED, ROLLED_BACK):
            continue
        if stage == SHADOW:
            rows = _voters(ready, minute)
            policy.add_shadow_pairs(ready.slow[0, rows], ready.slow[1, rows])
        else:
            _add_votes(ready, policy, SLOW, ready.slow, minute, stages, stage)
            if minute - LABEL_WINDOW >= SHADOW_MINUTES:
                _add_votes(ready, policy, UNSOLVED, ready.unsolved, minute - LABEL_WINDOW, stages, stage)
        decision = policy.decide(stage, minute)
        if decision:
            stage = decision.stage
            policy.enter_stage()
            decisions.append({"minute": minute, "stage": stage, "reason": decision.reason})
    return {"stages": stages, "decisions": decisions}


def _voters(ready: Prepared, minute: int) -> np.ndarray:
    begin, end = ready.starts[minute], ready.starts[minute + 1]
    return begin + np.flatnonzero(ready.first[begin:end])


def _add_votes(ready: Prepared, policy: Tested, guard: str, outcome: np.ndarray, minute: int,
               stages: np.ndarray, stage: int) -> None:
    rows = _voters(ready, minute)
    share = share_of(stages[minute])  # the share when the request was served, not now
    new = (ready.place[rows] < share).astype(int)
    policy.add_votes(guard, new, outcome[new, rows], np.full(len(rows), share),
                     np.full(len(rows), stages[minute]), stage)


def summarise(ready: Prepared, scenario: Scenario, run: dict) -> dict:
    """What the rollout cost, counted from the minute the harm began to the end of the horizon."""
    shares = np.array([share_of(stage) for stage in run["stages"]])
    begin = ready.starts[scenario.harm_starts]
    on_new = np.zeros(len(ready.place), dtype=bool)
    on_new[begin:] = (ready.place < shares[ready.traffic.minute])[begin:]
    last = run["decisions"][-1]
    ended = {PROMOTED: "promoted", ROLLED_BACK: "rolled back"}[last["stage"]]
    if last["reason"] == "ran out of time":
        ended = "ran out of time"
    return {
        "ended": ended, "reason": last["reason"],
        "minutes": last["minute"] + 1 - scenario.harm_starts,
        "exposed": len(np.unique(ready.traffic.user[on_new])),
        "extra_unsolved": int((ready.unsolved[1] - ready.unsolved[0])[on_new].sum()),
    }


def compare_policies(scenario: Scenario, traffic: Traffic, rollout: str) -> dict[str, tuple[dict, dict]]:
    ready = prepare(traffic, rollout)
    runs = {name: simulate(ready, policy()) for name, policy in POLICIES.items()}
    return {name: (run, summarise(ready, scenario, run)) for name, run in runs.items()}

"""Rollout policies. A policy looks at the evidence and says: hold, advance, promote or roll back.

Drift is not an input here, on purpose. It can raise attention but can never cause a decision.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .evidence import RepeatedZTest, SequentialTest
from .world import HORIZON, SHADOW_MINUTES

SHARES = (0.0, 0.05, 0.25, 0.50, 1.0)  # shadow, three canary stages, promoted
SHADOW, LAST_CANARY, PROMOTED = 0, 3, 4
ROLLED_BACK = -1
VOTES_TO_ADVANCE = {1: 100, 2: 300}  # finished votes of the new version, per stage
UNSOLVED, SLOW = "unsolved", "slow"
TOLERANCE = {UNSOLVED: 0.03, SLOW: 0.02}
ALPHA_ROLLBACK = 0.05 / 2  # two guards share 5%
LABEL_WINDOW = 20  # minutes a report may take and still count
ALPHA_PROMOTE = 0.05  # both guards must pass, so neither needs a correction


def share_of(stage: int) -> float:
    return 0.0 if stage == ROLLED_BACK else SHARES[stage]


@dataclass(frozen=True)
class Decision:
    stage: int  # the stage from the next minute on
    reason: str


class Tested:
    """Stages and rules shared by our policy and the repeated test. Only the test class differs."""

    def __init__(self, test_class: type) -> None:
        self.tests = {guard: test_class(TOLERANCE[guard]) for guard in TOLERANCE}
        self.votes_in_stage = 0

    def add_votes(self, guard: str, new: np.ndarray, y: np.ndarray, share: np.ndarray, stage: np.ndarray,
                  current_stage: int) -> None:
        self.tests[guard].add(new, y, share)
        if guard == UNSOLVED:
            self.votes_in_stage += int((new & (stage == current_stage)).sum())

    def enter_stage(self) -> None:
        self.votes_in_stage = 0

    def add_shadow_pairs(self, old_y: np.ndarray, new_y: np.ndarray) -> None:
        self.tests[SLOW].add_pairs(old_y, new_y)

    def decide(self, stage: int, minute: int) -> Decision | None:
        """None means: change nothing. Asking twice gives the same answer."""
        for guard, test in self.tests.items():
            if test.shows_worse(ALPHA_ROLLBACK):
                return Decision(ROLLED_BACK, f"worse: {guard}")
        if minute >= HORIZON - 1:
            return Decision(ROLLED_BACK, "ran out of time")
        if stage == SHADOW:
            ready = minute >= SHADOW_MINUTES - 1
        elif stage == LAST_CANARY:
            ready = all(test.shows_within(ALPHA_PROMOTE) for test in self.tests.values())
        else:
            ready = self.votes_in_stage >= VOTES_TO_ADVANCE[stage]
        if not ready:
            return None
        reasons = {SHADOW: "shadow finished", LAST_CANARY: "within tolerance"}
        return Decision(stage + 1, reasons.get(stage, "enough votes"))


class Guarded(Tested):
    def __init__(self) -> None:
        super().__init__(SequentialTest)


class RepeatedTest(Tested):
    def __init__(self) -> None:
        super().__init__(RepeatedZTest)


class FixedSchedule(Tested):
    """Advances every 30 minutes and never looks. The tests are kept only so the page can show them."""

    def __init__(self) -> None:
        super().__init__(SequentialTest)

    def decide(self, stage: int, minute: int) -> Decision | None:
        return Decision(stage + 1, "schedule") if (minute + 1) % 30 == 0 else None


POLICIES = {"fixed": FixedSchedule, "repeated": RepeatedTest, "guarded": Guarded}

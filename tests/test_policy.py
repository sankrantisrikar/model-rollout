import numpy as np
import pytest

from rollout.policy import (
    LAST_CANARY,
    PROMOTED,
    ROLLED_BACK,
    SHADOW,
    SLOW,
    UNSOLVED,
    FixedSchedule,
    Guarded,
    RepeatedTest,
    share_of,
)
from rollout.world import HORIZON


def add(policy, guard, n, rate_old, rate_new, stage, seed=0):
    rng, share = np.random.default_rng(seed), share_of(stage)
    new = (rng.random(n) < share).astype(int)
    y = (rng.random(n) < np.where(new, rate_new, rate_old)).astype(int)
    policy.add_votes(guard, new, y, np.full(n, share), np.full(n, stage), stage)


@pytest.mark.parametrize("policy_class", [Guarded, RepeatedTest])
def test_holds_when_there_are_too_few_votes(policy_class):
    policy = policy_class()
    assert policy.decide(1, 100) is None
    add(policy, UNSOLVED, 60, 0.2, 1.0, 1)  # about three votes for the new version, all bad
    assert policy.decide(1, 100) is None
    assert policy.decide(LAST_CANARY, 100) is None


def test_advances_only_on_votes_from_the_current_stage():
    policy = Guarded()
    add(policy, UNSOLVED, 4000, 0.2, 0.2, 1)
    assert policy.decide(1, 90).stage == 2
    policy.enter_stage()
    assert policy.decide(2, 91) is None
    share = np.full(1000, 0.05)
    policy.add_votes(UNSOLVED, np.ones(1000, dtype=int), np.zeros(1000, dtype=int), share, np.full(1000, 1), 2)
    assert policy.votes_in_stage == 0


def test_promotion_needs_proof_from_both_guards():
    policy = Guarded()
    add(policy, UNSOLVED, 20_000, 0.2, 0.2, LAST_CANARY)
    assert policy.decide(LAST_CANARY, 200) is None
    add(policy, SLOW, 20_000, 0.01, 0.01, LAST_CANARY)
    assert policy.decide(LAST_CANARY, 200).stage == PROMOTED


@pytest.mark.parametrize("guard", [UNSOLVED, SLOW])
def test_either_guard_can_roll_back_and_names_itself(guard):
    policy = Guarded()
    add(policy, guard, 4000, 0.1, 0.4, LAST_CANARY)
    decision = policy.decide(LAST_CANARY, 100)
    assert decision.stage == ROLLED_BACK and guard in decision.reason


def test_a_slow_version_is_stopped_in_shadow():
    policy = Guarded()
    policy.add_shadow_pairs(np.zeros(100, dtype=int), np.ones(100, dtype=int))
    assert policy.decide(SHADOW, 3).stage == ROLLED_BACK


def test_no_proof_in_time_keeps_the_old_version():
    decision = Guarded().decide(LAST_CANARY, HORIZON - 1)
    assert decision.stage == ROLLED_BACK and decision.reason == "ran out of time"


def test_the_fixed_schedule_ignores_everything():
    policy = FixedSchedule()
    add(policy, UNSOLVED, 4000, 0.0, 1.0, LAST_CANARY)
    assert policy.decide(LAST_CANARY, 119).stage == PROMOTED
    assert policy.decide(LAST_CANARY, 118) is None

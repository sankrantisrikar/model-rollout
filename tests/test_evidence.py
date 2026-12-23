"""The statistics: is the test honest when it is read after every vote, and does it find real harm?"""
import numpy as np
import pytest

from rollout.evidence import BETS, RepeatedZTest, SequentialTest, Wealth

ALPHA = 0.05


def votes(rng, n, rate_old, rate_new, share):
    share = np.broadcast_to(np.asarray(share, dtype=float), n).copy()
    new = (rng.random(n) < share).astype(int)
    return new, (rng.random(n) < np.where(new, rate_new, rate_old)).astype(int), share


def ever_alarms(test, data, looks, method="shows_worse"):
    for part in zip(*(np.array_split(column, looks) for column in data), strict=True):
        test.add(*part)
        if getattr(test, method)(ALPHA):
            return True
    return False


@pytest.mark.parametrize("share", [0.05, 0.25, 0.5])
@pytest.mark.parametrize("rate", [0.01, 0.2, 0.6])
def test_a_bet_is_fair_when_the_versions_are_equal(share, rate):
    """Exact, no simulation: over all four outcomes of one vote, every bet size returns 1 on average."""
    average = np.zeros(len(BETS))
    for new in (0, 1):
        for y in (0, 1):
            chance = (share if new else 1 - share) * (rate if y else 1 - rate)
            test = SequentialTest(0.03)
            test.add(np.array([new]), np.array([y]), np.array([share]))
            average += chance * np.exp(test.worse.log_parts) * len(BETS)
    assert average == pytest.approx(1)


@pytest.mark.parametrize("share", [0.05, 0.5])
def test_the_promotion_bet_is_fair_at_the_tolerance(share):
    average, old, tolerance = np.zeros(len(BETS)), 0.2, 0.03
    for new in (0, 1):
        rate = old + tolerance * new
        for y in (0, 1):
            test = SequentialTest(tolerance)
            test.add(np.array([new]), np.array([y]), np.array([share]))
            average += ((share if new else 1 - share) * (rate if y else 1 - rate)
                        * np.exp(test.within.log_parts) * len(BETS))
    assert average == pytest.approx(1)


def test_wealth_stays_positive_after_the_worst_possible_votes():
    wealth = Wealth()
    wealth.add(np.full(5000, -4.0), np.full(5000, -4.0))
    assert np.isfinite(wealth.log) and wealth.log < 0


def test_grouping_of_votes_does_not_matter():
    data = votes(np.random.default_rng(1), 3000, 0.2, 0.3, np.repeat([0.05, 0.25, 0.5], 1000))
    once, slowly = SequentialTest(0.03), SequentialTest(0.03)
    once.add(*data)
    for part in zip(*(np.array_split(column, 700) for column in data), strict=True):
        slowly.add(*part)
    assert slowly.worse.log == pytest.approx(once.worse.log, abs=1e-9)
    assert slowly.within.log == pytest.approx(once.within.log, abs=1e-9)


def test_repeated_reading_fools_the_z_test_but_not_ours():
    runs, ours, naive = 400, 0, 0
    for seed in range(runs):
        data = votes(np.random.default_rng([seed, 5]), 6000, 0.2, 0.2, 0.5)
        ours += ever_alarms(SequentialTest(0.03), data, 200)
        naive += ever_alarms(RepeatedZTest(0.03), data, 200)
    assert ours / runs <= ALPHA + 0.02
    assert naive / runs > 0.15


def test_harder_questions_during_a_ramp_fool_the_z_test_but_not_ours():
    """The outcome gets worse for everyone while the share rises, so most new-version votes come from bad times."""
    share, rate = np.repeat([0.05, 0.5], 3000), np.repeat([0.2, 0.3], 3000)
    runs, ours, naive = 200, 0, 0
    for seed in range(runs):
        data = votes(np.random.default_rng([seed, 6]), 6000, rate, rate, share)
        ours += ever_alarms(SequentialTest(0.03), data, 100)
        naive += ever_alarms(RepeatedZTest(0.03), data, 100)
    assert ours / runs <= ALPHA + 0.03
    assert naive / runs > 0.9


def test_finds_real_harm_and_does_not_prove_it_safe():
    for seed in range(20):
        data = votes(np.random.default_rng([seed, 7]), 6000, 0.2, 0.3, 0.5)
        assert ever_alarms(SequentialTest(0.03), data, 100)
        assert not ever_alarms(SequentialTest(0.03), data, 100, "shows_within")


def test_equal_versions_are_proven_within_tolerance():
    data = votes(np.random.default_rng(8), 20_000, 0.2, 0.2, 0.5)
    assert ever_alarms(SequentialTest(0.03), data, 100, "shows_within")


def test_no_votes_change_nothing():
    test, empty = SequentialTest(0.03), np.array([])
    test.add(empty, empty, empty)
    assert test.worse.log == pytest.approx(0) and not test.shows_worse(ALPHA) and not test.shows_within(ALPHA)
    assert not RepeatedZTest(0.03).shows_worse(ALPHA)


def test_shadow_pairs_find_a_slow_version():
    test = SequentialTest(0.02)
    test.add_pairs(np.zeros(200, dtype=int), (np.arange(200) % 4 == 0).astype(int))
    assert test.shows_worse(0.025)

"""Evidence about "is the new version worse?" that may be read after every single vote.

A vote is one user's outcome: y = 1 is bad (unsolved, or slow). `new` says which version the user got,
`share` is the chance of getting the new version at that moment.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import erfc, sqrt

import numpy as np

BETS = np.array([1 / 2, 1 / 4, 1 / 8, 1 / 16, 1 / 32, 1 / 64])  # as a fraction of the largest safe bet
START_RATE, START_WEIGHT = 0.1, 10  # first guess for the average outcome, worth ten votes


class Wealth:
    """Money of a gambler who bets that the average of z is above zero.

    If that average is never above zero, the wealth reaches 1/alpha with probability at most alpha,
    however often it is checked (Ville's inequality).
    """

    def __init__(self) -> None:
        self.log_parts = np.full(len(BETS), -np.log(len(BETS)))  # each bet size gets an equal share of 1

    def add(self, z: np.ndarray, lowest: np.ndarray) -> None:
        """`lowest` is the worst value z could have taken, known before z. It keeps the wealth above zero."""
        largest_bet = 1 / -lowest
        self.log_parts += np.log1p(BETS[:, None] * (z * largest_bet)).sum(axis=1)

    @property
    def log(self) -> float:
        top = self.log_parts.max()
        return float(top + np.log(np.exp(self.log_parts - top).sum()))


@dataclass
class Counts:
    votes: np.ndarray = field(default_factory=lambda: np.zeros(2, dtype=int))  # old, new
    bad: np.ndarray = field(default_factory=lambda: np.zeros(2, dtype=int))

    def add(self, new: np.ndarray, y: np.ndarray) -> None:
        self.votes += np.bincount(new, minlength=2)
        self.bad += np.bincount(new, weights=y, minlength=2).astype(int)


class SequentialTest:
    """Our test. Two gamblers: one bets the new version is worse, one bets it is within the tolerance."""

    def __init__(self, tolerance: float) -> None:
        self.tolerance = tolerance
        self.worse, self.within = Wealth(), Wealth()
        self.counts = Counts()

    def add(self, new: np.ndarray, y: np.ndarray, share: np.ndarray) -> None:
        if not len(y):
            return
        centre = self._past_rate(y)
        weight = np.where(new == 1, 1 / share, -1 / (1 - share))
        z = (y - centre) * weight  # averages to (rate of new - rate of old)
        lowest = -np.maximum(centre / share, (1 - centre) / (1 - share))
        highest = np.maximum((1 - centre) / share, centre / (1 - share))
        self.worse.add(z, lowest)
        self.within.add(self.tolerance - z, self.tolerance - highest)
        self.counts.add(new, y)

    def add_pairs(self, old_y: np.ndarray, new_y: np.ndarray) -> None:
        """Shadow mode: both versions answered the same request, so their difference is seen directly."""
        self.worse.add(new_y - old_y, np.full(len(old_y), -1.0))

    def _past_rate(self, y: np.ndarray) -> np.ndarray:
        """The average outcome before each vote. Using only the past keeps the bets fair."""
        before = np.arange(len(y)) + self.counts.votes.sum()
        bad_before = np.cumsum(y) - y + self.counts.bad.sum()
        return (bad_before + START_RATE * START_WEIGHT) / (before + START_WEIGHT)

    def shows_worse(self, alpha: float) -> bool:
        return self.worse.log >= -np.log(alpha)

    def shows_within(self, alpha: float) -> bool:
        return self.within.log >= -np.log(alpha)

    def strength(self) -> float:
        """Evidence on a log10 scale. The boundary is log10(1/alpha)."""
        return self.worse.log / np.log(10)


class RepeatedZTest:
    """The common shortcut: an ordinary two-sample z-test, read again after every minute."""

    def __init__(self, tolerance: float) -> None:
        self.tolerance = tolerance
        self.counts = Counts()

    def add(self, new: np.ndarray, y: np.ndarray, share: np.ndarray) -> None:
        self.counts.add(new, y)

    def add_pairs(self, old_y: np.ndarray, new_y: np.ndarray) -> None:
        pass  # the shortcut has no shadow test

    def _p_value(self, margin: float, sign: int) -> float:
        votes, bad = self.counts.votes, self.counts.bad
        if votes[1] < 100 or votes[0] < 100 or bad.sum() < 5:
            return 1.0  # the usual minimum before a z-test is read
        rate = bad / votes
        error = np.sqrt((rate * (1 - rate) / votes).sum())
        return normal_tail(sign * (rate[1] - rate[0] - margin) / error)

    def shows_worse(self, alpha: float) -> bool:
        return self._p_value(0, 1) <= alpha

    def shows_within(self, alpha: float) -> bool:
        return self._p_value(self.tolerance, -1) <= alpha

    def strength(self) -> float:
        return float(-np.log10(max(self._p_value(0, 1), 1e-300)))


def normal_tail(z: float) -> float:
    """Chance that a standard normal value is above z."""
    return 0.5 * erfc(z / sqrt(2))

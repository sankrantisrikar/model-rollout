"""The synthetic help page: people, questions, reports and response times. Nothing here is real data."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .models import ARTICLES, FEATURES, load

PEOPLE = 60_000
PER_MINUTE = 120
SHADOW_MINUTES = 30
CANARY_MINUTES = 480
HORIZON = SHADOW_MINUTES + CANARY_MINUTES
ONSET = SHADOW_MINUTES + 40  # when the latency spike and the drift begin
SLOW_MS = 300
OLD = "v1"
NEVER = -1


@dataclass(frozen=True)
class Scenario:
    title: str
    lesson: str
    new: str  # version of the challenger
    harmful: bool
    spike: bool = False
    drift: bool = False

    @property
    def harm_starts(self) -> int:
        return ONSET if self.spike else SHADOW_MINUTES


SCENARIOS = {
    "healthy": Scenario("Healthy", "The new version is the old one retrained on more data. It should be promoted.",
                        "v2", harmful=False),
    "small": Scenario("Small regression", "The new version never saw one of its inputs in training. "
                      "It is a little worse.", "v3", harmful=True),
    "large": Scenario("Large regression", "Two articles were swapped in part of the training data. "
                      "The new version is much worse.", "v4", harmful=True),
    "spike": Scenario("Latency spike", f"The new version answers well, but becomes slow at minute {ONSET}.",
                      "v2", harmful=True, spike=True),
    "drift": Scenario("Input drift", f"Harder questions arrive from minute {ONSET}. Both versions do worse, "
                      "so the new one is not to blame.", "v2", harmful=False, drift=True),
}

TRUE_WEIGHTS = 2.2 * np.random.default_rng(7).normal(size=(FEATURES, ARTICLES))


def questions(rng: np.random.Generator, n: int) -> np.ndarray:
    return rng.normal(size=(n, FEATURES))


def make_harder(x: np.ndarray) -> np.ndarray:
    """Questions move closer to the border between articles, and one input shifts."""
    x = x * 0.6
    x[:, 0] += 0.5
    return x


def right_article(rng: np.random.Generator, x: np.ndarray) -> np.ndarray:
    return (x @ TRUE_WEIGHTS + rng.gumbel(size=(len(x), ARTICLES))).argmax(axis=1)


@dataclass(frozen=True)
class Traffic:
    """Every request of one rollout, with what would happen under each version (row 0 old, row 1 new)."""
    minute: np.ndarray
    user: np.ndarray
    x: np.ndarray
    article: np.ndarray
    report_delay: np.ndarray  # minutes until "this did not solve it", or NEVER
    latency: np.ndarray  # milliseconds, simulated

    def __len__(self) -> int:
        return len(self.minute)


def make_traffic(scenario: Scenario, seed: int, minutes: int = HORIZON) -> Traffic:
    rng = np.random.default_rng([seed, 2027])
    minute = np.repeat(np.arange(minutes), rng.poisson(PER_MINUTE, size=minutes))
    n = len(minute)
    user = rng.integers(PEOPLE, size=n)
    x = questions(rng, n)
    if scenario.drift:
        late = minute >= ONSET
        x[late] = make_harder(x[late])
    article = np.stack([load(version).answers(x) for version in (OLD, scenario.new)])
    wrong = article != right_article(rng, x)
    complains = rng.normal(scale=0.5, size=PEOPLE)[user]  # some people report more often than others
    chance = 1 / (1 + np.exp(-(np.where(wrong, 1.1, -2.4) + complains)))
    delay = np.floor(rng.lognormal(np.log(6), 0.7, size=n)).astype(int)
    # One random draw per request, so equal answers always get equal outcomes.
    report_delay = np.where(rng.random(n) < chance, delay, NEVER)
    latency = rng.lognormal(np.log(80), 0.55, size=(2, n))
    if scenario.spike:
        latency[1, minute >= ONSET] *= 2.5
    return Traffic(minute, user, x, article, report_delay, latency)

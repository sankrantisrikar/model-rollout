"""Input drift: do recent questions still look like the training questions?

This only raises attention. A changed input does not prove that a model got worse.
"""
from __future__ import annotations

import numpy as np

BINS = 10
RECENT = 1200  # about ten minutes of traffic
ALERT = 0.2  # the customary "large shift" level for this index


class DriftMonitor:
    def __init__(self, reference: np.ndarray) -> None:
        self.edges = np.quantile(reference, np.linspace(0, 1, BINS + 1)[1:-1], axis=0)
        self.recent = np.empty((0, reference.shape[1]))

    def see(self, x: np.ndarray) -> None:
        self.recent = np.vstack([self.recent, x])[-RECENT:]

    def level(self) -> float:
        """Population stability index of the input that moved most. 0 means unchanged."""
        if len(self.recent) < RECENT:
            return 0.0
        return max(self._index(k) for k in range(self.recent.shape[1]))

    def _index(self, k: int) -> float:
        counts = np.bincount(np.searchsorted(self.edges[:, k], self.recent[:, k]), minlength=BINS)
        now = (counts + 0.5) / (counts.sum() + 0.5 * BINS)
        return float(((now - 1 / BINS) * np.log(now * BINS)).sum())

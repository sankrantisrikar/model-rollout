"""Reads votes once a minute, asks the policy, and changes the route.

Order of a change: (1) minute, decision and route are committed together, (2) the router switches.
A crash before 1 changes nothing. A crash between 1 and 2 is repaired by the next start.
"""
from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .drift import ALERT, DriftMonitor
from .policy import LABEL_WINDOW, PROMOTED, ROLLED_BACK, SHADOW, SLOW, UNSOLVED, Tested
from .router import Router
from .store import Store


def columns(rows: list[tuple]) -> list[np.ndarray]:
    new, y, share, stage = zip(*rows, strict=True)
    return [np.array(new, dtype=int), np.array(y, dtype=int), np.array(share), np.array(stage)]


class Controller:
    def __init__(self, store: Store, router: Router, policy: Tested, drift: DriftMonitor | None = None,
                 at: Callable[[str], None] = lambda point: None) -> None:
        """`policy` must be new: its evidence is rebuilt here. `at` lets tests crash at a named point."""
        self.store, self.router, self.policy, self.drift, self.at = store, router, policy, drift, at
        self.alerted = bool(store.read("SELECT 1 FROM attention"))
        self._recover()

    def _recover(self) -> None:
        """Rebuild the evidence from stored votes, then make the router follow the stored route."""
        stage, changes = SHADOW, {minute: stage for _, minute, stage, _ in self.store.routes()}
        for minute in range(self.store.last_minute() + 1):
            self._read_votes(minute, stage)
            if minute in changes:
                stage = changes[minute]
                self.policy.enter_stage()
        self.router.use(self.store.route())

    def tick(self, minute: int) -> None:
        """Process every minute up to this one. Calling it twice, or after a pause, is safe."""
        for late in range(self.store.last_minute() + 1, minute + 1):
            self._process(late)

    def _process(self, minute: int) -> None:
        stage = self.store.route().stage
        self._read_votes(minute, stage)
        decision = None if stage in (PROMOTED, ROLLED_BACK) else self.policy.decide(stage, minute)
        self.at("before commit")
        self.store.finish_minute(minute, decision, self._new_drift_alert())
        self.at("after commit")
        if decision:
            self.policy.enter_stage()
            self.router.use(self.store.route())

    def _read_votes(self, minute: int, stage: int) -> None:
        if stage in (PROMOTED, ROLLED_BACK):
            return
        if stage == SHADOW:
            pairs = self.store.shadow_pairs(minute)
            if pairs:
                self.policy.add_shadow_pairs(*np.array(pairs, dtype=int).T)
            return
        for guard, rows in ((SLOW, self.store.slow_votes(minute)),
                            (UNSOLVED, self.store.unsolved_votes(minute - LABEL_WINDOW, LABEL_WINDOW))):
            if rows:
                self.policy.add_votes(guard, *columns(rows), current_stage=stage)

    def _new_drift_alert(self) -> float | None:
        """The drift level when it first passes the alert line. It is stored for people, not for the policy."""
        level = self.drift.level() if self.drift and not self.alerted else 0
        if level < ALERT:
            return None
        self.alerted = True
        return level

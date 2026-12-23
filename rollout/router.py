"""Answers requests. Every request gets one version, and the new version can never break an answer."""
from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .policy import SHADOW, share_of
from .routing import position
from .store import Route, Served, Store
from .world import SLOW_MS


@dataclass(frozen=True)
class Request:
    id: str
    user: int
    minute: int
    x: np.ndarray


Answer = tuple[int, float]  # article, milliseconds


@dataclass(frozen=True)
class Version:
    name: str
    answer: Callable[[Request], Answer]


class Router:
    def __init__(self, rollout: str, store: Store, old: Version, new: Version) -> None:
        self.rollout, self.store, self.old, self.new = rollout, store, old, new
        self.route = store.route()
        self.shadow = Shadow(store, new)

    def use(self, route: Route) -> None:
        self.route = route  # one assignment, so a request sees the whole old route or the whole new one

    def handle(self, request: Request) -> Served:
        earlier = self.store.find(request.id)
        if earlier:
            return earlier
        route = self.route  # read once: this request keeps it even if a rollback happens now
        share = share_of(route.stage)
        assigned = position(self.rollout, request.user) < share
        version, article, slow = self._answer(request, assigned)
        served = self.store.record(Served(request.id, version, article), request.minute, request.user, route, share,
                                   assigned, slow)
        if route.stage == SHADOW:
            self.shadow.send(request)
        return served

    def _answer(self, request: Request, assigned: bool) -> tuple[str, int, bool]:
        if assigned:
            try:
                article, milliseconds = self.new.answer(request)
                return self.new.name, article, milliseconds > SLOW_MS
            except Exception:
                article, _ = self.old.answer(request)
                return self.old.name, article, True  # the failure counts against the new version
        article, milliseconds = self.old.answer(request)
        return self.old.name, article, milliseconds > SLOW_MS


class Shadow:
    """Asks the new version in the background, after the user already has an answer."""

    def __init__(self, store: Store, new: Version, limit: int = 1000) -> None:
        self.store, self.new = store, new
        self.waiting: queue.Queue = queue.Queue(limit)
        self.dropped = 0
        threading.Thread(target=self._work, daemon=True).start()

    def send(self, request: Request) -> None:
        try:
            self.waiting.put_nowait(request)
        except queue.Full:
            self.dropped += 1  # losing a shadow call is better than slowing a user

    def drain(self) -> None:
        self.waiting.join()

    def close(self) -> None:
        self.waiting.put(None)

    def _work(self) -> None:
        while (request := self.waiting.get()) is not None:
            try:
                article, milliseconds = self.new.answer(request)
                self.store.record_shadow(request.id, article, milliseconds > SLOW_MS, None)
            except Exception as problem:
                self.store.record_shadow(request.id, None, True, repr(problem))
            finally:
                self.waiting.task_done()

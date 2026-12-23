"""Run one rollout request by request through the real router, store and controller, with a simulated clock."""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from .controller import Controller
from .drift import DriftMonitor
from .fast import compare_policies
from .models import load
from .policy import POLICIES, PROMOTED, ROLLED_BACK, SLOW, UNSOLVED, share_of
from .router import Request, Router, Version
from .store import Store
from .world import OLD, SCENARIOS, Traffic, make_traffic, questions

MINUTES_AFTER_END = 30
MINUTES_DOWN = 5  # how long the demo leaves a crashed controller down


class Crash(Exception):
    pass


class LiveRollout:
    """`fault` is "" or the point of the final decision at which the controller crashes once."""

    def __init__(self, scenario: str, policy: str, seed: int, store: Store | None = None, fault: str = "",
                 traffic: Traffic | None = None) -> None:
        self.scenario = SCENARIOS[scenario]
        self.traffic = traffic or make_traffic(self.scenario, seed)
        self.rollout = f"rollout-{seed}"
        self.store = store or Store()
        self.policy_class = POLICIES[policy]
        self.fault, self.down_until, self.crashes = fault, -1, []
        self.starts = np.searchsorted(self.traffic.minute, np.arange(self.traffic.minute[-1] + 2))
        self.reports = self._schedule_reports()
        self.repeat = np.random.default_rng([seed, 1]).random(len(self.traffic)) < 0.02  # sent twice
        self.drift = DriftMonitor(questions(np.random.default_rng(0), 20_000))
        self.router = Router(self.rollout, self.store, self._version(0, OLD), self._version(1, self.scenario.new))
        self.controller = self._start_controller()
        self.exposed: set[int] = set()
        self.rows: list[dict] = []

    def _start_controller(self) -> Controller:
        return Controller(self.store, self.router, self.policy_class(), self.drift, self._maybe_crash)

    def _maybe_crash(self, point: str) -> None:
        if point == self.fault and self._about_to_finish(point):
            self.fault = ""
            raise Crash(point)

    def _about_to_finish(self, point: str) -> bool:
        stage = self.store.route().stage
        if point == "after commit":
            return stage in (PROMOTED, ROLLED_BACK)
        decision = self.controller.policy.decide(stage, self.store.last_minute() + 1)
        return decision is not None and decision.stage in (PROMOTED, ROLLED_BACK)

    def _version(self, row: int, name: str) -> Version:
        model, latency = load(name), self.traffic.latency[row]
        # The model really runs. The response time is simulated, so no request waits.
        return Version(name, lambda request: (model.answer(request.x), float(latency[int(request.id)])))

    def _schedule_reports(self) -> dict[int, list[tuple[int, int]]]:
        """Reports by the minute they arrive. Which one is real depends on the version the user got."""
        due = defaultdict(list)
        for row, delays in enumerate(self.traffic.report_delay):
            for i in np.flatnonzero(delays >= 0):
                due[int(self.traffic.minute[i] + delays[i])].append((int(i), row))
        return due

    def play(self) -> None:
        end = len(self.starts) - 1
        for minute in range(self.store.last_minute() + 1, end):
            self.play_minute(minute)
            stage = self.store.route().stage
            if stage in (PROMOTED, ROLLED_BACK) and minute >= self.store.routes()[-1][1] + MINUTES_AFTER_END:
                break
        self.router.shadow.close()

    def play_minute(self, minute: int) -> None:
        in_use = self.router.route.stage
        self._serve(minute)
        self._deliver_reports(minute)
        self.router.shadow.drain()
        if minute >= self.down_until:
            self._tick(minute)
        self._note(minute, in_use)

    def _serve(self, minute: int) -> None:
        rows = range(self.starts[minute], self.starts[minute + 1])
        for i in rows:
            request = Request(str(i), int(self.traffic.user[i]), minute, self.traffic.x[i])
            served = self.router.handle(request)
            if self.repeat[i]:
                assert self.router.handle(request) == served
            if served.version != OLD:
                self.exposed.add(request.user)
        self.drift.see(self.traffic.x[rows.start:rows.stop])

    def _deliver_reports(self, minute: int) -> None:
        for i, row in self.reports[minute]:
            served = self.store.find(str(i))
            if served and (served.version != OLD) == bool(row):
                self.store.report(str(i), minute)
                if self.repeat[i]:
                    self.store.report(str(i), minute + 1)

    def _tick(self, minute: int) -> None:
        try:
            if self.crashes and self.crashes[-1]["back"] == minute:
                self.controller = self._start_controller()  # a new process: nothing kept in memory
            self.controller.tick(minute)
        except Crash as crash:
            self.down_until = minute + MINUTES_DOWN
            self.crashes.append({"minute": minute, "point": str(crash), "back": self.down_until})

    def _note(self, minute: int, in_use: int) -> None:
        """One row for the page's timeline."""
        tests = self.controller.policy.tests
        row = {"share": share_of(in_use), "exposed": len(self.exposed), "drift": round(self.drift.level(), 3)}
        for guard in (UNSOLVED, SLOW):
            counts = tests[guard].counts
            row[guard] = {"evidence": round(tests[guard].strength(), 3), "votes": counts.votes.tolist(),
                          "bad": counts.bad.tolist()}
        self.rows.append(row)

    def report(self) -> dict:
        decisions = [{"minute": minute, "stage": stage, "reason": reason}
                     for _, minute, stage, reason in self.store.routes()[1:]]
        attention = [{"minute": minute, "what": what, "value": round(value, 3)}
                     for minute, what, value in self.store.read("SELECT minute, what, value FROM attention")]
        return {"rows": self.rows, "decisions": decisions, "attention": attention, "crashes": self.crashes,
                "exposed": len(self.exposed), "answered": self.store.read("SELECT count(*) FROM requests")[0][0]}


def compare(scenario: str, seed: int) -> dict:
    """All three policies on the same traffic, from the fast simulator."""
    chosen = SCENARIOS[scenario]
    runs = compare_policies(chosen, make_traffic(chosen, seed), f"rollout-{seed}")
    return {name: {"decisions": run["decisions"], **summary} for name, (run, summary) in runs.items()}

"""Crashes, duplicates and late reports."""
import os
import signal
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from rollout.controller import Controller
from rollout.live import Crash, LiveRollout
from rollout.policy import ROLLED_BACK, Decision, Guarded
from rollout.router import Request, Router, Version
from rollout.store import Store, Superseded

ROOT = Path(__file__).resolve().parent.parent
SEED = 3


def play_until(run, last):
    for minute in range(run.store.last_minute() + 1, last + 1):
        run.play_minute(minute)
    return run


@pytest.fixture(scope="module")
def normal():
    run = LiveRollout("large", "guarded", SEED)
    run.play()
    return run.report()


def small_router(store):
    answer = lambda request: (0, 10.0)  # noqa: E731
    return Router("r", store, Version("v1", answer), Version("v2", answer))


@pytest.mark.parametrize("point", ["before commit", "after commit"])
@pytest.mark.parametrize("change", [1, 2, 3])
def test_a_crash_at_any_change_is_repaired(point, change, normal):
    """Crash at the first, second and last decision, on both sides of the commit."""
    target = normal["decisions"][change - 1]
    run = LiveRollout("large", "guarded", SEED)
    play_until(run, target["minute"] - 1)

    def crash(where):
        if where == point:
            raise Crash(where)

    run.controller.at = crash
    old_route = run.router.route
    run._serve(target["minute"])
    run._deliver_reports(target["minute"])
    run.router.shadow.drain()
    with pytest.raises(Crash):
        run.controller.tick(target["minute"])
    assert run.router.route == old_route  # the router never runs ahead of the store
    assert run.store.last_minute() == target["minute"] - (point == "before commit")

    run.controller = run._start_controller()
    assert run.router.route == run.store.route()
    run.controller.tick(target["minute"])
    assert run.router.route == run.store.route() and run.router.route.stage == target["stage"]
    run.play()
    assert run.report()["decisions"] == normal["decisions"]


def test_rebuilt_evidence_equals_the_evidence_in_memory():
    run = play_until(LiveRollout("small", "guarded", SEED), 85)
    rebuilt = Controller(run.store, run.router, Guarded()).policy
    for guard, test in run.controller.policy.tests.items():
        assert rebuilt.tests[guard].worse.log == pytest.approx(test.worse.log, abs=1e-9)
        assert rebuilt.tests[guard].within.log == pytest.approx(test.within.log, abs=1e-9)
    assert rebuilt.votes_in_stage == run.controller.policy.votes_in_stage


def test_the_demo_crash_leaves_users_exposed_only_until_the_restart(normal):
    run = LiveRollout("large", "guarded", SEED, fault="after commit")
    run.play()
    report = run.report()
    crash, decision = report["crashes"][0], report["decisions"][-1]
    assert report["decisions"] == normal["decisions"] and crash["minute"] == decision["minute"]
    shares = [row["share"] for row in report["rows"]]
    assert shares[crash["back"]] > 0 and set(shares[crash["back"] + 1:]) == {0.0}
    assert report["exposed"] > normal["exposed"]


@pytest.mark.parametrize("point", ["before commit", "after commit"])
def test_kill_the_process_during_a_rollback(tmp_path, point, normal):
    """A real SIGKILL, then a new process continues from the file."""
    path = str(tmp_path / "rollout.db")
    script = f"""
import os, signal, sys
from rollout.live import LiveRollout
from rollout.store import Store
run = LiveRollout("large", "guarded", {SEED}, store=Store(sys.argv[1]))
last = {normal["decisions"][-1]["minute"]} - ({point!r} == "before commit")
def die(point):
    if point == {point!r} and run.store.last_minute() >= last:
        os.kill(os.getpid(), signal.SIGKILL)
run.controller.at = die
run.play()
"""
    died = subprocess.run([sys.executable, "-c", script, path], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert died.returncode == -signal.SIGKILL
    run = LiveRollout("large", "guarded", SEED, store=Store(path))
    run.play()
    assert run.report()["decisions"] == normal["decisions"]
    assert run.report()["answered"] == normal["answered"]


def test_processing_a_minute_twice_changes_nothing():
    run = play_until(LiveRollout("healthy", "guarded", SEED), 60)
    before = run.controller.policy.tests["unsolved"].worse.log
    run.controller.tick(60)
    run.controller.tick(10)
    assert run.controller.policy.tests["unsolved"].worse.log == before


def test_a_paused_controller_catches_up_to_the_same_evidence():
    steady = play_until(LiveRollout("healthy", "guarded", SEED), 60)
    paused = play_until(LiveRollout("healthy", "guarded", SEED), 45)
    paused.down_until = 60
    for minute in range(46, 61):
        paused.play_minute(minute)
    ours, theirs = (run.controller.policy.tests["unsolved"].worse.log for run in (paused, steady))
    assert ours == pytest.approx(theirs, abs=1e-9)


def test_only_one_of_two_controllers_can_finish_a_minute():
    store = Store()
    router = small_router(store)
    first, second = (Controller(store, router, Guarded()) for _ in range(2))
    first.tick(0)
    with pytest.raises(Superseded):
        second._process(0)
    assert store.last_minute() == 0


def test_late_duplicate_and_unknown_reports():
    store = Store()
    store.finish_minute(0, Decision(3, "test"), None)
    router = small_router(store)
    for i in range(4):
        router.handle(Request(str(i), i, 1, np.zeros(6)))
    assert store.report("0", 5) and not store.report("0", 6)  # a duplicate keeps the first
    assert store.report("1", 21)  # the last minute that counts
    assert store.report("2", 22)  # too late: stored, not counted
    assert not store.report("nobody", 5)
    assert [row[1] for row in store.unsolved_votes(1, 20)] == [1, 1, 0, 0]
    assert store.read("SELECT count(*) FROM reports") == [(3,)]


def test_a_user_votes_once_and_with_the_share_of_that_moment():
    store = Store()
    router = small_router(store)
    router.handle(Request("shadow", 1, 0, np.zeros(6)))
    store.finish_minute(0, Decision(1, "test"), None)
    router.use(store.route())
    router.handle(Request("a", 1, 1, np.zeros(6)))
    router.handle(Request("b", 1, 1, np.zeros(6)))
    store.finish_minute(1, Decision(3, "test"), None)
    router.use(store.route())
    router.handle(Request("c", 1, 2, np.zeros(6)))
    router.handle(Request("d", 2, 2, np.zeros(6)))
    assert [row[2:] for row in store.unsolved_votes(1, 20)] == [(0.05, 1)]
    assert [row[2:] for row in store.unsolved_votes(2, 20)] == [(0.5, 3)]


def test_drift_raises_attention_and_never_changes_a_decision():
    """The same traffic with a monitor that always screams and with none at all."""
    class Alarm:
        def see(self, x):
            pass

        def level(self):
            return 9.0

    results = []
    for drift in (Alarm(), None):
        run = LiveRollout("healthy", "guarded", SEED)
        run.controller.drift = drift
        if drift:
            run.drift = drift
        run.play()
        results.append(run.report())
    assert results[0]["attention"] and not results[1]["attention"]
    assert results[0]["decisions"] == results[1]["decisions"]
    assert results[0]["decisions"][-1]["stage"] != ROLLED_BACK


def test_a_broken_version_is_stopped_in_shadow_with_nobody_exposed():
    run = LiveRollout("healthy", "guarded", SEED)

    def broken(request):
        raise RuntimeError("bad model file")

    run.router.new = run.router.shadow.new = Version("v2", broken)
    run.play()
    report = run.report()
    assert [d["stage"] for d in report["decisions"]] == [ROLLED_BACK] and report["exposed"] == 0

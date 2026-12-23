"""Every request is served by exactly one version, whatever happens around it."""
import threading
import time

import numpy as np
import pytest

from rollout.policy import ROLLED_BACK, Decision
from rollout.router import Request, Router, Version
from rollout.routing import position
from rollout.store import Store


def ask(i, user=None, minute=0):
    return Request(str(i), i if user is None else user, minute, np.zeros(6))


def old_answer(request):
    return 0, 10.0


def new_answer(request):
    return 1, 10.0


def broken(request):
    raise RuntimeError("bad model file")


@pytest.fixture
def make():
    routers = []

    def build(stage=0, new=new_answer, store=None):
        store = store or Store()
        router = Router("r", store, Version("v1", old_answer), Version("v2", new))
        if stage:
            move(router, stage)
        routers.append(router)
        return router

    yield build
    for router in routers:
        router.shadow.close()


def move(router, stage):
    store = router.store
    store.finish_minute(store.last_minute() + 1, Decision(stage, "test"), None)
    router.use(store.route())


def test_routing_is_fixed_per_user_and_reshuffled_per_rollout():
    assert position("a", 7) == position("a", 7)
    old = np.array([position("a", u) for u in range(20_000)])
    new = np.array([position("b", u) for u in range(20_000)])
    assert np.mean(old < 0.05) == pytest.approx(0.05, abs=0.006)
    assert abs(np.corrcoef(old, new)[0, 1]) < 0.03


def test_users_keep_their_version_and_a_higher_share_only_adds_users(make):
    router, groups = make(stage=1), []
    for stage in (1, 2, 3):
        if stage > 1:
            move(router, stage)
        served = [{u for u in range(2000) if router.handle(ask(f"{stage}-{again}-{u}", u)).version == "v2"}
                  for again in (0, 1)]
        assert served[0] == served[1]
        groups.append(served[0])
    assert groups[0] < groups[1] < groups[2]


def test_a_repeated_request_gets_the_stored_answer_even_after_a_rollback(make):
    router = make(stage=4)
    first = router.handle(ask(1))
    move(router, ROLLED_BACK)
    assert first.version == "v2" and router.handle(ask(1)) == first
    assert router.handle(ask(2)).version == "v1"
    assert router.store.read("SELECT count(*) FROM requests") == [(2,)]


def test_a_retry_that_overtakes_a_slow_answer_wins_for_both(make):
    """The first try is stuck on the new version. After a rollback, the retry is answered by the old one."""
    started, release, answers = threading.Event(), threading.Event(), []

    def stuck(request):
        started.set()
        release.wait(30)
        return 1, 10.0

    router = make(stage=4, new=stuck)
    first = threading.Thread(target=lambda: answers.append(router.handle(ask(1))))
    first.start()
    assert started.wait(30)
    move(router, ROLLED_BACK)
    retry = router.handle(ask(1))
    release.set()
    first.join()
    assert retry.version == "v1" and answers == [retry]


def test_a_broken_new_version_never_breaks_an_answer(make):
    router = make(stage=4, new=broken)
    served = router.handle(ask(1))
    assert (served.version, served.article) == ("v1", 0)
    assert router.store.slow_votes(0)[0][:2] == (1, 1)  # still counted against the new version


def test_shadow_errors_are_recorded_and_never_reach_the_user(make):
    router = make(new=broken)
    assert {router.handle(ask(i)).version for i in range(50)} == {"v1"}
    router.shadow.drain()
    assert router.store.read("SELECT count(*), count(error), sum(slow) FROM shadow") == [(50, 50, 50)]


def test_a_stuck_shadow_does_not_slow_users_and_the_queue_is_bounded(make):
    release = threading.Event()

    def stuck(request):
        release.wait(30)
        return 1, 10.0

    router = make(new=stuck)
    router.shadow.waiting.maxsize = 20
    begin = time.monotonic()
    for i in range(100):
        router.handle(ask(i))
    assert time.monotonic() - begin < 10
    assert router.shadow.dropped >= 79
    release.set()
    router.shadow.drain()


def test_rollback_during_traffic(make, tmp_path):
    """Four threads send requests, some twice, while the route changes to rolled back."""
    router = make(stage=3, store=Store(str(tmp_path / "live.db")))
    threads, per_thread, after = 4, 400, threading.Event()
    answers, begun_after = [[] for _ in range(threads)], [set() for _ in range(threads)]

    def send(k):
        for i in range(per_thread):
            number = i if i % 10 == 0 else 1000 * (k + 1) + i  # every tenth id is sent by all threads
            if after.is_set():
                begun_after[k].add(str(number))
            answers[k].append(router.handle(ask(number)))

    workers = [threading.Thread(target=send, args=(k,)) for k in range(threads)]
    for worker in workers:
        worker.start()
    while router.store.read("SELECT count(*) FROM requests")[0][0] < 300:
        time.sleep(0.001)
    move(router, ROLLED_BACK)
    after.set()
    for worker in workers:
        worker.join()

    rows = router.store.read("SELECT id, served_by, route, assigned FROM requests")
    stored = {row[0]: row[1] for row in rows}
    assert len(rows) == len(stored) == threads * (per_thread - 40) + 40
    assert all(served.version == stored[served.request] for part in answers for served in part)
    last = router.route.number
    assert {served for _, served, route, _ in rows if route == last} == {"v1"}
    assert all((served == "v2") == bool(assigned) for _, served, _, assigned in rows)
    # A request that began after the rollback uses the new route, unless its id was already being answered.
    routes = {row[0]: row[2] for row in rows}
    late = {i for part in begun_after for i in part if int(i) >= 1000}
    assert late and all(routes[i] == last for i in late)

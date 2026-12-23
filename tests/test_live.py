"""The benchmark simulator must agree with the real path, decision by decision."""
import json

import numpy as np
import pytest

from rollout.drift import ALERT, RECENT, DriftMonitor
from rollout.live import LiveRollout, compare
from rollout.models import load
from rollout.policy import POLICIES
from rollout.world import SCENARIOS, make_harder, make_traffic, questions


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("policy", POLICIES)
def test_live_and_fast_paths_decide_the_same(scenario, policy):
    run = LiveRollout(scenario, policy, 11)
    run.play()
    assert run.report()["decisions"] == compare(scenario, 11)[policy]["decisions"]


def test_every_answered_request_has_one_version_that_matches_its_route():
    run = LiveRollout("small", "guarded", 11)
    run.play()
    wrong = run.store.read("""SELECT count(*) FROM requests WHERE served_by != CASE assigned WHEN 1 THEN 'v3' ELSE 'v1'
        END OR (stage IN (0, -1) AND assigned = 1)""")
    assert wrong == [(0,)]


def test_drift_monitor_sees_a_shift_and_not_noise():
    rng = np.random.default_rng(1)
    monitor = DriftMonitor(questions(rng, 20_000))
    assert monitor.level() == 0
    monitor.see(questions(rng, RECENT))
    assert monitor.level() < 0.05
    monitor.see(make_harder(questions(rng, RECENT)))
    assert monitor.level() > ALERT


def test_traffic_repeats_for_a_seed_and_differs_between_seeds():
    one, same, other = (make_traffic(SCENARIOS["small"], seed, 40) for seed in (1, 1, 2))
    assert np.array_equal(one.x, same.x) and np.array_equal(one.report_delay, same.report_delay)
    assert not np.array_equal(one.x[:50], other.x[:50])


def test_equal_answers_get_equal_outcomes():
    traffic = make_traffic(SCENARIOS["large"], 1, 60)
    same = traffic.article[0] == traffic.article[1]
    assert np.array_equal(traffic.report_delay[0, same], traffic.report_delay[1, same])


def test_a_changed_model_file_is_refused(tmp_path):
    model = json.loads((load.__globals__["FOLDER"] / "v1.json").read_text())
    model["weights"][0][0] += 0.1
    (tmp_path / "v1.json").write_text(json.dumps(model))
    with pytest.raises(ValueError, match="checksum"):
        load("v1", tmp_path)

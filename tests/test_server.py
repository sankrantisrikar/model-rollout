import json
import urllib.error
import urllib.request

import pytest


def get(address):
    try:
        with urllib.request.urlopen(address, timeout=60) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as problem:
        return problem.code, problem.read()


def test_run_contains_what_the_page_draws(link):
    status, body = get(link + "api/run?scenario=large&policy=guarded&seed=3&crash=0")
    run = json.loads(body)
    assert status == 200 and run["decisions"][-1]["reason"] == "worse: unsolved"
    assert len({len(run["minutes"][key]) for key in ("share", "exposed", "drift")}) == 1
    assert set(run["lanes"]) == {"fixed", "repeated", "guarded"}
    assert run["lanes"]["guarded"]["decisions"] == run["decisions"]


@pytest.mark.parametrize("query", [
    "", "scenario=x&policy=guarded&seed=1&crash=0", "scenario=large&policy=x&seed=1&crash=0",
    "scenario=large&policy=guarded&seed=-1&crash=0", "scenario=large&policy=guarded&seed=10000&crash=0",
    "scenario=large&policy=guarded&seed=1&crash=yes", "scenario=large&policy=guarded&seed=%C2%B2&crash=0"])
def test_bad_questions_are_refused_with_a_reason(link, query):
    status, body = get(link + "api/run?" + query)
    assert status == 400 and json.loads(body)["error"]


@pytest.mark.parametrize("path", ["../server.py", "%2e%2e/server.py", "nothing.html", "api/nothing"])
def test_only_page_files_are_served(link, path):
    assert get(link + path)[0] == 404


def test_the_page_and_the_saved_benchmark_are_served(link):
    assert b"Model Rollout" in get(link)[1]
    saved = json.loads(get(link + "api/benchmark")[1])
    assert set(saved["scenarios"]) == {"healthy", "small", "large", "spike", "drift"}

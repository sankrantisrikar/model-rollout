"""Drive the live page and, once recorded, the static replay."""
import functools
import http.server
import re
import threading
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
REPLAY = Path(__file__).resolve().parent.parent / "docs" / "demo"
READY = "body[data-state=ready]"
SLOW = 60_000
STEPS = ["Shadow mode", "Promoted", "Rolled back", "Rolled back", "Rolled back", "Promoted", "Rolled back"]


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        for options in ({}, {"channel": "chrome"}):
            try:
                browser = p.chromium.launch(**options)
                break
            except playwright.Error:
                continue
        else:
            pytest.skip("no browser installed")
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def replay_link():
    if not (REPLAY / "replay.json").exists():
        pytest.skip("not recorded yet: make record")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=REPLAY.parent))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/demo/"
    server.shutdown()
    server.server_close()


def new_page(browser, width=1366, height=850, motion="reduce"):
    page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion=motion)
    page.set_default_timeout(SLOW)
    page.problems = []
    page.on("pageerror", lambda error: page.problems.append(str(error)))
    return page


@pytest.fixture(params=[(1366, 850), (390, 844)], ids=["desktop", "phone"])
def page(browser, request):
    page = new_page(browser, *request.param)
    yield page
    page.close()
    assert not page.problems


def open_ready(page, link):
    page.goto(link)
    page.wait_for_selector(READY)


def no_sideways_scroll(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def status(page):
    return page.locator("#status").inner_text()


def walk_the_guide(page, live):
    page.get_by_role("button", name="Guided demo").click()
    for number, expected in enumerate(STEPS, start=1):
        page.get_by_text(f"Step {number} of {len(STEPS)}").wait_for()
        page.wait_for_selector(READY)
        page.wait_for_function("document.getElementById('guide-text').textContent.length > 40")
        assert expected in status(page), f"step {number}"
        assert no_sideways_scroll(page)
        assert live or ("Recorded replay" in page.locator("#guide-count").inner_text()
                        and page.locator("#replay-notice").bounding_box()["y"] == pytest.approx(0, abs=1))
        page.locator("#guide-next:enabled").click()
    assert page.locator("#guide").is_hidden()


def test_opens_at_the_top_and_fits(page, link):
    open_ready(page, link)
    assert page.evaluate("scrollY") == 0 and no_sideways_scroll(page)
    assert page.locator("#replay-notice").is_hidden()


def test_guided_demo_live(page, link):
    open_ready(page, link)
    walk_the_guide(page, live=True)


def test_guided_demo_replay(page, replay_link):
    page.goto(replay_link)
    assert page.locator("#replay-notice").is_visible()
    page.wait_for_selector(READY)
    assert page.evaluate("scrollY") == 0 and page.locator("#redraw").is_disabled()
    walk_the_guide(page, live=False)
    page.locator("#policy").select_option("fixed")  # after the guide, every choice still has a recording
    page.wait_for_selector(READY)
    assert "Promoted" in status(page) or "Rolled back" in status(page)


def test_the_minute_slider_moves_the_whole_page(page, link):
    open_ready(page, link)
    assert "Rolled back at minute 72" in status(page)
    page.locator("#minute").focus()
    page.keyboard.press("Home")
    assert "Shadow mode" in status(page) and "none yet" in page.locator("#votes").inner_text()
    for _ in range(45):
        page.keyboard.press("ArrowRight")
    assert "Canary: 5%" in status(page) and page.locator("#minute-text").inner_text() == "45"


def test_the_crash_is_shown_while_the_controller_is_down(page, link):
    open_ready(page, link)
    page.locator("#crash").check()
    page.wait_for_selector(READY)
    assert "Controller restarted" in page.locator("#events").inner_text()
    page.locator("#minute").fill("75")
    assert "Controller down" in status(page) and "25%" in status(page)


def test_playback_runs_and_can_be_paused(browser, link):
    page = new_page(browser, motion="no-preference")
    page.goto(link)
    page.wait_for_selector("body[data-state=playing]")
    page.get_by_role("button", name="Pause").click()
    page.wait_for_selector(READY)
    assert int(page.locator("#minute").input_value()) < 102
    page.get_by_role("button", name="Play").click()
    page.wait_for_function("document.getElementById('minute').value === '102'")
    page.wait_for_selector(READY)
    page.close()
    assert not page.problems


def test_slow_answers_never_replace_newer_ones(browser, link):
    page = new_page(browser)
    open_ready(page, link)

    def delay(route):
        page.wait_for_timeout(1500)
        route.continue_()

    page.route(re.compile("scenario=drift"), delay)
    page.locator("#scenario").select_option("drift")
    page.locator("#scenario").select_option("spike")
    page.wait_for_selector(READY)
    page.wait_for_timeout(3000)
    assert "becomes slow" in page.locator("#lesson").inner_text()
    page.close()


def test_guided_demo_with_every_request_delayed(browser, link):
    page = new_page(browser)
    page.route("**/api/**", lambda route: (page.wait_for_timeout(700), route.continue_()))
    open_ready(page, link)
    walk_the_guide(page, live=True)
    page.close()
    assert not page.problems


def test_a_server_problem_is_explained_and_recoverable(browser, link):
    page = new_page(browser)
    open_ready(page, link)
    page.route("**/api/run*", lambda route: route.fulfill(status=500, json={"error": "Something broke."}))
    page.locator("#scenario").select_option("small")
    page.wait_for_selector("body[data-state=error]")
    assert "Something broke. Choose a version again" in page.locator("#problem").inner_text()
    page.unroute("**/api/run*")
    page.locator("#scenario").select_option("spike")
    page.wait_for_selector(READY)
    assert page.locator("#problem").is_hidden()
    page.close()

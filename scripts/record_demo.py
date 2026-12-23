"""Record the guided demo from a real local run. Takes about two minutes, on purpose.

  python -m scripts.record_demo

Produces, all from the same run:
  docs/media/rollout.png           screenshot of a rollback
  docs/media/demo.mp4, .gif    the walkthrough video
  docs/demo/                   static replay of the server's responses (no server needed)

Refuses to run with uncommitted code, so the commit written into the replay is the code that ran.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import Browser, Error, Playwright, sync_playwright

from rollout.policy import POLICIES
from rollout.server import STATIC, start
from rollout.world import SCENARIOS

ROOT = Path(__file__).resolve().parent.parent
MEDIA, REPLAY = ROOT / "docs" / "media", ROOT / "docs" / "demo"
SIZE = {"width": 1366, "height": 850}
READ_SECONDS = [8, 5, 6, 6, 5, 6, 7]  # time to read each step after its playback, before the next click
DEMO_SEED, HEALTHY_SEED = 3, 43  # the seeds used in app.js


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def open_browser(p: Playwright) -> Browser:
    try:
        return p.chromium.launch()
    except Error:
        return p.chromium.launch(channel="chrome")


def build_replay(responses: dict, commit: str) -> None:
    if REPLAY.exists():
        shutil.rmtree(REPLAY)
    shutil.copytree(STATIC, REPLAY)
    page = REPLAY / "index.html"
    html = page.read_text()
    for live, replay in [
        ('name="page-mode" content="live"', 'name="page-mode" content="replay"'),
        ('id="replay-notice" hidden></div>', 'id="replay-notice">Recorded replay: saved results.</div>'),
    ]:
        assert html.count(live) == 1
        html = html.replace(live, replay)
    page.write_text(html)
    data = {"recorded_at": datetime.now(UTC).isoformat(timespec="seconds"), "commit": commit, "responses": responses}
    (REPLAY / "replay.json").write_text(json.dumps(data, separators=(",", ":")) + "\n")


def encode(video: Path) -> None:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    start_command = [ffmpeg, "-y", "-loglevel", "error", "-i", str(video)]
    subprocess.run([*start_command, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", "-movflags", "+faststart",
                    str(MEDIA / "demo.mp4")], check=True)
    subprocess.run([*start_command, "-vf",
                    "fps=1.5,scale=760:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];"
                    "[b][p]paletteuse=dither=none:diff_mode=rectangle", str(MEDIA / "demo.gif")], check=True)


def walk(page) -> None:
    page.get_by_role("button", name="Guided demo").click()
    for step, seconds in enumerate(READ_SECONDS, start=1):
        page.get_by_text(f"Step {step} of {len(READ_SECONDS)}").wait_for()
        page.wait_for_selector("body[data-state=ready]")
        page.wait_for_timeout(1000)
        if step == 4:
            page.screenshot(path=MEDIA / "rollout.png")
        page.wait_for_timeout(seconds * 1000)
        if step < len(READ_SECONDS):
            page.locator("#guide-next").hover()
            page.wait_for_timeout(300)
            page.locator("#guide-next").click()


def main() -> None:
    if git("status", "--porcelain", "--", "rollout", "scripts", "models", "results"):
        raise SystemExit("Commit your code first, so the recording can name the commit it shows.")
    commit = git("rev-parse", "--short", "HEAD")
    MEDIA.mkdir(parents=True, exist_ok=True)
    server = start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    link = f"http://127.0.0.1:{server.server_port}/"
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        browser = open_browser(p)
        # Run every rollout first. The server keeps the answers, so the video has no waiting in it.
        runs = [(name, policy, DEMO_SEED, crash) for name in SCENARIOS for policy in POLICIES for crash in (0, 1)]
        runs += [("healthy", "guarded", HEALTHY_SEED, 0), ("healthy", "repeated", HEALTHY_SEED, 0)]
        paths = ["api/options", "api/benchmark"]
        paths += ["api/run?scenario={}&policy={}&seed={}&crash={}".format(*run) for run in runs]
        asker = p.request.new_context(timeout=60_000)
        responses = {path: asker.get(link + path).json() for path in paths}
        context = browser.new_context(viewport=SIZE, record_video_dir=folder, record_video_size=SIZE)
        page = context.new_page()
        page.goto(link)
        page.wait_for_selector("body[data-state=ready]")
        page.wait_for_timeout(1500)
        walk(page)
        context.close()
        browser.close()
        encode(next(Path(folder).glob("*.webm")))
    server.shutdown()
    build_replay(responses, commit)
    print(f"Recorded at commit {commit}. Wrote {MEDIA} and {REPLAY}")


if __name__ == "__main__":
    main()

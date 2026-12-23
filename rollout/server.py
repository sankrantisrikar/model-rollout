"""Local web server for the demo page. Standard library only.

  python -m rollout.server
"""
from __future__ import annotations

import argparse
import json
import threading
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .live import LiveRollout, compare
from .policy import ALPHA_ROLLBACK, POLICIES, SHARES, SLOW, UNSOLVED
from .world import SCENARIOS, SHADOW_MINUTES

HERE = Path(__file__).resolve().parent
STATIC, RESULTS = HERE / "static", HERE.parent / "results"
MAX_SEED = 9999
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
one_at_a_time = threading.Lock()


class BadRequest(ValueError):
    pass


def options() -> dict:
    return {"max_seed": MAX_SEED, "shares": SHARES, "shadow_minutes": SHADOW_MINUTES,
            "boundary": 1 / ALPHA_ROLLBACK, "policies": list(POLICIES),
            "scenarios": [{"id": key, "title": s.title, "lesson": s.lesson, "new": s.new, "harmful": s.harmful}
                          for key, s in SCENARIOS.items()]}


@lru_cache(maxsize=64)
def run(scenario: str, policy: str, seed: int, crash: bool) -> dict:
    with one_at_a_time:
        rollout = LiveRollout(scenario, policy, seed, fault="after commit" if crash else "")
        rollout.play()
        report = rollout.report()
        rollout.store.close()
        rows = report.pop("rows")
        columns = {key: [row[key] for row in rows] for key in ("share", "exposed", "drift")}
        for guard in (UNSOLVED, SLOW):
            columns[guard] = {key: [row[guard][key] for row in rows] for key in ("evidence", "votes", "bad")}
        return {"scenario": scenario, "policy": policy, "seed": seed, "minutes": columns, **report,
                "lanes": compare(scenario, seed)}


def run_from_query(query: dict) -> dict:
    scenario, policy, seed, crash = (query.get(key, [""])[0] for key in ("scenario", "policy", "seed", "crash"))
    if scenario not in SCENARIOS or policy not in POLICIES:
        raise BadRequest("Unknown scenario or policy.")
    if not (seed.isascii() and seed.isdigit() and int(seed) <= MAX_SEED) or crash not in ("0", "1"):
        raise BadRequest(f"seed must be between 0 and {MAX_SEED}, and crash 0 or 1.")
    return run(scenario, policy, int(seed), crash == "1")


ROUTES = {
    "/api/options": lambda query: options(),
    "/api/run": run_from_query,
    "/api/benchmark": lambda query: json.loads((RESULTS / "compare.json").read_text()),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path in ROUTES:
            try:
                self.reply_json(200, ROUTES[url.path](parse_qs(url.query)))
            except BadRequest as problem:
                self.reply_json(400, {"error": str(problem)})
            return
        file = STATIC / (url.path.lstrip("/") or "index.html")
        if file.parent != STATIC or file.suffix not in TYPES or not file.is_file():
            self.reply_json(404, {"error": "Not found."})
            return
        self.reply(200, TYPES[file.suffix], file.read_bytes())

    def reply_json(self, status: int, body: dict) -> None:
        self.reply(status, "application/json", json.dumps(body, separators=(",", ":")).encode())

    def reply(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


def start(port: int = 0) -> ThreadingHTTPServer:
    """Port 0 picks a free one. The socket is already listening when this returns."""
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Open the rollout demo in your browser.")
    parser.add_argument("--port", type=int, default=0, help="default: any free port")
    parser.add_argument("--no-open", action="store_true", help="do not open a browser")
    args = parser.parse_args()
    server = start(args.port)
    link = f"http://127.0.0.1:{server.server_port}/"
    print(f"Model Rollout is running at {link}  (Ctrl+C to stop)", flush=True)
    if not args.no_open:
        webbrowser.open(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

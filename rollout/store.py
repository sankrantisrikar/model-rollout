"""Everything the rollout must remember, in one SQLite file."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass

from .policy import SHADOW, Decision

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
  id TEXT PRIMARY KEY, minute INTEGER NOT NULL, user INTEGER NOT NULL,
  route INTEGER NOT NULL, stage INTEGER NOT NULL, share REAL NOT NULL,
  assigned INTEGER NOT NULL,        -- 1 if this user belongs to the new version
  served_by TEXT NOT NULL,          -- the one version whose answer the user got
  article INTEGER NOT NULL, slow INTEGER NOT NULL,
  vote INTEGER NOT NULL             -- 1 for the user's first request in this phase
);
CREATE INDEX IF NOT EXISTS votes ON requests (minute) WHERE vote = 1;
CREATE TABLE IF NOT EXISTS voters (phase TEXT, user INTEGER, PRIMARY KEY (phase, user)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS shadow (request TEXT PRIMARY KEY, article INTEGER, slow INTEGER NOT NULL, error TEXT);
CREATE TABLE IF NOT EXISTS reports (request TEXT PRIMARY KEY REFERENCES requests (id), minute INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS routes (number INTEGER PRIMARY KEY, minute INTEGER NOT NULL, stage INTEGER NOT NULL,
  reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attention (minute INTEGER NOT NULL, what TEXT NOT NULL, value REAL NOT NULL);
CREATE TABLE IF NOT EXISTS progress (one INTEGER PRIMARY KEY CHECK (one = 1), last_minute INTEGER NOT NULL);
INSERT OR IGNORE INTO progress VALUES (1, -1);
"""


@dataclass(frozen=True)
class Route:
    number: int
    stage: int


@dataclass(frozen=True)
class Served:
    request: str
    version: str
    article: int


class Superseded(RuntimeError):
    """Another controller already processed this minute."""


class Store:
    def __init__(self, path: str = ":memory:") -> None:
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=30)
        self.lock = threading.RLock()
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.db.execute("INSERT OR IGNORE INTO routes VALUES (1, -1, ?, 'start')", (SHADOW,))

    @contextmanager
    def transaction(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")

    def read(self, sql: str, *values) -> list[tuple]:
        with self.lock:
            return self.db.execute(sql, values).fetchall()

    # ---------- requests ----------
    def find(self, request: str) -> Served | None:
        rows = self.read("SELECT id, served_by, article FROM requests WHERE id = ?", request)
        return Served(*rows[0]) if rows else None

    def record(self, served: Served, minute: int, user: int, route: Route, share: float, assigned: bool,
               slow: bool) -> Served:
        """Store the answer, or return the one already stored if this request arrived twice."""
        with self.transaction() as db:
            earlier = self.find(served.request)
            if earlier:
                return earlier
            phase = "shadow" if route.stage == SHADOW else "canary"
            vote = db.execute("INSERT OR IGNORE INTO voters VALUES (?, ?)", (phase, user)).rowcount
            db.execute("INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (served.request, minute, user, route.number, route.stage, share, assigned, served.version,
                        served.article, slow, vote))
        return served

    def record_shadow(self, request: str, article: int | None, slow: bool, error: str | None) -> None:
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO shadow VALUES (?, ?, ?, ?)", (request, article, slow, error))

    def report(self, request: str, minute: int) -> bool:
        """"This did not solve it." False if the request is unknown or was already reported."""
        with self.lock:
            return self.db.execute("INSERT OR IGNORE INTO reports SELECT id, ? FROM requests WHERE id = ?",
                                   (minute, request)).rowcount == 1

    # ---------- votes ----------
    def shadow_pairs(self, minute: int) -> list[tuple]:
        return self.read("""SELECT r.slow, s.slow FROM requests r JOIN shadow s ON s.request = r.id
            WHERE r.minute = ? AND r.vote = 1 AND r.stage = 0 ORDER BY r.rowid""", minute)

    def slow_votes(self, minute: int) -> list[tuple]:
        return self.read("""SELECT assigned, slow, share, stage FROM requests
            WHERE minute = ? AND vote = 1 AND stage > 0 ORDER BY rowid""", minute)

    def unsolved_votes(self, minute: int, window: int) -> list[tuple]:
        """Votes of one minute, read once their window is over. Reports after the window do not count."""
        return self.read("""SELECT r.assigned, p.request IS NOT NULL, r.share, r.stage
            FROM requests r LEFT JOIN reports p ON p.request = r.id AND p.minute <= r.minute + ?
            WHERE r.minute = ? AND r.vote = 1 AND r.stage > 0 ORDER BY r.rowid""", window, minute)

    # ---------- decisions ----------
    def route(self) -> Route:
        return Route(*self.read("SELECT number, stage FROM routes ORDER BY number DESC LIMIT 1")[0])

    def routes(self) -> list[tuple]:
        return self.read("SELECT number, minute, stage, reason FROM routes ORDER BY number")

    def last_minute(self) -> int:
        return self.read("SELECT last_minute FROM progress")[0][0]

    def finish_minute(self, minute: int, decision: Decision | None, attention: float | None) -> None:
        """The minute, its decision and the new route become true together or not at all."""
        with self.transaction() as db:
            moved = db.execute("UPDATE progress SET last_minute = ? WHERE last_minute = ?", (minute, minute - 1))
            if moved.rowcount == 0:
                raise Superseded(f"Minute {minute} was already processed.")
            if decision:
                db.execute("INSERT INTO routes (minute, stage, reason) VALUES (?, ?, ?)",
                           (minute, decision.stage, decision.reason))
            if attention is not None:
                db.execute("INSERT INTO attention VALUES (?, 'input drift', ?)", (minute, attention))

    def close(self) -> None:
        self.db.close()

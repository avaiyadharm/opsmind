"""Durable offline buffer (SQLite) for telemetry that could not be sent yet.

* Events are keyed by a unique ``event_id`` (UUID) -> INSERT OR IGNORE makes enqueue idempotent.
* Bounded: when ``max_rows`` is exceeded the *oldest* rows are dropped (we prefer fresh
  telemetry over unbounded disk growth) and a drop counter is kept.
* A single connection is shared between the producer and sender threads, so all access
  is serialised with a mutex (sqlite3 connections are not safe for concurrent use).
* WAL journal mode keeps writes cheap and crash-safe.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any


class SQLiteBuffer:
    def __init__(self, path: Path | str, max_rows: int = 50_000) -> None:
        self.max_rows = max_rows
        self.dropped = 0
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level="IMMEDIATE")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS outbox (seq INTEGER PRIMARY KEY AUTOINCREMENT,"
            " event_id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)"
        )

    def put(self, event: dict[str, Any]) -> None:
        payload = json.dumps(event, default=str)
        with self._lock:
            with self._conn:
                self._conn.execute("INSERT OR IGNORE INTO outbox(event_id, payload) VALUES (?, ?)",
                                   (event["event_id"], payload))
                (count,) = self._conn.execute("SELECT COUNT(*) FROM outbox").fetchone()
                overflow = count - self.max_rows
                if overflow > 0:
                    self._conn.execute("DELETE FROM outbox WHERE seq IN (SELECT seq FROM outbox ORDER BY seq LIMIT ?)",
                                       (overflow,))
            self.dropped += max(0, overflow)

    def peek(self, limit: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT payload FROM outbox ORDER BY seq LIMIT ?", (limit,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def ack(self, event_ids: list[str]) -> None:
        if not event_ids:
            return
        with self._lock, self._conn:
            self._conn.executemany("DELETE FROM outbox WHERE event_id = ?", [(e,) for e in event_ids])

    def __len__(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._conn.close()

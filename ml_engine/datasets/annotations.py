"""Record operator-reviewed intervals without modifying raw telemetry."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

LABELS = ("normal", "confirmed_anomaly", "expected_workload", "maintenance", "ambiguous", "unknown")


def utc_iso(value: str) -> str:
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if timestamp.utcoffset() is None:
        raise ValueError("Include a time zone offset or Z")
    return timestamp.astimezone(UTC).isoformat(timespec="microseconds")


def open_labels(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS annotations (
            id INTEGER PRIMARY KEY,
            entity TEXT NOT NULL,
            start_at TEXT NOT NULL,
            end_at TEXT NOT NULL,
            label TEXT NOT NULL,
            CHECK (start_at < end_at),
            UNIQUE (entity, start_at, end_at, label)
        )
    """)
    connection.row_factory = sqlite3.Row
    return connection


def record(path: Path, entity: str, start: str, end: str, label: str) -> None:
    if not entity or len(entity) > 80 or label not in LABELS:
        raise ValueError("Provide a short dataset alias and one of the supported labels")
    start, end = utc_iso(start), utc_iso(end)
    if start >= end:
        raise ValueError("An annotation requires a positive interval")
    connection = open_labels(path)
    try:
        with connection:
            connection.execute(
                "INSERT OR IGNORE INTO annotations(entity, start_at, end_at, label) VALUES (?, ?, ?, ?)",
                (entity, start, end, label),
            )
    finally:
        connection.close()


def read(path: Path, entity: str) -> list[dict]:
    connection = open_labels(path)
    try:
        rows = connection.execute(
            "SELECT entity, start_at, end_at, label FROM annotations WHERE entity=? ORDER BY start_at, end_at, label",
            (entity,),
        )
        return [dict(row) for row in rows]
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=Path("data/labels/review.sqlite3"))
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("entity", help="Opaque dataset alias, for example host-a")
    add.add_argument("start")
    add.add_argument("end")
    add.add_argument("label", choices=LABELS)
    listing = sub.add_parser("list")
    listing.add_argument("entity")
    args = parser.parse_args()
    try:
        if args.command == "add":
            record(args.store, args.entity, args.start, args.end, args.label)
        else:
            print(json.dumps(read(args.store, args.entity), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

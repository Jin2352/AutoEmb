from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class CacheEvent:
    kind: str
    payload: dict[str, Any]
    session_id: str = ""
    edge_node_id: str = ""
    synced: bool = False
    event_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: float = field(default_factory=time.time)


class LocalCache:
    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.sqlite_path = cache_dir / "events.sqlite3"
        self.jsonl_path = cache_dir / "events.jsonl"
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.sqlite_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT,
                    timestamp REAL NOT NULL,
                    session_id TEXT NOT NULL DEFAULT '',
                    edge_node_id TEXT NOT NULL DEFAULT '',
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    synced INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(events)")}
            migrations = {
                "event_id": "ALTER TABLE events ADD COLUMN event_id TEXT",
                "session_id": "ALTER TABLE events ADD COLUMN session_id TEXT NOT NULL DEFAULT ''",
                "edge_node_id": "ALTER TABLE events ADD COLUMN edge_node_id TEXT NOT NULL DEFAULT ''",
                "synced": "ALTER TABLE events ADD COLUMN synced INTEGER NOT NULL DEFAULT 0",
            }
            for column, statement in migrations.items():
                if column not in columns:
                    conn.execute(statement)

    def append_event(self, event: CacheEvent | str, payload: dict[str, Any] | None = None) -> CacheEvent:
        if isinstance(event, str):
            event = CacheEvent(kind=event, payload=payload or {})
        payload_json = json.dumps(event.payload, ensure_ascii=False, sort_keys=True, default=str)
        with sqlite3.connect(self.sqlite_path) as conn:
            conn.execute(
                """
                INSERT INTO events(event_id, timestamp, session_id, edge_node_id, event_type, payload_json, synced)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.timestamp,
                    event.session_id,
                    event.edge_node_id,
                    event.kind,
                    payload_json,
                    1 if event.synced else 0,
                ),
            )
        with self.jsonl_path.open("a", encoding="utf-8") as fp:
            fp.write(
                json.dumps(
                    {
                        "event_id": event.event_id,
                        "timestamp": event.timestamp,
                        "session_id": event.session_id,
                        "edge_node_id": event.edge_node_id,
                        "type": event.kind,
                        "payload": event.payload,
                        "synced": event.synced,
                    },
                    ensure_ascii=False,
                    default=str,
                )
            )
            fp.write("\n")
        return event

    def unsynced_events(self) -> list[CacheEvent]:
        with sqlite3.connect(self.sqlite_path) as conn:
            rows = conn.execute(
                """
                SELECT event_id, timestamp, session_id, edge_node_id, event_type, payload_json, synced
                FROM events
                WHERE synced = 0
                ORDER BY id ASC
                """
            ).fetchall()
        return [
            CacheEvent(
                event_id=row[0] or "",
                timestamp=float(row[1]),
                session_id=row[2],
                edge_node_id=row[3],
                kind=row[4],
                payload=json.loads(row[5]),
                synced=bool(row[6]),
            )
            for row in rows
        ]

    def mark_synced(self, event_ids: list[str]) -> None:
        if not event_ids:
            return
        with sqlite3.connect(self.sqlite_path) as conn:
            conn.executemany("UPDATE events SET synced = 1 WHERE event_id = ?", [(event_id,) for event_id in event_ids])


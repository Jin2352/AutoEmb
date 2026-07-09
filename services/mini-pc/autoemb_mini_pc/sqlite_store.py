from __future__ import annotations

from dataclasses import asdict, is_dataclass
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any


class SQLiteStore:
    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "autoemb.sqlite3"
        self._init_schema()

    def save_session(self, session: dict[str, Any]) -> None:
        payload = self._normalize(session)
        with self._connection() as conn:
            conn.execute(
                """
                insert into sessions (session_id, status, payload_json, updated_at)
                values (?, ?, ?, datetime('now'))
                on conflict(session_id) do update set
                  status = excluded.status,
                  payload_json = excluded.payload_json,
                  updated_at = excluded.updated_at
                """,
                (payload["session_id"], payload.get("status", ""), json.dumps(payload, ensure_ascii=False)),
            )

    def load_session(self, session_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("select payload_json from sessions where session_id = ?", (session_id,)).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def save_event(self, event: dict[str, Any]) -> None:
        payload = self._normalize(event)
        with self._connection() as conn:
            conn.execute(
                """
                insert or replace into timeline_events
                  (session_id, event_id, event_type, payload_json, occurred_at)
                values (?, ?, ?, ?, ?)
                """,
                (
                    payload["session_id"],
                    payload["event_id"],
                    payload["event"],
                    json.dumps(payload, ensure_ascii=False),
                    payload["occurred_at"],
                ),
            )

    def list_events(self, session_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                select payload_json from timeline_events
                where session_id = ?
                order by cast(substr(event_id, 5) as integer)
                """,
                (session_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_evidence_reports(self, session_id: str, reports: list[Any]) -> None:
        with self._connection() as conn:
            for report in reports:
                payload = self._normalize(report)
                conn.execute(
                    """
                    insert or replace into evidence_reports
                      (session_id, report_id, payload_json)
                    values (?, ?, ?)
                    """,
                    (session_id, payload["report_id"], json.dumps(payload, ensure_ascii=False)),
                )

    def list_evidence_reports(self, session_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                select payload_json from evidence_reports
                where session_id = ?
                order by report_id
                """,
                (session_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_model_invocations(self, session_id: str, invocations: list[dict[str, Any]]) -> None:
        with self._connection() as conn:
            conn.execute("delete from model_invocations where session_id = ?", (session_id,))
            for ordinal, invocation in enumerate(invocations):
                payload = self._normalize(invocation) | {"session_id": session_id}
                conn.execute(
                    """
                    insert or replace into model_invocations
                      (session_id, request_id, task, payload_json, started_at, ordinal)
                    values (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        payload["session_id"],
                        payload["request_id"],
                        payload["task"],
                        json.dumps(payload, ensure_ascii=False),
                        payload["started_at"],
                        ordinal,
                    ),
                )

    def list_model_invocations(self, session_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                select payload_json from model_invocations
                where session_id = ?
                order by ordinal, started_at, request_id
                """,
                (session_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_approval(self, approval: dict[str, Any]) -> None:
        payload = self._normalize(approval)
        with self._connection() as conn:
            conn.execute(
                """
                insert or replace into approvals
                  (session_id, approval_id, approved, payload_json)
                values (?, ?, ?, ?)
                """,
                (
                    payload["session_id"],
                    payload["approval_id"],
                    1 if payload.get("approved") else 0,
                    json.dumps(payload, ensure_ascii=False),
                ),
            )

    def list_approvals(self, session_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                select payload_json from approvals
                where session_id = ?
                order by approval_id
                """,
                (session_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_audit_log(self, audit_log: dict[str, Any]) -> None:
        payload = self._normalize(audit_log)
        with self._connection() as conn:
            conn.execute(
                """
                insert or replace into audit_logs
                  (session_id, audit_id, action, payload_json, occurred_at)
                values (?, ?, ?, ?, ?)
                """,
                (
                    payload["session_id"],
                    payload["audit_id"],
                    payload["action"],
                    json.dumps(payload, ensure_ascii=False),
                    payload["occurred_at"],
                ),
            )

    def list_audit_logs(self, session_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                select payload_json from audit_logs
                where session_id = ?
                order by occurred_at, audit_id
                """,
                (session_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_edge_message_envelopes(self, session_id: str, envelopes: list[dict[str, Any]]) -> None:
        with self._connection() as conn:
            conn.execute("delete from edge_message_envelopes where session_id = ?", (session_id,))
            for envelope in envelopes:
                payload = self._normalize(envelope)
                if payload.get("session_id") != session_id:
                    continue
                conn.execute(
                    """
                    insert or replace into edge_message_envelopes
                      (session_id, message_id, correlation_id, direction, message_type, created_unix_ms, payload_json)
                    values (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        payload["message_id"],
                        payload["correlation_id"],
                        payload["direction"],
                        payload["message_type"],
                        int(payload["created_unix_ms"]),
                        json.dumps(payload, ensure_ascii=False),
                    ),
                )

    def list_edge_message_envelopes(self, session_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                select payload_json from edge_message_envelopes
                where session_id = ?
                order by created_unix_ms, message_id
                """,
                (session_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_fix_result(self, fix_result: Any) -> None:
        payload = self._normalize(fix_result)
        with self._connection() as conn:
            conn.execute(
                """
                insert or replace into fix_results
                  (session_id, fix_plan_id, payload_json)
                values (?, ?, ?)
                """,
                (payload["session_id"], payload["fix_plan_id"], json.dumps(payload, ensure_ascii=False)),
            )

    def load_fix_result(self, session_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "select payload_json from fix_results where session_id = ? order by fix_plan_id limit 1",
                (session_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def save_verification_result(self, verification_result: Any) -> None:
        payload = self._normalize(verification_result)
        with self._connection() as conn:
            conn.execute(
                """
                insert or replace into verification_results
                  (session_id, verification_task_id, payload_json)
                values (?, ?, ?)
                """,
                (
                    payload["session_id"],
                    payload["verification_task_id"],
                    json.dumps(payload, ensure_ascii=False),
                ),
            )

    def load_verification_result(self, session_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                select payload_json from verification_results
                where session_id = ?
                order by verification_task_id
                limit 1
                """,
                (session_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connection() as conn:
            conn.executescript(
                """
                create table if not exists sessions (
                  session_id text primary key,
                  status text not null,
                  payload_json text not null,
                  updated_at text not null
                );

                create table if not exists timeline_events (
                  session_id text not null,
                  event_id text not null,
                  event_type text not null,
                  payload_json text not null,
                  occurred_at text not null,
                  primary key (session_id, event_id)
                );

                create table if not exists evidence_reports (
                  session_id text not null,
                  report_id text not null,
                  payload_json text not null,
                  primary key (session_id, report_id)
                );

                create table if not exists model_invocations (
                  session_id text not null,
                  request_id text not null,
                  task text not null,
                  payload_json text not null,
                  started_at text not null,
                  ordinal integer not null default 0,
                  primary key (session_id, request_id)
                );

                create table if not exists approvals (
                  session_id text not null,
                  approval_id text not null,
                  approved integer not null,
                  payload_json text not null,
                  primary key (session_id, approval_id)
                );

                create table if not exists audit_logs (
                  session_id text not null,
                  audit_id text not null,
                  action text not null,
                  payload_json text not null,
                  occurred_at text not null,
                  primary key (session_id, audit_id)
                );

                create table if not exists edge_message_envelopes (
                  session_id text not null,
                  message_id text not null,
                  correlation_id text not null,
                  direction text not null,
                  message_type text not null,
                  created_unix_ms integer not null,
                  payload_json text not null,
                  primary key (session_id, message_id)
                );

                create table if not exists fix_results (
                  session_id text not null,
                  fix_plan_id text not null,
                  payload_json text not null,
                  primary key (session_id, fix_plan_id)
                );

                create table if not exists verification_results (
                  session_id text not null,
                  verification_task_id text not null,
                  payload_json text not null,
                  primary key (session_id, verification_task_id)
                );
                """
            )
            try:
                conn.execute("alter table model_invocations add column ordinal integer not null default 0")
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise

    def _normalize(self, value: Any) -> Any:
        if is_dataclass(value):
            return asdict(value)
        if isinstance(value, dict):
            return {key: self._normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._normalize(item) for item in value]
        return value


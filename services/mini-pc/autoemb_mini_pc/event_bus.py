from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .models import TimelineEvent, utc_now
from .sqlite_store import SQLiteStore


class InMemoryEventBus:
    def __init__(self, storage: SQLiteStore | None = None):
        self._storage = storage
        self._events_by_session: dict[str, list[dict[str, Any]]] = {}

    def publish(
        self,
        session_id: str,
        event: str,
        message: str,
        edge_node_id: str | None = None,
        severity: str = "info",
        payload: dict[str, Any] | None = None,
        occurred_at: str | None = None,
    ) -> dict[str, Any]:
        events = self._events_by_session.setdefault(session_id, [])
        envelope = {
            "event_id": f"evt_{len(events) + 1:06d}",
            "message_id": f"msg_{session_id}_{len(events) + 1:06d}",
            "correlation_id": session_id,
            "event": event,
            "type": event,
            "session_id": session_id,
            "edge_node_id": edge_node_id,
            "severity": severity,
            "message": message,
            "payload": payload or {},
            "occurred_at": occurred_at or utc_now(),
        }
        events.append(envelope)
        if self._storage is not None:
            self._storage.save_event(envelope)
        return dict(envelope)

    def publish_timeline_event(self, event: TimelineEvent) -> dict[str, Any]:
        return self.publish(
            session_id=event.session_id,
            event=event.event,
            message=event.message,
            edge_node_id=event.edge_node_id,
            severity=event.severity,
            payload=asdict(event)["payload"],
            occurred_at=event.occurred_at,
        )

    def list_events(self, session_id: str, after_event_id: str | None = None) -> list[dict[str, Any]]:
        events = self._events_by_session.get(session_id, [])
        if not events and self._storage is not None:
            events = self._storage.list_events(session_id)
        if after_event_id is None:
            return [dict(event) for event in events]

        start_index = 0
        for index, event in enumerate(events):
            if event["event_id"] == after_event_id:
                start_index = index + 1
                break
        return [dict(event) for event in events[start_index:]]


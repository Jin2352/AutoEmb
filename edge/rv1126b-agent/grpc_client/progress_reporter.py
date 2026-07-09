from __future__ import annotations

from typing import Any

from cache.local_cache import CacheEvent, LocalCache
from grpc_client.edge_stream import EdgeStream


class ProgressReporter:
    """Agent progress reporter: local cache plus gRPC-style upstream events."""

    KEY_EVENTS = {
        "agent_started",
        "agent_file_changed",
        "agent_build_result",
        "agent_flash_result",
        "agent_confirm_required",
        "agent_completed",
        "agent_error",
    }

    def __init__(self, cache: LocalCache, grpc_stream: EdgeStream, edge_node_id: str, session_id: str = "") -> None:
        self.cache = cache
        self.stream = grpc_stream
        self.edge_node_id = edge_node_id
        self.session_id = session_id

    async def report(self, event_type: str, payload: dict[str, Any]) -> None:
        should_sync = event_type in self.KEY_EVENTS
        event = CacheEvent(
            session_id=self.session_id,
            kind=event_type,
            payload=payload,
            edge_node_id=self.edge_node_id,
            synced=False,
        )
        self.cache.append_event(event)
        if should_sync:
            await self.stream.send_event(
                {
                    "session_id": self.session_id,
                    "edge_node_id": self.edge_node_id,
                    "kind": event_type,
                    "payload": payload,
                }
            )
            self.cache.mark_synced([event.event_id])

    async def sync_unsent_once(self) -> list[str]:
        return await self.stream.sync_unsent_once(self.cache, self.KEY_EVENTS)



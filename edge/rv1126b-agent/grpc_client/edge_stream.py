from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

from cache.local_cache import LocalCache
from grpc_client.messages import CenterMessage


EventSender = Callable[[dict[str, Any]], Awaitable[None]]


class EdgeStream:
    """Small adapter around the bidirectional EdgeStream Connect client.

    The production Connect transport can be injected as `sender`. Tests and
    offline RV runs use the in-memory sent_events buffer while preserving the
    same send_event/sync_unsent_once semantics.
    """

    def __init__(self, center_url: str = "", sender: EventSender | None = None) -> None:
        self.center_url = center_url
        self._sender = sender
        self.sent_events: list[dict[str, Any]] = []
        self.connected = bool(sender) or not center_url
        self._incoming: asyncio.Queue[CenterMessage] = asyncio.Queue()

    async def send_event(self, event: dict[str, Any]) -> None:
        normalized = {
            "session_id": event.get("session_id", ""),
            "edge_node_id": event.get("edge_node_id", ""),
            "kind": event["kind"],
            "payload": event.get("payload", {}),
        }
        if self._sender:
            await self._sender(normalized)
        self.sent_events.append(normalized)

    async def sync_unsent_once(self, cache: LocalCache, key_events: set[str]) -> list[str]:
        synced_ids: list[str] = []
        for event in cache.unsynced_events():
            if event.kind not in key_events:
                continue
            await self.send_event(
                {
                    "session_id": event.session_id,
                    "edge_node_id": event.edge_node_id,
                    "kind": event.kind,
                    "payload": event.payload,
                }
            )
            synced_ids.append(event.event_id)
        cache.mark_synced(synced_ids)
        return synced_ids

    async def recv(self) -> CenterMessage:
        return await self._incoming.get()

    async def feed_center_message(self, message: CenterMessage | dict[str, Any]) -> None:
        if isinstance(message, dict):
            message = CenterMessage.from_mapping(message)
        await self._incoming.put(message)


class JsonLineEdgeStream(EdgeStream):
    """Development transport: write outgoing events as JSON lines to a stream."""

    def __init__(self, writer, center_url: str = "") -> None:
        super().__init__(center_url=center_url)
        self.writer = writer

    async def send_event(self, event: dict[str, Any]) -> None:
        await super().send_event(event)
        line = json.dumps(self.sent_events[-1], ensure_ascii=False, default=str)
        self.writer.write(line + "\n")
        flush = getattr(self.writer, "flush", None)
        if flush:
            await asyncio.to_thread(flush)


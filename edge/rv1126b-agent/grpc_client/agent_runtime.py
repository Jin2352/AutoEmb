from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from config import Config
from grpc_client.edge_stream import EdgeStream
from grpc_client.messages import CenterMessage


CenterMessageHandler = Callable[[Config, CenterMessage, EdgeStream], Awaitable[object | None]]


async def run_center_task_loop(config: Config, stream: EdgeStream, handler: CenterMessageHandler) -> None:
    """Dispatch CenterMessage payloads received from the bidirectional stream."""

    while True:
        message: CenterMessage = await stream.recv()
        await handler(config, message, stream)


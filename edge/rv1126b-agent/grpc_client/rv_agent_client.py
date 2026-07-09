from __future__ import annotations

import asyncio
import json
import os
import platform
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import grpc

GENERATED_DIR = Path(__file__).resolve().parents[1] / "grpc_generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import edge_pb2  # type: ignore  # noqa: E402
import edge_pb2_grpc  # type: ignore  # noqa: E402

from config import Config
from grpc_client.edge_stream import EdgeStream
from grpc_client.messages import AgentTask, CenterMessage


def grpc_target(url: str) -> str:
    if url.startswith("grpc://"):
        return url.removeprefix("grpc://")
    if url.startswith("http://"):
        return url.removeprefix("http://")
    if url.startswith("https://"):
        return url.removeprefix("https://")
    return url


class GrpcEdgeClient(EdgeStream):
    def __init__(self, config: Config) -> None:
        super().__init__(center_url=config.center_url)
        self.config = config
        self.target = grpc_target(config.center_url)
        self.channel: grpc.aio.Channel | None = None
        self.registration: edge_pb2_grpc.EdgeRegistrationServiceStub | None = None
        self.health: edge_pb2_grpc.HealthServiceStub | None = None
        self.stream_stub: edge_pb2_grpc.EdgeStreamServiceStub | None = None
        self.edge_node_id_int: int = 0
        self._outgoing: asyncio.Queue[edge_pb2.EdgeMessage] = asyncio.Queue()
        self._health_task: asyncio.Task[None] | None = None

    async def connect(self) -> None:
        if not self.target:
            raise ValueError("center_url is required for GrpcEdgeClient")
        self.channel = grpc.aio.insecure_channel(self.target)
        self.registration = edge_pb2_grpc.EdgeRegistrationServiceStub(self.channel)
        self.health = edge_pb2_grpc.HealthServiceStub(self.channel)
        self.stream_stub = edge_pb2_grpc.EdgeStreamServiceStub(self.channel)

    async def register_edge(self) -> int:
        if not self.registration:
            await self.connect()
        assert self.registration is not None
        request = edge_pb2.RegisterEdgeRequest(
            name=self.config.edge_node_id,
            hostname=socket.gethostname(),
            tailnet_ip=self._primary_ip(),
            os_version=f"{platform.system()} {platform.release()}",
            agent_version="0.3.0",
            capabilities=["gdb", "jlink", "uart", "stm32_build", "stm32_flash", "agent_loop"],
        )
        response = await self._retry_rpc(lambda: self.registration.RegisterEdge(request, timeout=10), "RegisterEdge")
        self.edge_node_id_int = int(getattr(response, "edge_node_id", 0))
        self.connected = True
        return self.edge_node_id_int

    async def report_health_once(self, status: str = "online", message: str = "") -> None:
        if not self.health:
            await self.connect()
        assert self.health is not None
        request = edge_pb2.HealthReportRequest(
            edge_node_id=self.edge_node_id_int,
            status=status,
            message=message,
        )
        await self._retry_rpc(lambda: self.health.ReportHealth(request, timeout=10), "ReportHealth", attempts=3)

    def start_health_loop(self, interval: float = 30.0) -> None:
        if self._health_task and not self._health_task.done():
            return
        self._health_task = asyncio.create_task(self._health_loop(interval))

    async def _health_loop(self, interval: float) -> None:
        while True:
            try:
                await self.report_health_once()
            except Exception as exc:  # noqa: BLE001 - keep heartbeat loop alive
                print(f"health report failed: {exc}", file=sys.stderr)
            await asyncio.sleep(interval)

    async def send_event(self, event: dict[str, Any]) -> None:
        normalized = {
            "session_id": event.get("session_id", ""),
            "edge_node_id": event.get("edge_node_id", self.config.edge_node_id),
            "kind": event["kind"],
            "payload": event.get("payload", {}),
        }
        self.sent_events.append(normalized)
        await self._outgoing.put(self._edge_message_from_event(normalized))

    async def send_device_status(self, status: str = "online", payload: dict[str, Any] | None = None) -> None:
        await self._outgoing.put(
            edge_pb2.EdgeMessage(
                device_status=edge_pb2.DeviceStatusEvent(
                    edge_node_id=int(self.edge_node_id_int or 0),
                    target_device_id=int(self.config.target_device_id),
                    status=status,
                )
            )
        )

    async def send_edge_message(self, message) -> None:
        await self._outgoing.put(message)

    async def run_stream_forever(self) -> None:
        if not self.stream_stub:
            await self.connect()
        assert self.stream_stub is not None
        while True:
            try:
                await self.send_device_status("online")
                print(
                    f"Connect stream opening to {self.target}; sent initial device_status "
                    f"edge_node_id={self.edge_node_id_int} target_device_id={self.config.target_device_id}",
                    flush=True,
                )
                print(f"edge stream connected to {self.target}", flush=True)
                async for hub_message in self.stream_stub.Connect(self._request_iterator()):
                    which = hub_message.WhichOneof("payload")
                    print(f"received HubMessage payload={which}", flush=True)
                    center = self._center_message_from_hub(hub_message)
                    if center.agent_task:
                        await self.feed_center_message(center)
                    elif center.kind:
                        await self.feed_center_message(center)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - reconnect loop
                print(f"edge stream disconnected: {exc}; reconnecting in 5s", file=sys.stderr)
                await asyncio.sleep(5)

    async def close(self) -> None:
        if self._health_task:
            self._health_task.cancel()
            await asyncio.gather(self._health_task, return_exceptions=True)
        if self.channel:
            await self.channel.close()

    async def _request_iterator(self):
        while True:
            yield await self._outgoing.get()

    def _edge_message_from_event(self, event: dict[str, Any]):
        kind = str(event["kind"])
        payload = dict(event.get("payload", {}))
        session_id = str(event.get("session_id") or payload.get("session_id") or self.config.session_id)
        edge_node_id = str(event.get("edge_node_id") or self.config.edge_node_id)

        if kind == "agent_file_changed":
            return edge_pb2.EdgeMessage(
                file_changed=edge_pb2.FileChangedEvent(
                    session_id=session_id,
                    path=str(payload.get("path") or payload.get("file", "")),
                    old_content=str(payload.get("old_content", "")),
                    new_content=str(payload.get("new_content", "")),
                    diff=str(payload.get("diff", "")),
                )
            )
        if kind == "agent_build_result":
            return edge_pb2.EdgeMessage(
                build_result=edge_pb2.BuildResult(
                    session_id=session_id,
                    success=bool(payload.get("ok", False)),
                    output=str(payload.get("tail") or payload.get("log") or payload.get("message", "")),
                    error=str(payload.get("error", "")),
                )
            )
        if kind == "agent_flash_result":
            return edge_pb2.EdgeMessage(
                flash_result=edge_pb2.FlashResult(
                    session_id=session_id,
                    success=bool(payload.get("ok", False)),
                    output=str(payload.get("message", "")),
                    error=str(payload.get("error", "")),
                )
            )
        return edge_pb2.EdgeMessage(
            agent_event=edge_pb2.AgentEvent(
                session_id=session_id,
                type=kind,
                message=str(payload.get("summary") or payload.get("message") or payload.get("error") or kind),
                payload_json=json.dumps(payload, ensure_ascii=False, default=str),
                occurred_at=datetime.now(timezone.utc).isoformat(),
            )
        )

    def _center_message_from_hub(self, hub_message) -> CenterMessage:
        which = hub_message.WhichOneof("payload")
        if which == "agent_task":
            task = hub_message.agent_task
            return CenterMessage(
                agent_task=AgentTask(
                    goal=task.goal,
                    mode=task.mode or "auto",
                    skill=getattr(task, "skill", ""),
                    session_id=getattr(task, "session_id", ""),
                )
            )
        if not which:
            return CenterMessage()
        msg = getattr(hub_message, which)
        payload = {}
        for field in msg.DESCRIPTOR.fields:
            value = getattr(msg, field.name)
            payload[field.name] = value
        return CenterMessage(kind=which, payload=payload)

    def _primary_ip(self) -> str:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.connect((self.target.split(":", 1)[0], 1))
            ip = sock.getsockname()[0]
            sock.close()
            return ip
        except Exception:
            return ""

    async def _retry_rpc(self, call_factory, name: str, attempts: int = 5):
        last_exc: Exception | None = None
        for index in range(attempts):
            try:
                return await call_factory()
            except grpc.aio.AioRpcError as exc:
                last_exc = exc
                if index == attempts - 1:
                    raise
                delay = min(5.0, 0.5 * (2**index))
                print(f"{name} failed ({exc.code().name}: {exc.details()}); retrying in {delay:.1f}s", file=sys.stderr)
                await asyncio.sleep(delay)
        assert last_exc is not None
        raise last_exc


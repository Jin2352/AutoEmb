from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict, deque
from typing import Any


RESPONSE_TO_TASK_TYPE = {
    "build_result": "build",
    "flash_result": "flash",
    "debug_result": "debug",
    "file_list_response": "file_list",
    "file_content_response": "file_content",
    "file_write_response": "file_write",
    "breakpoint_list_response": "breakpoint_list",
    "breakpoint_set_response": "breakpoint_set",
    "breakpoint_clear_response": "breakpoint_clear",
}


class EdgeTaskDispatcher:
    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue[dict[str, Any]]] = defaultdict(asyncio.Queue)
        self._global_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._responses: dict[str, asyncio.Queue[dict[str, Any]]] = defaultdict(asyncio.Queue)
        self._pending_by_key: dict[tuple[str, str], deque[str]] = defaultdict(deque)
        self._task_types: dict[str, str] = {}

    async def enqueue(self, session_id: int | str, task: dict[str, Any]) -> str:
        task_id = str(task.get("task_id") or uuid.uuid4())
        session_key = self._session_key(session_id)
        task_type = str(task.get("type") or "")
        task["task_id"] = task_id
        task["session_id"] = session_key
        self._task_types[task_id] = task_type
        if task_type:
            self._pending_by_key[(session_key, task_type)].append(task_id)
        await self._queues[session_key].put(dict(task))
        await self._global_queue.put(dict(task))
        return task_id

    async def dequeue(self, session_id: int | str, timeout: float = 2.0) -> dict[str, Any] | None:
        try:
            return await asyncio.wait_for(self._queues[self._session_key(session_id)].get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def dequeue_global(self, timeout: float = 2.0) -> dict[str, Any] | None:
        try:
            return await asyncio.wait_for(self._global_queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    def dequeue_global_nowait(self) -> dict[str, Any] | None:
        try:
            return self._global_queue.get_nowait()
        except asyncio.QueueEmpty:
            return None

    def resolve_response_task_id(
        self,
        session_id: int | str | None,
        response_type: str,
        explicit_task_id: str | None = None,
    ) -> str:
        if explicit_task_id:
            return str(explicit_task_id)
        task_type = RESPONSE_TO_TASK_TYPE.get(response_type, response_type)
        queue = self._pending_by_key.get((self._session_key(session_id or ""), task_type))
        if queue:
            return queue.popleft()
        return ""

    async def put_response(self, task_id: str, response: dict[str, Any]) -> None:
        if not task_id:
            return
        response.setdefault("task_id", task_id)
        await self._responses[task_id].put(dict(response))

    async def wait_response(self, task_id: str, timeout: float = 30.0) -> dict[str, Any] | None:
        try:
            return await asyncio.wait_for(self._responses[task_id].get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    def remove_session(self, session_id: int | str) -> None:
        key = self._session_key(session_id)
        self._queues.pop(key, None)
        for pending_key in list(self._pending_by_key):
            if pending_key[0] == key:
                self._pending_by_key.pop(pending_key, None)

    def _session_key(self, session_id: int | str) -> str:
        return str(session_id)


dispatcher = EdgeTaskDispatcher()


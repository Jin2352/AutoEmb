from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Protocol


class AgentEvent(str, Enum):
    STARTED = "agent_started"
    THINKING = "agent_thinking"
    REASONING = "agent_reasoning"
    TOOL_CALL = "agent_tool_call"
    TOOL_RESULT = "agent_tool_result"
    FILE_CHANGED = "agent_file_changed"
    BUILD_RESULT = "agent_build_result"
    FLASH_RESULT = "agent_flash_result"
    CLARIFY_ASK = "agent_clarify_ask"
    CLARIFY_CHOICES = "agent_clarify_choices"
    PLAN_READY = "agent_plan_ready"
    CONFIRM_REQUIRED = "agent_confirm_required"
    STAGE_START = "agent_stage_start"
    STAGE_DONE = "agent_stage_done"
    AGENT_COMPLETED = "agent_completed"
    AGENT_ERROR = "agent_error"


@dataclass(frozen=True)
class DiffPayload:
    file: str
    diff: str
    summary: str
    old_content: str
    new_content: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class Event:
    type: AgentEvent
    payload: dict[str, Any]
    timestamp: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "payload": self.payload,
            "timestamp": self.timestamp or time.time(),
        }


class EventReporter(Protocol):
    async def report(self, event_type: str, payload: dict[str, Any]) -> None:
        ...


class EventSink:
    def __init__(self, reporter: EventReporter | None = None) -> None:
        self.events: list[Event] = []
        self.reporter = reporter
        self._pending: list[Any] = []

    def set_reporter(self, reporter: EventReporter | None) -> None:
        self.reporter = reporter

    def emit(self, event_type: AgentEvent, **payload: Any) -> Event:
        event = Event(type=event_type, payload=payload, timestamp=time.time())
        self.events.append(event)
        if self.reporter:
            try:
                import asyncio

                task = asyncio.create_task(self.reporter.report(event.type.value, event.payload))
                self._pending.append(task)
                task.add_done_callback(self._remove_pending)
            except RuntimeError:
                pass
        return event

    def _remove_pending(self, task: Any) -> None:
        try:
            self._pending.remove(task)
        except ValueError:
            pass

    async def flush(self) -> None:
        if not self._pending:
            return
        import asyncio

        await asyncio.gather(*list(self._pending), return_exceptions=True)


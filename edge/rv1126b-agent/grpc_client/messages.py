from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AgentTask:
    goal: str
    mode: str = "auto"
    skill: str = ""
    session_id: str = ""

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "AgentTask":
        return cls(
            goal=str(payload.get("goal", "")),
            mode=str(payload.get("mode", "auto") or "auto"),
            skill=str(payload.get("skill", "") or ""),
            session_id=str(payload.get("session_id", "") or ""),
        )


@dataclass(frozen=True)
class CenterMessage:
    agent_task: AgentTask | None = None
    kind: str = ""
    payload: dict[str, Any] | None = None

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "CenterMessage":
        task = payload.get("agent_task")
        return cls(agent_task=AgentTask.from_mapping(task)) if isinstance(task, dict) else cls()


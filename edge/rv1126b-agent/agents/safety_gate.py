from __future__ import annotations

from dataclasses import dataclass

from config import AgentMode
from interaction.events import AgentEvent, EventSink


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    reason: str
    requires_confirmation: bool = False


class SafetyGate:
    def __init__(self, mode: AgentMode, approve_risk: bool = False, events: EventSink | None = None) -> None:
        self.mode = mode
        self.approve_risk = approve_risk
        self.events = events or EventSink()

    def check_tool(self, tool_name: str, high_risk: bool, args: dict) -> SafetyDecision:
        if not high_risk:
            return SafetyDecision(True, "low risk")

        if self.mode in (AgentMode.AUTO, AgentMode.GOAL) and self.approve_risk:
            return SafetyDecision(True, "high-risk tool approved")

        self.events.emit(
            AgentEvent.CONFIRM_REQUIRED,
            tool=tool_name,
            args=args,
            mode=self.mode.value,
            reason="high-risk tool requires explicit confirmation",
        )
        return SafetyDecision(False, "high-risk tool requires explicit confirmation", True)


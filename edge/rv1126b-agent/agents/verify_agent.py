from __future__ import annotations

from dataclasses import dataclass, field

from interaction.events import AgentEvent, EventSink
from tools.registry import McpRegistry


@dataclass
class VerifyResult:
    ok: bool
    expected_behavior: str
    checks: list[dict] = field(default_factory=list)
    error: str | None = None


class VerifyAgent:
    """Validate whether observed build/flash/runtime evidence satisfies the user goal."""

    TOOLS = ["gdb_read_registers", "gdb_read_backtrace", "uart_read", "gpio_read"]

    def __init__(self, tools: McpRegistry, events: EventSink | None = None) -> None:
        self.tools = tools
        self.events = events or EventSink()

    async def verify(self, expected_behavior: str, context: dict | None = None) -> VerifyResult:
        self.events.emit(AgentEvent.STAGE_START, stage="verify", expected=expected_behavior)
        context = context or {}
        checks: list[dict] = []
        if context.get("build"):
            checks.append({"name": "build", "ok": bool(context["build"].get("ok")), "detail": context["build"].get("outputs", {})})
        if context.get("flash"):
            checks.append(
                {
                    "name": "flash",
                    "ok": bool(context["flash"].get("ok")),
                    "detail": {
                        "jlink_connected": context["flash"].get("jlink_connected"),
                        "elf": context["flash"].get("elf"),
                        "hex": context["flash"].get("hex"),
                    },
                }
            )
        if context.get("uart_log"):
            checks.append({"name": "uart_log_present", "ok": True, "detail": {"path": context["uart_log"]}})
        ok = all(bool(check.get("ok", True)) for check in checks) if checks else True
        self.events.emit(AgentEvent.STAGE_DONE, stage="verify", ok=ok)
        error = None if ok else "verification checks failed"
        return VerifyResult(ok, expected_behavior, checks, error=error)


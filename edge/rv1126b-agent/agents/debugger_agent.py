from __future__ import annotations

from dataclasses import dataclass, field

from agents.deepseek_client import DeepseekClient
from agents.llm_tool_loop import LlmToolLoop
from interaction.events import AgentEvent, EventSink
from tools.registry import McpRegistry


@dataclass
class DiagnosisResult:
    ok: bool
    summary: str
    evidence: dict = field(default_factory=dict)
    error: str | None = None


class DebuggerAgent:
    TOOLS = [
        "gdb_halt",
        "gdb_reset_halt",
        "gdb_reset_run",
        "gdb_continue",
        "gdb_step",
        "gdb_next",
        "gdb_read_registers",
        "gdb_read_backtrace",
        "gdb_set_breakpoint",
        "gdb_clear_breakpoint",
        "gdb_read_memory",
        "gdb_read_variable",
        "gdb_evaluate",
        "hardfault_capture",
        "file_read",
        "file_search",
        "file_list",
        "uart_read",
        "gpio_read",
    ]

    def __init__(self, tools: McpRegistry, llm: DeepseekClient, events: EventSink | None = None) -> None:
        self.tools = tools
        self.llm = llm
        self.events = events or EventSink()

    async def diagnose(self, evidence: dict) -> DiagnosisResult:
        self.events.emit(AgentEvent.STAGE_START, stage="debugger", evidence=evidence)
        if self.llm.config.api_key:
            return await self._diagnose_with_llm(evidence)
        return await self._diagnose_with_rules(evidence)

    async def _diagnose_with_llm(self, evidence: dict) -> DiagnosisResult:
        system = """You are DebuggerAgent for an STM32F103C8T6 board connected through J-Link/SWD.
Your job is evidence-driven diagnosis, not code generation.

General workflow:
1. First classify the failure type from the input: build failure, flash/J-Link/SWD failure, HardFault/crash, wrong runtime behavior, UART/GPIO symptom, or insufficient evidence.
2. Choose tools based on that failure type. Do not always use the same first tool.
3. For HardFault/crash with elf_path: capture PC/LR/SP/xPSR, CFSR/HFSR/MMFAR/BFAR, backtrace, and nearby disassembly before reading source.
4. For flash/J-Link/SWD failures: inspect flash logs, target voltage, Cortex-M identification, reset/read-protection symptoms, and whether hardware action is needed.
5. For wrong runtime behavior: confirm firmware is running, inspect GPIO/UART/register state, then correlate with code.
6. Use file_read/file_search/file_list when source_file or project paths are provided, and correlate live evidence to exact files/lines.
7. If the root cause is software, produce a repair plan suitable for CoderAgent. If it is hardware/tooling, state the required external action.

Return a concise diagnosis with root cause, confidence, evidence used, and next actions.
"""
        user = "Analyze this STM32 debug evidence and decide the next action."
        loop = LlmToolLoop(self.llm, self.tools, "debugger", self.events, max_steps=10)
        try:
            result = await loop.run(system, user, evidence)
        except Exception as exc:  # noqa: BLE001 - surface LLM failures as debugger data
            self.events.emit(AgentEvent.STAGE_DONE, stage="debugger", ok=False)
            return DiagnosisResult(False, f"LLM debugger failed: {exc}", evidence=evidence, error=str(exc))

        merged = {
            "input": evidence,
            "tool_results": [
                {"tool": record.name, "args": record.args, "result": record.result}
                for record in result.tool_results
            ],
        }
        ok = result.ok
        self.events.emit(AgentEvent.STAGE_DONE, stage="debugger", ok=ok)
        return DiagnosisResult(ok, result.content or result.error or "Debugger analysis completed", evidence=merged, error=result.error)

    async def _diagnose_with_rules(self, evidence: dict) -> DiagnosisResult:
        if evidence.get("elf_path"):
            captured = await self.tools.execute("hardfault_capture", evidence)
            ok = bool(captured.get("ok"))
            summary = "HardFault evidence captured" if ok else "HardFault capture failed"
            self.events.emit(AgentEvent.STAGE_DONE, stage="debugger", ok=ok)
            return DiagnosisResult(ok, summary, evidence=captured, error=captured.get("error"))
        summary = "No ELF path provided; debugger needs firmware artifact to collect live evidence"
        self.events.emit(AgentEvent.CLARIFY_ASK, question=summary)
        return DiagnosisResult(False, summary, evidence=evidence, error=summary)


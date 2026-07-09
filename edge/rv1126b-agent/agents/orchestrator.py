from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
import re
from typing import Any

from agents.coder_agent import CoderAgent, CoderResult
from agents.debugger_agent import DebuggerAgent, DiagnosisResult
from agents.deepseek_client import DeepseekClient
from agents.npu_agent import NpuAgent
from agents.verify_agent import VerifyAgent, VerifyResult
from config import AgentMode
from interaction.events import AgentEvent, EventSink
from tools.registry import McpRegistry


class Intent(str, Enum):
    CREATE_OR_EDIT = "create_or_edit"
    READ = "read"
    DEBUG = "debug"
    VERIFY = "verify"
    CLARIFY = "clarify"


@dataclass
class AgentResult:
    ok: bool
    mode: str
    goal: str
    intent: str
    summary: str
    plan: list[str] = field(default_factory=list)
    coder: CoderResult | None = None
    debugger: DiagnosisResult | None = None
    verify: VerifyResult | None = None
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


class OrchestratorAgent:
    def __init__(
        self,
        llm: DeepseekClient,
        coder: CoderAgent,
        debugger: DebuggerAgent,
        verify: VerifyAgent,
        npu: NpuAgent,
        mode: AgentMode,
        tools: McpRegistry,
        events: EventSink | None = None,
        approve_risk: bool = False,
        preflight_only: bool = False,
        skill: str | None = None,
    ) -> None:
        self.llm = llm
        self.coder = coder
        self.debugger = debugger
        self.verify = verify
        self.npu = npu
        self.mode = mode
        self.tools = tools
        self.events = events or EventSink()
        self.approve_risk = approve_risk
        self.preflight_only = preflight_only
        self.skill = skill

    async def run(self, goal: str) -> AgentResult:
        language = self._language(goal)
        self.events.emit(AgentEvent.THINKING, goal=goal, mode=self.mode.value)
        intent, plan = await self._decide_intent_and_plan(goal)
        self.events.emit(AgentEvent.PLAN_READY, plan=plan, mode=self.mode.value)

        if intent == Intent.CLARIFY:
            question = self._text(
                language,
                zh="The request is unclear. Please specify project creation, code modification, flashing, verification, or fault diagnosis.",
                en="The request is unclear. Please specify whether this is project creation, code modification, flashing/verification, or fault diagnosis.",
            )
            self.events.emit(AgentEvent.CLARIFY_ASK, question=question)
            return self._result(False, goal, intent, question, plan, error=question)

        if self.mode == AgentMode.PLAN:
            return self._result(
                True,
                goal,
                intent,
                self._text(language, zh="璁″垝宸茬敓鎴愶紝绛夊緟鐢ㄦ埛纭", en="Plan generated; waiting for user confirmation"),
                plan,
            )

        if intent == Intent.DEBUG:
            if self.mode == AgentMode.GOAL or self._wants_repair_after_debug(goal):
                return await self._run_debug_repair_loop(goal, intent, plan)
            diagnosis = await self.debugger.diagnose(self._extract_debug_context(goal))
            return self._result(diagnosis.ok, goal, intent, diagnosis.summary, plan, debugger=diagnosis)

        if intent == Intent.VERIFY:
            verify = await self.verify.verify(goal)
            return self._result(
                verify.ok,
                goal,
                intent,
                self._text(language, zh="Verification completed", en="Verification completed"),
                plan,
                verify=verify,
            )

        if intent == Intent.READ:
            return await self._run_read_request(goal, plan)

        if self.mode == AgentMode.GOAL:
            return await self._run_goal_loop(goal, intent, plan)

        coder = await self.coder.execute(goal)
        verify = await self.verify.verify(goal, {"build": coder.build} if coder.build else {})
        ok = coder.ok and verify.ok
        summary = self._text(
            language,
            zh="Project created and verified" if ok else "Coder or verify stage failed",
            en="Project created and verified" if ok else "Coder or verify stage failed",
        )
        return self._result(ok, goal, intent, summary, plan, coder=coder, verify=verify)

    async def _run_goal_loop(self, goal: str, intent: Intent, plan: list[str]) -> AgentResult:
        language = self._language(goal)
        last_coder: CoderResult | None = None
        last_debugger: DiagnosisResult | None = None
        last_verify: VerifyResult | None = None
        tool_results: list[dict[str, Any]] = []
        for iteration in range(1, 4):
            self.events.emit(AgentEvent.STAGE_START, stage="goal_iteration", iteration=iteration)
            last_coder = await self.coder.execute(goal)
            if last_coder.build:
                tool_results.append(last_coder.build)
            if not last_coder.ok:
                continue

            flash_result = None
            outputs = last_coder.build.get("outputs", {}) if last_coder.build else {}
            if outputs.get("elf") and self.approve_risk and not self.preflight_only:
                flash_result = await self.tools.execute("stm32_flash", {"elf_path": outputs["elf"]})
                tool_results.append(flash_result)
                if not flash_result.get("ok", False):
                    last_debugger = await self.debugger.diagnose(
                        {
                            "goal": goal,
                            "elf_path": outputs["elf"],
                            "flash_result": flash_result,
                            "build": last_coder.build,
                        }
                    )

            last_verify = await self.verify.verify(goal, {"build": last_coder.build})
            if last_verify.ok and (flash_result is None or flash_result.get("ok", False)):
                return self._result(
                    True,
                    goal,
                    intent,
                    self._text(language, zh=f"Goal completed in {iteration} iteration(s)", en=f"Goal completed in {iteration} iteration(s)"),
                    plan,
                    coder=last_coder,
                    debugger=last_debugger,
                    verify=last_verify,
                    tool_results=tool_results,
                )

            if not last_verify.ok:
                last_debugger = await self.debugger.diagnose(
                    {
                        "goal": goal,
                        "build": last_coder.build,
                        "verify": {
                            "ok": last_verify.ok,
                            "checks": last_verify.checks,
                            "error": last_verify.error,
                        },
                        "instruction": "Verification failed. Diagnose root cause and provide a repair plan for CoderAgent.",
                    }
                )
                goal = self._repair_task(goal, last_debugger)

        return self._result(
            False,
            goal,
            intent,
            self._text(
                language,
                zh="鐩爣寰幆宸插仠姝細3 娆¤凯浠ｅ悗浠嶆湭閫氳繃楠岃瘉",
                en="Goal loop stopped after 3 iterations without passing verification",
            ),
            plan,
            coder=last_coder,
            debugger=last_debugger,
            verify=last_verify,
            tool_results=tool_results,
            error=self._text(language, zh="max iterations reached", en="max iterations reached"),
        )

    async def _run_debug_repair_loop(self, goal: str, intent: Intent, plan: list[str]) -> AgentResult:
        language = self._language(goal)
        diagnosis = await self.debugger.diagnose(self._extract_debug_context(goal) | {"goal": goal})
        tool_results: list[dict[str, Any]] = []
        if not diagnosis.ok:
            return self._result(False, goal, intent, diagnosis.summary, plan, debugger=diagnosis, error=diagnosis.error)

        coder = await self.coder.execute(self._repair_task(goal, diagnosis))
        if coder.build:
            tool_results.append(coder.build)
        if not coder.ok:
            return self._result(
                False,
                goal,
                intent,
                self._text(language, zh="Debugger found the issue, but Coder repair/build failed", en="Debugger found the issue, but Coder repair/build failed"),
                plan,
                coder=coder,
                debugger=diagnosis,
                tool_results=tool_results,
                error=coder.error,
            )

        flash_result = None
        outputs = coder.build.get("outputs", {}) if coder.build else {}
        if outputs.get("elf") and self.approve_risk and not self.preflight_only:
            flash_result = await self.tools.execute("stm32_flash", {"elf_path": outputs["elf"]})
            tool_results.append(flash_result)
            if not flash_result.get("ok", False):
                follow_up = await self.debugger.diagnose(
                    {
                        "goal": goal,
                        "elf_path": outputs["elf"],
                        "flash_result": flash_result,
                        "build": coder.build,
                        "instruction": "Repair build succeeded but flashing failed. Diagnose J-Link/SWD/target state.",
                    }
                )
                return self._result(
                    False,
                    goal,
                    intent,
                    follow_up.summary,
                    plan,
                    coder=coder,
                    debugger=follow_up,
                    tool_results=tool_results,
                    error=follow_up.error,
                )

        verify_context = {"build": coder.build}
        if flash_result is not None:
            verify_context["flash"] = flash_result
        verify = await self.verify.verify(goal, verify_context)
        ok = verify.ok and (flash_result is None or flash_result.get("ok", False))
        return self._result(
            ok,
            goal,
            intent,
            self._text(language, zh="Diagnosis, repair, and verification completed" if ok else "Verification failed after diagnosis repair", en="Diagnosis, repair, and verification completed" if ok else "Verification failed after diagnosis repair"),
            plan,
            coder=coder,
            debugger=diagnosis,
            verify=verify,
            tool_results=tool_results,
            error=None if ok else verify.error,
        )

    def _wants_repair_after_debug(self, goal: str) -> bool:
        text = goal.lower()
        return any(
            token in text
            for token in [
                "淇",
                "瑙ｅ喅",
                "鏀瑰ソ",
                "闂幆",
                "鑷姩瀹屾垚",
                "閲嶆柊缂栬瘧",
                "閲嶆柊鐑у綍",
                "fix",
                "repair",
                "resolve",
                "end-to-end",
                "build and flash",
            ]
        )

    def _repair_task(self, goal: str, diagnosis: DiagnosisResult | None) -> str:
        if diagnosis is None:
            return goal
        evidence = json.dumps(diagnosis.evidence, ensure_ascii=False, default=str)[:16000]
        return (
            "Repair the firmware according to DebuggerAgent diagnosis, then build it.\n"
            f"Original user goal:\n{goal}\n\n"
            f"DebuggerAgent diagnosis:\n{diagnosis.summary}\n\n"
            f"DebuggerAgent evidence JSON:\n{evidence}\n\n"
            "Use project/source paths from the diagnosis evidence when present. "
            "Do not change unrelated files."
        )

    async def _run_read_request(self, goal: str, plan: list[str]) -> AgentResult:
        language = self._language(goal)
        if self._is_list_request(goal):
            requested_path = self._extract_any_path(goal) or "."
            list_result = await self.tools.execute("file_list", {"path": requested_path, "max_depth": 2})
            if not list_result.get("ok", False):
                error = str(list_result.get("error", "file_list failed"))
                summary = self._text(
                    language,
                    zh=f"Failed to list {requested_path}: {error}",
                    en=f"Failed to list {requested_path}: {error}",
                )
                return self._result(False, goal, Intent.READ, summary, plan, tool_results=[list_result], error=summary)

            entries = [str(entry) for entry in list_result.get("entries", [])]
            first = self._first_file_name(entries)
            summary = self._text(
                language,
                zh=first or f"No files found under {requested_path}.",
                en=first or f"No files found under {requested_path}.",
            )
            return self._result(True, goal, Intent.READ, summary, plan, tool_results=[list_result])

        requested_path = self._extract_source_path(goal)
        if not requested_path:
            message = self._text(
                language,
                zh="The request is unclear. Please specify the file path to read, for example src/main.c.",
                en="The request is unclear. Please specify the file path to read, for example src/main.c.",
            )
            self.events.emit(AgentEvent.CLARIFY_ASK, question=message)
            return self._result(False, goal, Intent.CLARIFY, message, plan, error=message)

        read_result = await self.tools.execute("file_read", {"path": requested_path})
        if not read_result.get("ok", False):
            resolved = await self._resolve_project_file(requested_path)
            if resolved:
                read_result = await self.tools.execute("file_read", {"path": resolved})
                requested_path = resolved

        if not read_result.get("ok", False):
            error = str(read_result.get("error", "file_read failed"))
            summary = self._text(
                language,
                zh=f"Failed to read {requested_path}: {error}",
                en=f"Failed to read {requested_path}: {error}",
            )
            return self._result(False, goal, Intent.READ, summary, plan, tool_results=[read_result], error=summary)

        content = str(read_result.get("content", ""))
        delay_ms = self._extract_delay_ms(content)
        if delay_ms is None:
            summary = self._text(
                language,
                zh=f"Read {requested_path}, but no explicit LED delay call was found.",
                en=f"Read {requested_path}, but no explicit LED delay call was found.",
            )
        else:
            summary = self._text(
                language,
                zh=f"The LED delay in {requested_path} is {delay_ms} ms.",
                en=f"The LED delay in {requested_path} is {delay_ms} ms.",
            )
        return self._result(True, goal, Intent.READ, summary, plan, tool_results=[read_result])

    async def _resolve_project_file(self, requested_path: str) -> str | None:
        listed = await self.tools.execute("file_list", {"path": ".", "max_depth": 8})
        if not listed.get("ok", False):
            return None
        suffix = requested_path.strip("/")
        entries = [str(entry) for entry in listed.get("entries", [])]
        exact = [entry for entry in entries if entry == suffix]
        if exact:
            return exact[0]
        matches = [entry for entry in entries if entry.endswith("/" + suffix)]
        if not matches:
            return None
        return sorted(matches, key=len)[0]

    def _extract_source_path(self, goal: str) -> str | None:
        match = re.search(r"[\w./-]+\.(?:c|h|cpp|hpp|cc|hh|ld|txt|md|yaml|yml|json)", goal, re.IGNORECASE)
        return match.group(0) if match else None

    def _extract_any_path(self, goal: str) -> str | None:
        match = re.search(r"(?:/[\w.-]+)+|[\w.-]+(?:/[\w.-]+)+", goal)
        return match.group(0) if match else None

    def _is_list_request(self, goal: str) -> bool:
        text = goal.lower()
        return any(token in text for token in ["鏂囦欢鍒楄〃", "鐩綍", "list files", "file list", "ls "])

    def _first_file_name(self, entries: list[str]) -> str:
        if not entries:
            return ""
        file_like = [entry for entry in entries if "." in entry.rsplit("/", 1)[-1]]
        first = sorted(file_like or entries)[0]
        return first.rsplit("/", 1)[-1]

    def _extract_delay_ms(self, content: str) -> int | None:
        for pattern in [r"\bHAL_Delay\s*\(\s*(\d+)\s*\)", r"\bdelay_ms\s*\(\s*(\d+)\s*\)", r"\bDelay\s*\(\s*(\d+)\s*\)"]:
            match = re.search(pattern, content)
            if match:
                return int(match.group(1))
        return None

    def _classify(self, goal: str) -> Intent:
        text = goal.lower()
        if not text.strip():
            return Intent.CLARIFY
        if self._is_list_request(goal):
            return Intent.READ
        if any(token in text for token in ["read", "show", "open", "inspect"]) and self._extract_source_path(goal):
            return Intent.READ
        if any(token in text for token in ["hardfault", "crash", "fault", "debug", "hang"]):
            return Intent.DEBUG
        if any(token in text for token in ["verify", "check", "confirm"]):
            return Intent.VERIFY
        if any(token in text for token in ["project", "create", "modify", "change", "repair", "flash", "build"]):
            return Intent.CODE
        return Intent.CLARIFY
    def _plan(self, goal: str, intent: Intent) -> list[str]:
        if intent == Intent.DEBUG:
            return ["Identify required hardware evidence", "Run Debugger Agent to localize root cause", "Repair only when the task requests a fix", "Build, flash, and verify after repair"]
        if intent == Intent.VERIFY:
            return ["Derive acceptance checks from the goal", "Check build, flash, and runtime evidence", "Escalate failed checks to Debugger Agent"]
        if intent == Intent.READ:
            return ["Read the requested project file", "Extract the requested value", "Summarize the answer"]
        if intent == Intent.CREATE_OR_EDIT:
            return ["Run Coder Agent to inspect context and edit code", "Build and fix compile errors", "Flash when approved", "Run Verify Agent and escalate failures"]
        return ["Ask a clarification question"]
    async def _decide_intent_and_plan(self, goal: str) -> tuple[Intent, list[str]]:
        fallback_intent = self._classify(goal)
        fallback_plan = self._plan(goal, fallback_intent)
        if not self.llm.config.api_key:
            return fallback_intent, fallback_plan

        system = """You are the OrchestratorAgent for an embedded STM32 edge agent.
Classify the user goal and create a dynamic task list. Return only compact JSON.
Allowed intents: create_or_edit, read, debug, verify, clarify.
Do not hard-code one fixed agent order. Decide the first agent from the user's actual problem:
- New firmware or code changes usually start with CoderAgent.
- HardFault, crash, J-Link/SWD, flashing failures, board not responding, or wrong runtime behavior usually start with DebuggerAgent.
- Verification-only requests start with VerifyAgent.
- File questions start with read tools.
If DebuggerAgent finds a software root cause and the user asks to fix/resolve/complete the loop, CoderAgent should repair, then build/flash/verify.
NpuAgent is a reserved placeholder for future RV1126B 3TOPS workloads. Do not plan to use it unless the user explicitly asks for NPU/AI acceleration.
Use read for file listing or file content questions.
The JSON schema is:
{"intent":"create_or_edit|read|debug|verify|clarify","plan":["step 1","step 2"],"reason":"short reason"}
"""
        try:
            response = await self.llm.chat(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": goal},
                ]
            )
            message = response["choices"][0]["message"]
            data = self._json_from_text(str(message.get("content") or ""))
            intent = Intent(str(data.get("intent", fallback_intent.value)))
            plan = [str(item) for item in data.get("plan", []) if str(item).strip()]
            return intent, plan or fallback_plan
        except Exception:  # noqa: BLE001 - orchestration falls back to deterministic rules
            return fallback_intent, fallback_plan

    def _json_from_text(self, text: str) -> dict[str, Any]:
        stripped = text.strip()
        if stripped.startswith("```"):
            stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
            stripped = re.sub(r"\s*```$", "", stripped)
        match = re.search(r"\{.*\}", stripped, re.DOTALL)
        return json.loads(match.group(0) if match else stripped)

    def _language(self, text: str) -> str:
        return "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in text) else "en"

    def _text(self, language: str, zh: str, en: str) -> str:
        return zh if language == "zh" else en

    def _extract_debug_context(self, goal: str) -> dict[str, Any]:
        context: dict[str, Any] = {}
        elf_match = re.search(r"/[^\s锛屻€傦紱;]+?\.elf", goal)
        if elf_match:
            context["elf_path"] = elf_match.group(0)
        source_match = re.search(r"/[^\s锛屻€傦紱;]+?\.(?:c|h|cpp|hpp|cc|hh)", goal, re.IGNORECASE)
        if source_match:
            context["source_file"] = source_match.group(0)
        project_match = re.search(r"(?:椤圭洰鐩綍|project(?:\s+dir(?:ectory)?)?)[:锛歖?\s*(/[^\s锛屻€傦紱;]+)", goal, re.IGNORECASE)
        if project_match:
            context["project_path"] = project_match.group(1)
        return context

    def _result(
        self,
        ok: bool,
        goal: str,
        intent: Intent,
        summary: str,
        plan: list[str],
        coder: CoderResult | None = None,
        debugger: DiagnosisResult | None = None,
        verify: VerifyResult | None = None,
        tool_results: list[dict[str, Any]] | None = None,
        error: str | None = None,
    ) -> AgentResult:
        event_type = AgentEvent.AGENT_COMPLETED if ok else AgentEvent.AGENT_ERROR
        self.events.emit(event_type, ok=ok, summary=summary, error=error)
        return AgentResult(
            ok=ok,
            mode=self.mode.value,
            goal=goal,
            intent=intent.value,
            summary=summary,
            plan=plan,
            coder=coder,
            debugger=debugger,
            verify=verify,
            tool_results=tool_results or [],
            events=[event.to_dict() for event in self.events.events],
            error=error,
        )


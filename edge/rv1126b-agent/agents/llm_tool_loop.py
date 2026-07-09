from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from agents.deepseek_client import DeepseekClient
from interaction.events import AgentEvent, EventSink
from tools.registry import McpRegistry


@dataclass
class ToolCallRecord:
    name: str
    args: dict[str, Any]
    result: dict[str, Any]


@dataclass
class LlmToolLoopResult:
    ok: bool
    content: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[ToolCallRecord] = field(default_factory=list)
    error: str | None = None


class LlmToolLoop:
    def __init__(
        self,
        llm: DeepseekClient,
        tools: McpRegistry,
        agent_name: str,
        events: EventSink | None = None,
        max_steps: int = 8,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.agent_name = agent_name
        self.events = events or EventSink()
        self.max_steps = max_steps

    async def run(self, system_prompt: str, user_prompt: str, context: dict[str, Any] | None = None) -> LlmToolLoopResult:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        if context:
            messages.append({"role": "user", "content": "Context JSON:\n" + json.dumps(context, ensure_ascii=False, indent=2)})

        tool_results: list[ToolCallRecord] = []
        available_tools = self.tools.tools_for_agent(self.agent_name)

        for step in range(1, self.max_steps + 1):
            self.events.emit(AgentEvent.THINKING, agent=self.agent_name, step=step)
            response = await self.llm.chat(messages, tools=available_tools)
            message = self._message(response)
            messages.append(message)

            calls = message.get("tool_calls") or []
            if not calls:
                content = str(message.get("content") or "")
                return LlmToolLoopResult(True, content, messages, tool_results)

            for call in calls:
                call_id = str(call.get("id") or f"call_{step}_{len(tool_results)}")
                function = call.get("function") or {}
                name = str(function.get("name") or "")
                args = self._parse_args(function.get("arguments"))
                if not name:
                    result = {"ok": False, "error": "tool call missing function.name"}
                else:
                    result = await self.tools.execute(name, args)
                tool_results.append(ToolCallRecord(name=name, args=args, result=result))
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": name,
                        "content": json.dumps(self._compact_result(result), ensure_ascii=False),
                    }
                )

        return LlmToolLoopResult(
            False,
            "",
            messages,
            tool_results,
            error=f"LLM tool loop reached max_steps={self.max_steps}",
        )

    def _message(self, response: dict[str, Any]) -> dict[str, Any]:
        choices = response.get("choices") or []
        if not choices:
            raise ValueError(f"LLM response has no choices: {response}")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise ValueError(f"LLM response choice has no message: {response}")
        return message

    def _parse_args(self, raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if raw is None or raw == "":
            return {}
        if isinstance(raw, str):
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        raise ValueError(f"tool arguments must be a JSON object: {raw!r}")

    def _compact_result(self, value: Any, limit: int = 12000) -> Any:
        text = json.dumps(value, ensure_ascii=False, default=str)
        if len(text) <= limit:
            return value
        return {"ok": bool(value.get("ok")) if isinstance(value, dict) else True, "truncated": True, "preview": text[:limit]}


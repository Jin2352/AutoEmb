from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from config import Config


@dataclass(frozen=True)
class DeepseekError(Exception):
    message: str

    def __str__(self) -> str:
        return self.message


class DeepseekClient:
    """DeepSeek chat client configured from /etc/autoemb/agent.env."""

    def __init__(self, config: Config) -> None:
        self.config = config

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = "auto",
    ) -> dict[str, Any]:
        if not self.config.api_key:
            raise DeepseekError("DEEPSEEK_API_KEY is not configured")
        payload = {
            "model": self.config.model,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice or "auto"
        return await asyncio.to_thread(self._post, payload)

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = self.config.base_url.rstrip("/") + "/v1/chat/completions"
        data = json.dumps(payload).encode()
        request = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            raise DeepseekError(f"DeepSeek API HTTP {exc.code}: {body}") from exc


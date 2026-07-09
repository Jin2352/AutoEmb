from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Protocol
from urllib import request
from uuid import uuid4


DEFAULT_DS_V4_PRO_MODEL = "ds-v4-pro"
DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"


class ModelClient(Protocol):
    provider: str

    def complete_json(self, task: str, context: dict[str, Any]) -> dict[str, Any]:
        ...


class DsV4ProHttpTransport:
    def complete(self, request_payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(
            {
                "model": request_payload["model"],
                "messages": request_payload["messages"],
                "temperature": request_payload["temperature"],
                "response_format": request_payload["response_format"],
            }
        ).encode("utf-8")
        http_request = request.Request(
            f"{request_payload['base_url'].rstrip('/')}/chat/completions",
            data=body,
            headers=request_payload["headers"] | {"Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(http_request, timeout=request_payload["timeout_seconds"]) as response:
            return json.loads(response.read().decode("utf-8"))


class DsV4ProClient:
    provider = DEFAULT_DS_V4_PRO_MODEL

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str = DEFAULT_DS_V4_PRO_MODEL,
        transport: Any | None = None,
        timeout_seconds: int = 60,
    ):
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._transport = transport or DsV4ProHttpTransport()
        self._timeout_seconds = timeout_seconds

    def complete_json(self, task: str, context: dict[str, Any]) -> dict[str, Any]:
        response = self._transport.complete(
            {
                "base_url": self._base_url,
                "model": self._model,
                "temperature": 0.2,
                "timeout_seconds": self._timeout_seconds,
                "response_format": {"type": "json_object"},
                "headers": {"Authorization": f"Bearer {self._api_key}"},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are the AutoEmb Mini PC total Agent. Use DS V4 Pro to reason "
                            "across RV1126B node evidence. RV1126B agents only execute tools and "
                            "return node-scoped facts; do not invent hardware evidence."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps({"task": task, "context": context}, ensure_ascii=False),
                    },
                ],
            }
        )
        content = response["choices"][0]["message"]["content"]
        return json.loads(content)


def create_model_client_from_env(transport: Any | None = None) -> ModelClient:
    provider = os.environ.get("AUTOEMB_MODEL_PROVIDER", "").strip().lower()
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    model = os.environ.get("AUTOEMB_MODEL_NAME", DEFAULT_DS_V4_PRO_MODEL).strip() or DEFAULT_DS_V4_PRO_MODEL
    base_url = os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL).strip() or DEFAULT_DEEPSEEK_BASE_URL
    timeout_seconds = int(os.environ.get("DEEPSEEK_TIMEOUT_SECONDS", "60"))
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is required for the Mini PC total Agent.")
    if provider not in {"", "deepseek", "ds", "ds-v4-pro"}:
        raise RuntimeError(f"Unsupported model provider: {provider}")
    return DsV4ProClient(
        api_key=api_key,
        base_url=base_url,
        model=model,
        transport=transport,
        timeout_seconds=timeout_seconds,
    )


@dataclass(frozen=True)
class ReasonedText:
    summary: str
    provider: str
    confidence: float | None = None


@dataclass(frozen=True)
class ModelInvocation:
    session_id: str
    request_id: str
    task: str
    model: str
    input_evidence_refs: list[str]
    output_summary: str
    started_at: str
    completed_at: str


class AgentReasoner:
    def __init__(self, model_client: ModelClient | None = None):
        self._model_client = model_client or create_model_client_from_env()
        self._invocations: list[ModelInvocation] = []

    @property
    def provider(self) -> str:
        return self._model_client.provider

    def list_model_invocations(self, session_id: str | None = None) -> list[dict[str, Any]]:
        return [
            asdict(invocation)
            for invocation in self._invocations
            if session_id is None or invocation.session_id == session_id
        ]

    def clear_model_invocations(self, session_id: str) -> None:
        self._invocations = [
            invocation
            for invocation in self._invocations
            if invocation.session_id != session_id
        ]

    def create_diagnosis_plan(
        self,
        problem: str,
        node_tasks: dict[str, str],
        session_id: str = "",
    ) -> ReasonedText:
        output = self._complete_json(
            "diagnosis_plan",
            {
                "problem": problem,
                "node_tasks": node_tasks,
                "boundary": "Mini PC creates cross-node plan; RV1126B only executes assigned tasks.",
            },
            session_id=session_id,
            input_evidence_refs=[],
        )
        return ReasonedText(summary=str(output["summary"]), provider=self.provider)

    def analyze_root_cause(
        self,
        problem: str,
        evidence_reports: list[Any],
        baseline_root_cause: Any,
        session_id: str = "",
    ) -> ReasonedText:
        input_evidence_refs = [
            str(item.item_id)
            for report in evidence_reports
            for item in report.items
        ]
        output = self._complete_json(
            "root_cause",
            {
                "problem": problem,
                "evidence_reports": [asdict(report) for report in evidence_reports],
                "baseline_root_cause": asdict(baseline_root_cause),
                "boundary": "Do not produce a root cause before both A and B evidence reports are available.",
            },
            session_id=session_id,
            input_evidence_refs=input_evidence_refs,
        )
        confidence = output.get("confidence", baseline_root_cause.confidence)
        return ReasonedText(summary=str(output["summary"]), provider=self.provider, confidence=float(confidence))

    def create_fix_plan(
        self,
        problem: str,
        root_cause: Any,
        baseline_fix_plan: Any,
        session_id: str = "",
    ) -> ReasonedText:
        output = self._complete_json(
            "fix_plan",
            {
                "problem": problem,
                "root_cause": asdict(root_cause),
                "baseline_fix_plan": asdict(baseline_fix_plan),
                "boundary": "Generate the smallest safe fix and keep high-risk operations behind approval.",
            },
            session_id=session_id,
            input_evidence_refs=[str(item) for item in root_cause.evidence_refs],
        )
        return ReasonedText(summary=str(output["summary"]), provider=self.provider)

    def _complete_json(
        self,
        task: str,
        context: dict[str, Any],
        session_id: str,
        input_evidence_refs: list[str],
    ) -> dict[str, Any]:
        started_at = _utc_now()
        output = self._model_client.complete_json(task, context)
        completed_at = _utc_now()
        self._invocations.append(
            ModelInvocation(
                session_id=session_id,
                request_id=f"req_model_{uuid4().hex[:12]}",
                task=task,
                model=self.provider,
                input_evidence_refs=list(input_evidence_refs),
                output_summary=str(output.get("summary", "")),
                started_at=started_at,
                completed_at=completed_at,
            )
        )
        return output


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


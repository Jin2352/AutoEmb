from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class TimelineEvent:
    event: str
    session_id: str
    message: str
    edge_node_id: str | None = None
    severity: str = "info"
    payload: dict[str, Any] = field(default_factory=dict)
    occurred_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class Transfer:
    direction: str
    message_type: str
    session_id: str
    edge_node_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    message_id: str = ""
    correlation_id: str = ""
    occurred_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class EvidenceItem:
    item_id: str
    kind: str
    title: str
    value: str
    source: str
    confidence: float
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EvidenceReport:
    report_id: str
    task_id: str
    session_id: str
    edge_node_id: str
    target_device_id: str
    summary: str
    items: list[EvidenceItem]
    conclusion_scope: str = "node_only"


@dataclass(frozen=True)
class RootCauseAnalysis:
    root_cause_id: str
    session_id: str
    summary: str
    fault_location: dict[str, str]
    evidence_refs: list[str]
    confidence: float


@dataclass(frozen=True)
class FilePatch:
    path: str
    before: str
    after: str
    intent: str


@dataclass(frozen=True)
class FixPlan:
    fix_plan_id: str
    session_id: str
    target_edge_node_id: str
    target_device_id: str
    summary: str
    patches: list[FilePatch]
    verification_steps: list[str]
    requires_approval: bool = True


@dataclass(frozen=True)
class FixResult:
    fix_plan_id: str
    session_id: str
    edge_node_id: str
    success: bool
    changed_files: list[str]
    diff: str
    build_log: str
    flash_log: str
    error: str = ""


@dataclass(frozen=True)
class VerificationResult:
    verification_task_id: str
    session_id: str
    success: bool
    summary: str
    node_results: dict[str, bool]
    items: list[EvidenceItem]


@dataclass(frozen=True)
class PreApprovalSessionResult:
    session_id: str
    events: list[TimelineEvent]
    transfers: list[Transfer]
    evidence_reports: list[EvidenceReport]
    root_cause: RootCauseAnalysis
    fix_plan: FixPlan


@dataclass(frozen=True)
class SessionExecutionResult(PreApprovalSessionResult):
    fix_result: FixResult
    verification: VerificationResult


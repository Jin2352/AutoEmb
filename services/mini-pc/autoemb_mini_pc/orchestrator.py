from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any, Protocol

from .edge_stream import InProcessEdgeStreamCenter
from .model_runtime import AgentReasoner
from .models import (
    SessionExecutionResult,
    EvidenceItem,
    EvidenceReport,
    FilePatch,
    FixPlan,
    FixResult,
    PreApprovalSessionResult,
    RootCauseAnalysis,
    TimelineEvent,
    Transfer,
    VerificationResult,
)


class EdgeNode(Protocol):
    edge_node_id: str
    role: str
    target_device_id: str
    filter_std_id: str
    sent_std_id: str

    def diagnose(self, session_id: str, task_id: str) -> EvidenceReport:
        ...

    def apply_fix(self, fix_plan: FixPlan) -> FixResult:
        ...

    def verify_against_sender(
        self,
        session_id: str,
        verification_task_id: str,
        sender_std_id: str,
    ) -> tuple[bool, EvidenceItem]:
        ...


class MiniPcOrchestrator:
    def __init__(self, reasoner: AgentReasoner | None = None):
        self._reasoner = reasoner or AgentReasoner()

    def list_model_invocations(self, session_id: str) -> list[dict[str, Any]]:
        return self._reasoner.list_model_invocations(session_id)

    def clear_model_invocations(self, session_id: str) -> None:
        self._reasoner.clear_model_invocations(session_id)

    def prepare_diagnostic_session(
        self,
        problem: str,
        edge_nodes: list[EdgeNode],
        session_id: str = "ds_20260708_000001",
    ) -> PreApprovalSessionResult:
        events: list[TimelineEvent] = []
        transfers: list[Transfer] = []
        transfer_seq = 0

        def transfer(direction: str, message_type: str, edge_node_id: str | None = None, **payload):
            nonlocal transfer_seq
            transfer_seq = self._append_transfer(
                transfers, transfer_seq, session_id, direction, message_type, edge_node_id, payload
            )

        def event(name: str, message: str, edge_node_id: str | None = None, **payload):
            events.append(TimelineEvent(name, session_id, message, edge_node_id, payload=payload))

        transfer("Browser -> Mini PC", "POST /api/distributed-sessions", problem=problem)
        event("distributed_session_created", "Distributed session created.")
        transfer("Mini PC -> Browser", "WS distributed_session_created")
        event("user_message_received", problem)
        transfer("Mini PC -> Browser", "WS user_message_received")

        node_tasks = self._create_node_tasks(edge_nodes)
        diagnosis_plan = self._reasoner.create_diagnosis_plan(problem, node_tasks, session_id=session_id)
        event(
            "plan_created",
            diagnosis_plan.summary,
            node_task_ids=list(node_tasks.values()),
            model_provider=diagnosis_plan.provider,
        )
        transfer("Mini PC -> Browser", "WS plan_created")

        evidence_reports: list[EvidenceReport] = []
        for node in edge_nodes:
            task_id = node_tasks[node.edge_node_id]
            event("node_task_dispatched", f"{node.edge_node_id} diagnosis task dispatched.", node.edge_node_id, task_id=task_id)
            transfer("Mini PC -> RV", "NodeTask", node.edge_node_id, task_id=task_id, role=node.role)
            event("node_task_running", f"{node.edge_node_id} is collecting local evidence.", node.edge_node_id, task_id=task_id)
            transfer("RV -> Mini PC", "TaskStatusUpdate", node.edge_node_id, task_id=task_id, status="running")
            event("tool_call_completed", f"{node.edge_node_id} local tool results received.", node.edge_node_id, task_id=task_id)
            transfer("RV -> Mini PC", "ToolResult", node.edge_node_id, task_id=task_id)

            report = node.diagnose(session_id, task_id)
            evidence_reports.append(report)
            event("evidence_report_received", report.summary, node.edge_node_id, report_id=report.report_id)
            transfer("RV -> Mini PC", "EvidenceReport", node.edge_node_id, report_id=report.report_id)
            transfer("Mini PC -> Browser", "WS evidence_report_received", node.edge_node_id, report_id=report.report_id)

        root_cause = self._analyze_root_cause(session_id, evidence_reports)
        root_reasoning_provider = "rule:insufficient_evidence"
        if not self._is_insufficient_evidence(root_cause):
            root_reasoning = self._reasoner.analyze_root_cause(
                problem,
                evidence_reports,
                root_cause,
                session_id=session_id,
            )
            root_cause = replace(
                root_cause,
                summary=root_reasoning.summary,
                confidence=root_reasoning.confidence or root_cause.confidence,
            )
            root_reasoning_provider = root_reasoning.provider
        event("root_cause_analyzing", "Comparing A/B evidence.")
        event(
            "root_cause_created",
            root_cause.summary,
            payload_fault_location=root_cause.fault_location,
            evidence_refs=root_cause.evidence_refs,
            confidence=root_cause.confidence,
            model_provider=root_reasoning_provider,
        )
        transfer("Mini PC -> Browser", "WS root_cause_created", payload=root_cause.summary)

        fix_plan = self._create_fix_plan(session_id, root_cause)
        fix_reasoning_provider = "rule:insufficient_evidence"
        if fix_plan.requires_approval:
            fix_reasoning = self._reasoner.create_fix_plan(problem, root_cause, fix_plan, session_id=session_id)
            fix_plan = replace(fix_plan, summary=fix_reasoning.summary)
            fix_reasoning_provider = fix_reasoning.provider
        event(
            "fix_plan_created",
            fix_plan.summary,
            target_edge_node_id=fix_plan.target_edge_node_id,
            model_provider=fix_reasoning_provider,
        )
        transfer("Mini PC -> Browser", "WS fix_plan_created", payload=fix_plan.summary)
        if fix_plan.requires_approval:
            event("approval_required", "Fix and flash require user approval.", approval_id="approval_flash_b_0001")
            transfer("Mini PC -> Browser", "WS approval_required", approval_id="approval_flash_b_0001")

        return PreApprovalSessionResult(
            session_id=session_id,
            events=events,
            transfers=transfers,
            evidence_reports=evidence_reports,
            root_cause=root_cause,
            fix_plan=fix_plan,
        )

    def prepare_diagnostic_session_via_edge_stream(
        self,
        problem: str,
        edge_agents: list[Any],
        edge_stream: InProcessEdgeStreamCenter,
        session_id: str = "ds_20260708_000001",
    ) -> PreApprovalSessionResult:
        events: list[TimelineEvent] = []
        transfers: list[Transfer] = []
        transfer_seq = 0

        def transfer(direction: str, message_type: str, edge_node_id: str | None = None, **payload):
            nonlocal transfer_seq
            transfer_seq = self._append_transfer(
                transfers, transfer_seq, session_id, direction, message_type, edge_node_id, payload
            )

        def event(name: str, message: str, edge_node_id: str | None = None, **payload):
            events.append(TimelineEvent(name, session_id, message, edge_node_id, payload=payload))

        transfer("Browser -> Mini PC", "POST /api/distributed-sessions", problem=problem)
        event("distributed_session_created", "Distributed session created.")
        event("user_message_received", problem)

        node_tasks = self._create_stream_node_tasks(session_id, edge_agents)
        diagnosis_plan = self._reasoner.create_diagnosis_plan(
            problem,
            {str(task["edge_node_id"]): str(task["task_id"]) for task in node_tasks},
            session_id=session_id,
        )
        event(
            "plan_created",
            diagnosis_plan.summary,
            node_task_ids=list(node_tasks),
            model_provider=diagnosis_plan.provider,
        )
        transfer("Mini PC -> Browser", "WS plan_created")

        evidence_reports: list[EvidenceReport] = []
        for agent, task in zip(edge_agents, node_tasks, strict=True):
            registration = edge_stream.register_edge(agent.registration_payload())
            transfer("RV -> Mini PC", "EdgeRegistration", agent.edge_node_id, accepted=registration["accepted"])

            event("node_task_dispatched", f"{agent.edge_node_id} diagnosis task dispatched.", agent.edge_node_id, task_id=task["task_id"])
            result = edge_stream.dispatch_node_task(agent=agent, task=task)
            transfer(
                "Mini PC -> RV",
                "CenterMessage.node_task",
                agent.edge_node_id,
                message_id=result["center_message"]["meta"]["message_id"],
                task_id=task["task_id"],
            )

            for edge_message in result["edge_messages"]:
                body_type = edge_message["body_type"]
                if body_type == "task_status":
                    event("node_task_running", edge_message["body"]["message"], agent.edge_node_id, task_id=task["task_id"])
                    transfer(
                        "RV -> Mini PC",
                        "EdgeMessage.task_status",
                        agent.edge_node_id,
                        message_id=edge_message["meta"]["message_id"],
                        status=edge_message["body"]["status"],
                    )
                elif body_type == "evidence_report":
                    report = self._evidence_report_from_stream(edge_message["body"])
                    evidence_reports.append(report)
                    event("evidence_report_received", report.summary, agent.edge_node_id, report_id=report.report_id)
                    transfer(
                        "RV -> Mini PC",
                        "EdgeMessage.evidence_report",
                        agent.edge_node_id,
                        message_id=edge_message["meta"]["message_id"],
                        report_id=report.report_id,
                    )

        root_cause = self._analyze_root_cause(session_id, evidence_reports)
        root_reasoning_provider = "rule:insufficient_evidence"
        if not self._is_insufficient_evidence(root_cause):
            root_reasoning = self._reasoner.analyze_root_cause(
                problem,
                evidence_reports,
                root_cause,
                session_id=session_id,
            )
            root_cause = replace(
                root_cause,
                summary=root_reasoning.summary,
                confidence=root_reasoning.confidence or root_cause.confidence,
            )
            root_reasoning_provider = root_reasoning.provider
        event("root_cause_analyzing", "Comparing A/B evidence.")
        event(
            "root_cause_created",
            root_cause.summary,
            payload_fault_location=root_cause.fault_location,
            evidence_refs=root_cause.evidence_refs,
            confidence=root_cause.confidence,
            model_provider=root_reasoning_provider,
        )
        transfer("Mini PC -> Browser", "WS root_cause_created", payload=root_cause.summary)

        fix_plan = self._create_fix_plan(session_id, root_cause)
        fix_reasoning_provider = "rule:insufficient_evidence"
        if fix_plan.requires_approval:
            fix_reasoning = self._reasoner.create_fix_plan(problem, root_cause, fix_plan, session_id=session_id)
            fix_plan = replace(fix_plan, summary=fix_reasoning.summary)
            fix_reasoning_provider = fix_reasoning.provider
        event(
            "fix_plan_created",
            fix_plan.summary,
            target_edge_node_id=fix_plan.target_edge_node_id,
            model_provider=fix_reasoning_provider,
        )
        transfer("Mini PC -> Browser", "WS fix_plan_created", payload=fix_plan.summary)
        if fix_plan.requires_approval:
            event("approval_required", "Fix and flash require user approval.", approval_id="approval_flash_b_0001")
            transfer("Mini PC -> Browser", "WS approval_required", approval_id="approval_flash_b_0001")

        return PreApprovalSessionResult(
            session_id=session_id,
            events=events,
            transfers=transfers,
            evidence_reports=evidence_reports,
            root_cause=root_cause,
            fix_plan=fix_plan,
        )

    def prepare_diagnostic_session_via_edge_runtime(
        self,
        problem: str,
        edge_stream_clients: list[Any],
        edge_stream: InProcessEdgeStreamCenter,
        session_id: str = "ds_20260708_000001",
    ) -> PreApprovalSessionResult:
        events: list[TimelineEvent] = []
        transfers: list[Transfer] = []
        transfer_seq = 0

        def transfer(direction: str, message_type: str, edge_node_id: str | None = None, **payload):
            nonlocal transfer_seq
            transfer_seq = self._append_transfer(
                transfers, transfer_seq, session_id, direction, message_type, edge_node_id, payload
            )

        def event(name: str, message: str, edge_node_id: str | None = None, **payload):
            events.append(TimelineEvent(name, session_id, message, edge_node_id, payload=payload))

        edge_agents = [client.agent for client in edge_stream_clients]
        transfer("Browser -> Mini PC", "POST /api/distributed-sessions", problem=problem)
        event("distributed_session_created", "Distributed session created.")
        event("user_message_received", problem)

        node_tasks = self._create_stream_node_tasks(session_id, edge_agents)
        diagnosis_plan = self._reasoner.create_diagnosis_plan(
            problem,
            {str(task["edge_node_id"]): str(task["task_id"]) for task in node_tasks},
            session_id=session_id,
        )
        event(
            "plan_created",
            diagnosis_plan.summary,
            node_task_ids=list(node_tasks),
            model_provider=diagnosis_plan.provider,
        )
        transfer("Mini PC -> Browser", "WS plan_created")

        evidence_reports: list[EvidenceReport] = []
        for client, task in zip(edge_stream_clients, node_tasks, strict=True):
            agent = client.agent
            event("node_task_dispatched", f"{agent.edge_node_id} diagnosis task dispatched.", agent.edge_node_id, task_id=task["task_id"])
            center_message = edge_stream.enqueue_center_message(
                session_id=session_id,
                edge_node_id=agent.edge_node_id,
                correlation_id=str(task["task_id"]),
                body_type="node_task",
                body=task,
            )
            transfer(
                "Mini PC -> RV",
                "CenterMessage.node_task",
                agent.edge_node_id,
                message_id=center_message["meta"]["message_id"],
                task_id=task["task_id"],
            )

            before_count = len(edge_stream.edge_messages())
            client.process_available_center_messages()
            for edge_message in edge_stream.edge_messages()[before_count:]:
                body_type = edge_message["body_type"]
                if body_type == "task_status":
                    event("node_task_running", edge_message["body"]["message"], agent.edge_node_id, task_id=task["task_id"])
                    transfer(
                        "RV -> Mini PC",
                        "EdgeMessage.task_status",
                        agent.edge_node_id,
                        message_id=edge_message["meta"]["message_id"],
                        status=edge_message["body"]["status"],
                    )
                elif body_type == "evidence_report":
                    report = self._evidence_report_from_stream(edge_message["body"])
                    evidence_reports.append(report)
                    event("evidence_report_received", report.summary, agent.edge_node_id, report_id=report.report_id)
                    transfer(
                        "RV -> Mini PC",
                        "EdgeMessage.evidence_report",
                        agent.edge_node_id,
                        message_id=edge_message["meta"]["message_id"],
                        report_id=report.report_id,
                    )

        root_cause = self._analyze_root_cause(session_id, evidence_reports)
        root_reasoning_provider = "rule:insufficient_evidence"
        if not self._is_insufficient_evidence(root_cause):
            root_reasoning = self._reasoner.analyze_root_cause(
                problem,
                evidence_reports,
                root_cause,
                session_id=session_id,
            )
            root_cause = replace(
                root_cause,
                summary=root_reasoning.summary,
                confidence=root_reasoning.confidence or root_cause.confidence,
            )
            root_reasoning_provider = root_reasoning.provider
        event("root_cause_analyzing", "Comparing A/B evidence.")
        event(
            "root_cause_created",
            root_cause.summary,
            payload_fault_location=root_cause.fault_location,
            evidence_refs=root_cause.evidence_refs,
            confidence=root_cause.confidence,
            model_provider=root_reasoning_provider,
        )
        transfer("Mini PC -> Browser", "WS root_cause_created", payload=root_cause.summary)

        fix_plan = self._create_fix_plan(session_id, root_cause)
        fix_reasoning_provider = "rule:insufficient_evidence"
        if fix_plan.requires_approval:
            fix_reasoning = self._reasoner.create_fix_plan(problem, root_cause, fix_plan, session_id=session_id)
            fix_plan = replace(fix_plan, summary=fix_reasoning.summary)
            fix_reasoning_provider = fix_reasoning.provider
        event(
            "fix_plan_created",
            fix_plan.summary,
            target_edge_node_id=fix_plan.target_edge_node_id,
            model_provider=fix_reasoning_provider,
        )
        transfer("Mini PC -> Browser", "WS fix_plan_created", payload=fix_plan.summary)
        if fix_plan.requires_approval:
            event("approval_required", "Fix and flash require user approval.", approval_id="approval_flash_b_0001")
            transfer("Mini PC -> Browser", "WS approval_required", approval_id="approval_flash_b_0001")

        return PreApprovalSessionResult(
            session_id=session_id,
            events=events,
            transfers=transfers,
            evidence_reports=evidence_reports,
            root_cause=root_cause,
            fix_plan=fix_plan,
        )

    def run_diagnostic_session(
        self,
        problem: str,
        edge_nodes: list[EdgeNode],
        auto_approve: bool = False,
        session_id: str = "ds_20260708_000001",
    ) -> SessionExecutionResult:
        prepared = self.prepare_diagnostic_session(problem, edge_nodes, session_id=session_id)

        if not auto_approve:
            raise PermissionError("approval_required")

        session_id = prepared.session_id
        events = list(prepared.events)
        transfers = list(prepared.transfers)
        fix_plan = prepared.fix_plan
        transfer_seq = len(transfers)

        def transfer(direction: str, message_type: str, edge_node_id: str | None = None, **payload):
            nonlocal transfer_seq
            transfer_seq = self._append_transfer(
                transfers, transfer_seq, session_id, direction, message_type, edge_node_id, payload
            )

        def event(name: str, message: str, edge_node_id: str | None = None, **payload):
            events.append(TimelineEvent(name, session_id, message, edge_node_id, payload=payload))

        transfer("Browser -> Mini PC", "POST /agent/confirm", approval_id="approval_flash_b_0001", approved=True)
        event("approval_resolved", "User approved receiver fix and flash.", approval_id="approval_flash_b_0001")
        transfer("Mini PC -> Browser", "WS approval_resolved", approval_id="approval_flash_b_0001")

        target_node = self._find_node(edge_nodes, fix_plan.target_edge_node_id)
        event("fix_task_dispatched", "Minimal fix dispatched to receiver node.", target_node.edge_node_id)
        transfer("Mini PC -> RV", "FixPlan", target_node.edge_node_id, fix_plan_id=fix_plan.fix_plan_id)
        event("fix_task_running", "Receiver node is patching, building, and flashing.", target_node.edge_node_id)
        fix_result = target_node.apply_fix(fix_plan)
        event("fix_result_received", "Receiver fix, build, and flash result received.", target_node.edge_node_id)
        transfer("RV -> Mini PC", "FixResult", target_node.edge_node_id, fix_plan_id=fix_plan.fix_plan_id)

        verification_task_id = "vt_0001"
        event("verification_task_dispatched", "A/B verification task dispatched.", verification_task_id=verification_task_id)
        for node in edge_nodes:
            transfer("Mini PC -> RV", "VerificationTask", node.edge_node_id, verification_task_id=verification_task_id)

        sender_std_id = self._find_sender(edge_nodes).sent_std_id
        verification = self._verify(session_id, verification_task_id, edge_nodes, sender_std_id)
        for node_id, success in verification.node_results.items():
            event(
                "verification_result_received",
                "Node verification passed." if success else "Node verification failed.",
                node_id,
                verification_task_id=verification_task_id,
            )
            transfer("RV -> Mini PC", "VerificationResult", node_id, success=success)

        event("distributed_session_completed", verification.summary)
        transfer("Mini PC -> Browser", "WS distributed_session_completed", success=verification.success)

        return SessionExecutionResult(
            session_id=session_id,
            events=events,
            transfers=transfers,
            evidence_reports=prepared.evidence_reports,
            root_cause=prepared.root_cause,
            fix_plan=fix_plan,
            fix_result=fix_result,
            verification=verification,
        )

    def complete_diagnostic_session_via_edge_stream(
        self,
        prepared: PreApprovalSessionResult,
        edge_agents: list[Any],
        edge_stream: InProcessEdgeStreamCenter,
    ) -> SessionExecutionResult:
        session_id = prepared.session_id
        events = list(prepared.events)
        transfers = list(prepared.transfers)
        fix_plan = prepared.fix_plan
        transfer_seq = len(transfers)

        def transfer(direction: str, message_type: str, edge_node_id: str | None = None, **payload):
            nonlocal transfer_seq
            transfer_seq = self._append_transfer(
                transfers, transfer_seq, session_id, direction, message_type, edge_node_id, payload
            )

        def event(name: str, message: str, edge_node_id: str | None = None, **payload):
            events.append(TimelineEvent(name, session_id, message, edge_node_id, payload=payload))

        transfer("Browser -> Mini PC", "POST /agent/confirm", approval_id="approval_flash_b_0001", approved=True)
        event("approval_resolved", "User approved receiver fix and flash.", approval_id="approval_flash_b_0001")
        transfer("Mini PC -> Browser", "WS approval_resolved", approval_id="approval_flash_b_0001")

        target_agent = self._find_agent(edge_agents, fix_plan.target_edge_node_id)
        event("fix_task_dispatched", "Minimal fix dispatched to receiver node.", target_agent.edge_node_id)
        fix_dispatch = edge_stream.dispatch_fix_plan(target_agent, asdict(fix_plan))
        transfer(
            "Mini PC -> RV",
            "CenterMessage.fix_plan",
            target_agent.edge_node_id,
            message_id=fix_dispatch["center_message"]["meta"]["message_id"],
            fix_plan_id=fix_plan.fix_plan_id,
        )

        fix_result = self._fix_result_from_stream(fix_dispatch["edge_messages"][-1]["body"])
        event("fix_task_running", "Receiver node is patching, building, and flashing.", target_agent.edge_node_id)
        event("fix_result_received", "Receiver fix, build, and flash result received.", target_agent.edge_node_id)
        transfer(
            "RV -> Mini PC",
            "EdgeMessage.fix_result",
            target_agent.edge_node_id,
            message_id=fix_dispatch["edge_messages"][-1]["meta"]["message_id"],
            fix_plan_id=fix_plan.fix_plan_id,
        )

        verification_task = {
            "verification_task_id": "vt_0001",
            "session_id": session_id,
            "edge_node_ids": [agent.edge_node_id for agent in edge_agents],
            "steps": fix_plan.verification_steps,
        }
        event("verification_task_dispatched", "A/B verification task dispatched.", verification_task_id="vt_0001")

        verification_items: list[EvidenceItem] = []
        node_results: dict[str, bool] = {}
        for agent in edge_agents:
            verification_dispatch = edge_stream.dispatch_verification_task(agent, verification_task)
            transfer(
                "Mini PC -> RV",
                "CenterMessage.verification_task",
                agent.edge_node_id,
                message_id=verification_dispatch["center_message"]["meta"]["message_id"],
                verification_task_id="vt_0001",
            )
            result_body = verification_dispatch["edge_messages"][-1]["body"]
            verification_result = self._verification_result_from_stream(result_body)
            node_results[agent.edge_node_id] = verification_result.success
            verification_items.extend(verification_result.items)
            event(
                "verification_result_received",
                "Node verification passed." if verification_result.success else "Node verification failed.",
                agent.edge_node_id,
                verification_task_id="vt_0001",
            )
            transfer(
                "RV -> Mini PC",
                "EdgeMessage.verification_result",
                agent.edge_node_id,
                message_id=verification_dispatch["edge_messages"][-1]["meta"]["message_id"],
                success=verification_result.success,
            )

        verification_success = all(node_results.values())
        verification = VerificationResult(
            verification_task_id="vt_0001",
            session_id=session_id,
            success=verification_success,
            summary="A -> CAN -> B communication recovered; receiver LED is on." if verification_success else "Verification failed.",
            node_results=node_results,
            items=verification_items,
        )
        event("distributed_session_completed", verification.summary)
        transfer("Mini PC -> Browser", "WS distributed_session_completed", success=verification.success)

        return SessionExecutionResult(
            session_id=session_id,
            events=events,
            transfers=transfers,
            evidence_reports=prepared.evidence_reports,
            root_cause=prepared.root_cause,
            fix_plan=fix_plan,
            fix_result=fix_result,
            verification=verification,
        )

    def complete_diagnostic_session_via_edge_runtime(
        self,
        prepared: PreApprovalSessionResult,
        edge_stream_clients: list[Any],
        edge_stream: InProcessEdgeStreamCenter,
    ) -> SessionExecutionResult:
        session_id = prepared.session_id
        events = list(prepared.events)
        transfers = list(prepared.transfers)
        fix_plan = prepared.fix_plan
        transfer_seq = len(transfers)

        def transfer(direction: str, message_type: str, edge_node_id: str | None = None, **payload):
            nonlocal transfer_seq
            transfer_seq = self._append_transfer(
                transfers, transfer_seq, session_id, direction, message_type, edge_node_id, payload
            )

        def event(name: str, message: str, edge_node_id: str | None = None, **payload):
            events.append(TimelineEvent(name, session_id, message, edge_node_id, payload=payload))

        transfer("Browser -> Mini PC", "POST /agent/confirm", approval_id="approval_flash_b_0001", approved=True)
        event("approval_resolved", "User approved receiver fix and flash.", approval_id="approval_flash_b_0001")
        transfer("Mini PC -> Browser", "WS approval_resolved", approval_id="approval_flash_b_0001")

        target_client = self._find_client(edge_stream_clients, fix_plan.target_edge_node_id)
        event("fix_task_dispatched", "Minimal fix dispatched to receiver node.", target_client.agent.edge_node_id)
        fix_center_message = edge_stream.enqueue_center_message(
            session_id=session_id,
            edge_node_id=target_client.agent.edge_node_id,
            correlation_id=fix_plan.fix_plan_id,
            body_type="fix_plan",
            body=asdict(fix_plan),
        )
        transfer(
            "Mini PC -> RV",
            "CenterMessage.fix_plan",
            target_client.agent.edge_node_id,
            message_id=fix_center_message["meta"]["message_id"],
            fix_plan_id=fix_plan.fix_plan_id,
        )

        before_count = len(edge_stream.edge_messages())
        target_client.process_available_center_messages()
        fix_messages = edge_stream.edge_messages()[before_count:]
        fix_result_message = self._require_edge_body_type(fix_messages, "fix_result")
        fix_result = self._fix_result_from_stream(fix_result_message["body"])
        event("fix_task_running", "Receiver node is patching, building, and flashing.", target_client.agent.edge_node_id)
        event("fix_result_received", "Receiver fix, build, and flash result received.", target_client.agent.edge_node_id)
        transfer(
            "RV -> Mini PC",
            "EdgeMessage.fix_result",
            target_client.agent.edge_node_id,
            message_id=fix_result_message["meta"]["message_id"],
            fix_plan_id=fix_plan.fix_plan_id,
        )

        verification_task = {
            "verification_task_id": "vt_0001",
            "session_id": session_id,
            "edge_node_ids": [client.agent.edge_node_id for client in edge_stream_clients],
            "steps": fix_plan.verification_steps,
        }
        event("verification_task_dispatched", "A/B verification task dispatched.", verification_task_id="vt_0001")

        verification_items: list[EvidenceItem] = []
        node_results: dict[str, bool] = {}
        for client in edge_stream_clients:
            verification_center_message = edge_stream.enqueue_center_message(
                session_id=session_id,
                edge_node_id=client.agent.edge_node_id,
                correlation_id="vt_0001",
                body_type="verification_task",
                body=verification_task,
            )
            transfer(
                "Mini PC -> RV",
                "CenterMessage.verification_task",
                client.agent.edge_node_id,
                message_id=verification_center_message["meta"]["message_id"],
                verification_task_id="vt_0001",
            )
            before_count = len(edge_stream.edge_messages())
            client.process_available_center_messages()
            verification_messages = edge_stream.edge_messages()[before_count:]
            result_message = self._require_edge_body_type(verification_messages, "verification_result")
            verification_result = self._verification_result_from_stream(result_message["body"])
            node_results[client.agent.edge_node_id] = verification_result.success
            verification_items.extend(verification_result.items)
            event(
                "verification_result_received",
                "Node verification passed." if verification_result.success else "Node verification failed.",
                client.agent.edge_node_id,
                verification_task_id="vt_0001",
            )
            transfer(
                "RV -> Mini PC",
                "EdgeMessage.verification_result",
                client.agent.edge_node_id,
                message_id=result_message["meta"]["message_id"],
                success=verification_result.success,
            )

        verification_success = all(node_results.values())
        verification = VerificationResult(
            verification_task_id="vt_0001",
            session_id=session_id,
            success=verification_success,
            summary="A -> CAN -> B communication recovered; receiver LED is on." if verification_success else "Verification failed.",
            node_results=node_results,
            items=verification_items,
        )
        event("distributed_session_completed", verification.summary)
        transfer("Mini PC -> Browser", "WS distributed_session_completed", success=verification.success)

        return SessionExecutionResult(
            session_id=session_id,
            events=events,
            transfers=transfers,
            evidence_reports=prepared.evidence_reports,
            root_cause=prepared.root_cause,
            fix_plan=fix_plan,
            fix_result=fix_result,
            verification=verification,
        )

    def _create_node_tasks(self, edge_nodes: list[EdgeNode]) -> dict[str, str]:
        return {
            node.edge_node_id: ("nt_a_0001" if node.role == "sender" else "nt_b_0001")
            for node in edge_nodes
        }

    def _append_transfer(
        self,
        transfers: list[Transfer],
        current_seq: int,
        session_id: str,
        direction: str,
        message_type: str,
        edge_node_id: str | None,
        payload: dict[str, Any],
    ) -> int:
        next_seq = current_seq + 1
        message_id = str(payload.get("message_id") or f"msg_transfer_{next_seq:06d}")
        correlation_id = str(
            payload.get("correlation_id")
            or payload.get("task_id")
            or payload.get("fix_plan_id")
            or payload.get("verification_task_id")
            or session_id
        )
        transfers.append(
            Transfer(
                direction=direction,
                message_type=message_type,
                session_id=session_id,
                edge_node_id=edge_node_id,
                payload=dict(payload),
                message_id=message_id,
                correlation_id=correlation_id,
            )
        )
        return next_seq

    def _create_stream_node_tasks(self, session_id: str, edge_agents: list[Any]) -> list[dict[str, Any]]:
        tasks: list[dict[str, Any]] = []
        for agent in edge_agents:
            is_sender = agent.target_device_id == "stm32a_button_can_tx"
            task_id = "nt_a_0001" if is_sender else "nt_b_0001"
            tasks.append(
                {
                    "task_id": task_id,
                    "session_id": session_id,
                    "edge_node_id": agent.edge_node_id,
                    "target_device_id": agent.target_device_id,
                    "role": "sender" if is_sender else "receiver",
                    "task_type": "diagnose_can_sender" if is_sender else "diagnose_can_receiver_led",
                    "checklist": [],
                    "required_tools": ["source.read_file", "uart.snapshot", "gdb.read_registers"],
                }
            )
        return tasks

    def _evidence_report_from_stream(self, payload: dict[str, Any]) -> EvidenceReport:
        return EvidenceReport(
            report_id=str(payload["report_id"]),
            task_id=str(payload["task_id"]),
            session_id=str(payload["session_id"]),
            edge_node_id=str(payload["edge_node_id"]),
            target_device_id=str(payload["target_device_id"]),
            summary=str(payload["summary"]),
            items=[
                EvidenceItem(
                    item_id=str(item["item_id"]),
                    kind=str(item["kind"]),
                    title=str(item["title"]),
                    value=str(item["value"]),
                    source=str(item["source"]),
                    confidence=float(item["confidence"]),
                    raw=dict(item.get("raw", {})),
                )
                for item in payload["items"]
            ],
            conclusion_scope=str(payload.get("conclusion_scope", "node_only")),
        )

    def _analyze_root_cause(self, session_id: str, reports: list[EvidenceReport]) -> RootCauseAnalysis:
        if len(reports) < 2:
            evidence_refs = [item.item_id for report in reports for item in report.items]
            return RootCauseAnalysis(
                "rc_0001",
                session_id,
                "Evidence insufficient: both STM32-A and STM32-B evidence reports are required before root cause analysis.",
                {"edge_node_id": "unknown", "target_device_id": "unknown", "subsystem": "insufficient_evidence"},
                evidence_refs,
                0.0,
            )

        sender_std_id = self._find_item_value(reports, "evi_a_std_id_0x123")
        receiver_filter = self._find_item_value(reports, "evi_b_filter_0x321")
        if sender_std_id != receiver_filter:
            summary = "Receiver CAN filter does not match sender StdId."
            fault_location = {
                "edge_node_id": "rv1126b-receiver-b",
                "target_device_id": "stm32b_can_led_rx",
                "subsystem": "can_filter",
            }
            evidence_refs = ["evi_a_std_id_0x123", "evi_b_filter_0x321", "evi_b_rx_callback"]
            confidence = 0.92
        else:
            summary = "A/B CAN IDs match; evidence is insufficient to confirm a filter fault."
            fault_location = {"edge_node_id": "unknown", "target_device_id": "unknown", "subsystem": "unknown"}
            evidence_refs = ["evi_a_std_id_0x123", "evi_b_filter_0x321"]
            confidence = 0.4

        return RootCauseAnalysis("rc_0001", session_id, summary, fault_location, evidence_refs, confidence)

    def _create_fix_plan(self, session_id: str, root_cause: RootCauseAnalysis) -> FixPlan:
        if self._is_insufficient_evidence(root_cause):
            return FixPlan(
                fix_plan_id="fp_0001",
                session_id=session_id,
                target_edge_node_id="unknown",
                target_device_id="unknown",
                summary="No fix plan generated because A/B evidence is incomplete.",
                patches=[],
                verification_steps=[],
                requires_approval=False,
            )
        return FixPlan(
            fix_plan_id="fp_0001",
            session_id=session_id,
            target_edge_node_id=root_cause.fault_location["edge_node_id"],
            target_device_id=root_cause.fault_location["target_device_id"],
            summary="Minimal fix: change receiver CAN Filter StdId from 0x321 to 0x123 only.",
            patches=[
                FilePatch(
                    path="stm32b_can_led_rx/Core/Src/can_receiver.c",
                    before="0x321",
                    after="0x123",
                    intent="Match the CAN standard frame ID sent by STM32-A.",
                )
            ],
            verification_steps=[
                "STM32-A sends StdId=0x123 test frame again.",
                "STM32-B enters CAN RX callback.",
                "STM32-B LED turns on.",
            ],
            requires_approval=True,
        )

    def _is_insufficient_evidence(self, root_cause: RootCauseAnalysis) -> bool:
        return root_cause.fault_location.get("subsystem") == "insufficient_evidence"

    def _verify(
        self,
        session_id: str,
        verification_task_id: str,
        edge_nodes: list[EdgeNode],
        sender_std_id: str,
    ) -> VerificationResult:
        node_results: dict[str, bool] = {}
        items: list[EvidenceItem] = []

        for node in edge_nodes:
            if node.role == "sender":
                node_results[node.edge_node_id] = node.sent_std_id == "0x123"
                items.append(
                    EvidenceItem(
                        f"ver_{node.edge_node_id}",
                        "verification",
                        "STM32-A verification",
                        "TX OK, StdId=0x123",
                        "can.send_test_frame",
                        0.98,
                    )
                )
            else:
                success, item = node.verify_against_sender(session_id, verification_task_id, sender_std_id)
                node_results[node.edge_node_id] = success
                items.append(item)

        success = all(node_results.values())
        summary = "A -> CAN -> B communication recovered; receiver LED is on." if success else "Verification failed."
        return VerificationResult(verification_task_id, session_id, success, summary, node_results, items)

    def _find_node(self, edge_nodes: list[EdgeNode], edge_node_id: str) -> EdgeNode:
        for node in edge_nodes:
            if node.edge_node_id == edge_node_id:
                return node
        raise ValueError(f"Unknown edge node: {edge_node_id}")

    def _find_sender(self, edge_nodes: list[EdgeNode]) -> EdgeNode:
        for node in edge_nodes:
            if node.role == "sender":
                return node
        raise ValueError("Sender node is required.")

    def _find_agent(self, edge_agents: list[Any], edge_node_id: str):
        for agent in edge_agents:
            if agent.edge_node_id == edge_node_id:
                return agent
        raise ValueError(f"Unknown edge agent: {edge_node_id}")

    def _find_client(self, edge_stream_clients: list[Any], edge_node_id: str):
        for client in edge_stream_clients:
            if client.agent.edge_node_id == edge_node_id:
                return client
        raise ValueError(f"Unknown edge stream client: {edge_node_id}")

    def _require_edge_body_type(self, messages: list[dict[str, Any]], body_type: str) -> dict[str, Any]:
        for message in messages:
            if message["body_type"] == body_type:
                return message
        raise ValueError(f"Missing EdgeMessage body type: {body_type}")

    def _fix_result_from_stream(self, payload: dict[str, Any]) -> FixResult:
        return FixResult(
            fix_plan_id=str(payload["fix_plan_id"]),
            session_id=str(payload["session_id"]),
            edge_node_id=str(payload["edge_node_id"]),
            success=bool(payload["success"]),
            changed_files=[str(path) for path in payload.get("changed_files", [])],
            diff=str(payload.get("diff", "")),
            build_log=str(payload.get("build_log", "")),
            flash_log=str(payload.get("flash_log", "")),
            error=str(payload.get("error", "")),
        )

    def _verification_result_from_stream(self, payload: dict[str, Any]) -> VerificationResult:
        return VerificationResult(
            verification_task_id=str(payload["verification_task_id"]),
            session_id=str(payload["session_id"]),
            success=bool(payload["success"]),
            summary=str(payload["summary"]),
            node_results={str(payload["edge_node_id"]): bool(payload["success"])},
            items=[
                EvidenceItem(
                    item_id=str(item["item_id"]),
                    kind=str(item["kind"]),
                    title=str(item["title"]),
                    value=str(item["value"]),
                    source=str(item["source"]),
                    confidence=float(item["confidence"]),
                    raw=dict(item.get("raw", {})),
                )
                for item in payload.get("items", [])
            ],
        )

    def _find_item_value(self, reports: list[EvidenceReport], item_id: str) -> str:
        for report in reports:
            for item in report.items:
                if item.item_id == item_id:
                    return item.value
        raise ValueError(f"Missing evidence item: {item_id}")


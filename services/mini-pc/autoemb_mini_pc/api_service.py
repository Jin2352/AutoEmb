from __future__ import annotations

import asyncio
import difflib
import time
from dataclasses import asdict
from typing import Any
from uuid import uuid4

from .edge_stream import InProcessEdgeStreamCenter
from .edge_task_dispatcher import dispatcher as edge_task_dispatcher
from .event_bus import InMemoryEventBus
from .model_runtime import AgentReasoner, create_model_client_from_env
from .models import SessionExecutionResult, PreApprovalSessionResult, utc_now
from .orchestrator import EdgeNode, MiniPcOrchestrator
from .sqlite_store import SQLiteStore
from .workspace_files import WorkspaceFileError, WorkspaceFileRepository


class ApiError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
        self.request_id = f"req_{uuid4().hex[:12]}"

    def to_response(self) -> dict[str, str]:
        return {
            "code": self.code,
            "message": self.message,
            "request_id": self.request_id,
        }


class MiniPcApiService:
    _SUPPORTED_SESSION_ACTIONS = {"build", "flash", "run", "reset", "step"}
    _HIGH_RISK_SESSION_ACTIONS = {"flash", "run", "reset"}

    def __init__(
        self,
        edge_nodes: list[EdgeNode],
        edge_agents: list[Any] | None = None,
        edge_stream: InProcessEdgeStreamCenter | None = None,
        edge_stream_clients: list[Any] | None = None,
        storage: SQLiteStore | None = None,
    ):
        self._edge_nodes = edge_nodes
        self._edge_agents = edge_agents or []
        self._edge_stream = edge_stream
        self._edge_stream_clients = edge_stream_clients or []
        self._storage = storage
        self._orchestrator = MiniPcOrchestrator(reasoner=AgentReasoner(create_model_client_from_env()))
        self._event_bus = InMemoryEventBus(storage=storage)
        self._sessions: dict[str, dict[str, Any]] = {}
        self._prepared: dict[str, PreApprovalSessionResult] = {}
        self._results: dict[str, SessionExecutionResult] = {}
        self._workspace_files: dict[str, WorkspaceFileRepository] = {}
        self._breakpoints: dict[str, list[dict[str, Any]]] = {}
        self._approvals: dict[str, list[dict[str, Any]]] = {}
        self._audit_logs: dict[str, list[dict[str, Any]]] = {}
        self._model_invocations: dict[str, list[dict[str, Any]]] = {}
        self._session_seq = 0
        self._next_breakpoint_id = 1
        self._register_configured_edge_agents()

    def list_edge_nodes(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "items": [
                self._edge_node_payload(node)
                for node in self._edge_nodes
            ]
        }

    def get_edge_node(self, edge_node_id: str) -> dict[str, Any]:
        for node in self._edge_nodes:
            if node.edge_node_id == edge_node_id:
                return self._edge_node_payload(node)
        raise ApiError("EDGE_NODE_NOT_FOUND", f"Edge node not found: {edge_node_id}")

    def list_target_devices(self, edge_node_id: str | None = None) -> dict[str, list[dict[str, Any]]]:
        nodes = [
            node
            for node in self._edge_nodes
            if edge_node_id is None or node.edge_node_id == edge_node_id
        ]
        return {"items": [self._target_payload(node) | {"edge_node_id": node.edge_node_id} for node in nodes]}

    def registered_edge_node_ids(self) -> list[str]:
        if self._edge_stream is None:
            return []
        return self._edge_stream.registered_edge_node_ids()

    def latest_edge_health_report(self, edge_node_id: str) -> dict[str, Any]:
        if self._edge_stream is None:
            return {}
        return self._edge_stream.latest_health_report(edge_node_id)

    def create_distributed_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        session_id = self._new_session_id()
        session = {
            "session_id": session_id,
            "status": "created",
            "mode": payload["mode"],
            "edge_node_ids": list(payload["edge_node_ids"]),
            "primary_edge_node_id": payload["primary_edge_node_id"],
            "project_id": payload.get("project_id", "dual-can-button-led"),
            "initial_problem": payload["initial_problem"],
            "created_at": utc_now(),
        }
        self._sessions[session_id] = session
        self._save_session(session)
        self._event_bus.publish(session_id, "distributed_session_created", "Distributed session created.")
        self._event_bus.publish(
            session_id,
            "user_message_received",
            payload["initial_problem"],
            payload={"problem": payload["initial_problem"]},
        )
        return dict(session)

    def get_distributed_session(self, session_id: str) -> dict[str, Any]:
        session = self._require_session(session_id)
        return dict(session)

    def close_session(self, session_id: str) -> dict[str, bool]:
        session = self._require_session(session_id)
        session["status"] = "closed"
        session["closed_at"] = utc_now()
        self._save_session(session)
        self._event_bus.publish(
            session_id,
            "distributed_session_closed",
            "Distributed session closed.",
            payload={"status": "closed"},
        )
        self._save_audit_log(session_id, "distributed_session_closed", {"status": "closed"})
        return {"ok": True}

    def start_agent(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        session = self._require_session(session_id)
        session["agent_goal"] = payload["goal"]
        session["mode"] = payload.get("mode", session["mode"])
        self._model_invocations[session_id] = []
        self._orchestrator.clear_model_invocations(session_id)
        if self._edge_agents and self._edge_stream is not None:
            self._prepared[session_id] = self._orchestrator.prepare_diagnostic_session_via_edge_stream(
                problem=session["initial_problem"],
                edge_agents=self._edge_agents,
                edge_stream=self._edge_stream,
                session_id=session_id,
            )
        elif self._edge_stream is not None:
            dispatched = self._dispatch_live_node_tasks(session)
            session["status"] = "running"
            response = {
                "task_id": "agent_task_000001",
                "status": "running",
                "dispatched_tasks": dispatched,
            }
            self._save_session(session)
            self._save_edge_message_envelopes(session_id)
            return response
        else:
            self._prepared[session_id] = self._orchestrator.prepare_diagnostic_session(
                problem=session["initial_problem"],
                edge_nodes=self._edge_nodes,
                session_id=session_id,
            )
        for event in self._prepared[session_id].events[2:]:
            self._event_bus.publish_timeline_event(event)
        if self._prepared[session_id].fix_plan.requires_approval:
            session["status"] = "waiting_for_fix_approval"
            response: dict[str, Any] = {
                "task_id": "agent_task_000001",
                "status": "approval_required",
                "approval_id": "approval_flash_b_0001",
            }
        else:
            session["status"] = "insufficient_evidence"
            response = {
                "task_id": "agent_task_000001",
                "status": "insufficient_evidence",
            }
        self._save_session(session)
        self._save_evidence(session_id, self._prepared[session_id].evidence_reports)
        self._save_model_invocations(session_id, self._orchestrator.list_model_invocations(session_id))
        self._save_edge_message_envelopes(session_id)
        return response

    def _dispatch_live_node_tasks(self, session: dict[str, Any]) -> list[dict[str, str]]:
        dispatched: list[dict[str, str]] = []
        for node in self._edge_nodes:
            if node.edge_node_id not in session["edge_node_ids"]:
                continue
            task_id = "nt_a_0001" if node.role == "sender" else "nt_b_0001"
            task = {
                "type": "node_task",
                "task_id": task_id,
                "session_id": session["session_id"],
                "edge_node_id": node.edge_node_id,
                "target_edge_node_id": node.edge_node_id,
                "body_type": "node_task",
                "body": {
                    "task_id": task_id,
                    "session_id": session["session_id"],
                    "edge_node_id": node.edge_node_id,
                    "target_device_id": node.target_device_id,
                    "role": node.role,
                    "task_type": "diagnose_can_sender" if node.role == "sender" else "diagnose_can_receiver_led",
                    "checklist": [
                        {
                            "item_id": f"{task_id}_uart",
                            "title": "Read STM32 UART diagnostic log",
                            "expected_output": "Boot and CAN status lines are available.",
                        },
                        {
                            "item_id": f"{task_id}_can",
                            "title": "Capture CAN bus evidence",
                            "expected_output": "CAN StdId and payload are captured from SocketCAN.",
                        },
                    ],
                    "required_tools": ["uart.snapshot", "can.snapshot", "gdb.read_registers"],
                },
            }
            self._enqueue_edge_task(session["session_id"], task)
            self._event_bus.publish(
                session["session_id"],
                "node_task_dispatched",
                f"{node.edge_node_id} diagnosis task dispatched to RV1126B agent.",
                edge_node_id=node.edge_node_id,
                payload={"task_id": task_id, "target_device_id": node.target_device_id},
            )
            dispatched.append({"task_id": task_id, "edge_node_id": node.edge_node_id})
        return dispatched

    def _enqueue_edge_task(self, session_id: str, task: dict[str, Any]) -> str:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(edge_task_dispatcher.enqueue(session_id, task))
        raise RuntimeError("MiniPcApiService synchronous endpoints must run outside the event loop.")

    def stop_agent(self, session_id: str) -> dict[str, bool]:
        session = self._require_session(session_id)
        session["status"] = "cancelled"
        self._save_session(session)
        self._event_bus.publish(
            session_id,
            "agent_stopped",
            "Agent execution stopped by user.",
            payload={"status": "cancelled"},
        )
        self._save_audit_log(session_id, "agent_stopped", {"status": "cancelled"})
        return {"ok": True}

    def confirm_agent(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        session = self._require_session(session_id)
        if payload.get("approval_id") != "approval_flash_b_0001":
            raise ApiError("APPROVAL_NOT_FOUND", "Unknown approval id.")
        self._save_approval(
            session_id=session_id,
            approval_id=str(payload["approval_id"]),
            approved=payload.get("approved") is True,
            comment=str(payload.get("comment", "")),
        )
        if payload.get("approved") is not True:
            session["status"] = "cancelled"
            self._save_session(session)
            self._save_audit_log(session_id, "approval_rejected", {"approval_id": payload["approval_id"]})
            return {"ok": True}

        if self._edge_agents and self._edge_stream is not None and session_id in self._prepared:
            result = self._orchestrator.complete_diagnostic_session_via_edge_stream(
                prepared=self._prepared[session_id],
                edge_agents=self._edge_agents,
                edge_stream=self._edge_stream,
            )
        else:
            result = self._orchestrator.run_diagnostic_session(
                problem=session["initial_problem"],
                edge_nodes=self._edge_nodes,
                auto_approve=True,
                session_id=session_id,
            )
        self._results[session_id] = result
        already_published = len(self._prepared.get(session_id, result).events)
        for event in result.events[already_published:]:
            self._event_bus.publish_timeline_event(event)
        session["status"] = "completed" if result.verification.success else "failed"
        self._save_session(session)
        self._save_evidence(session_id, result.evidence_reports)
        self._save_audit_log(session_id, "approval_resolved", {"approval_id": payload["approval_id"], "approved": True})
        self._save_fix_result(result.fix_result)
        self._save_verification_result(result.verification)
        self._save_edge_message_envelopes(session_id)
        return {"ok": True}

    def stream_session_events(self, session_id: str, after_event_id: str | None = None) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        return {"items": self._event_bus.list_events(session_id, after_event_id)}

    def list_timeline(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        stored_events = self._event_bus.list_events(session_id)
        if stored_events:
            return {
                "items": [
                    {
                        "event_id": event["event_id"],
                        "message_id": event["message_id"],
                        "correlation_id": event["correlation_id"],
                        "session_id": event["session_id"],
                        "edge_node_id": event["edge_node_id"],
                        "type": event["event"],
                        "severity": event["severity"],
                        "message": event["message"],
                        "payload": event["payload"],
                        "occurred_at": event["occurred_at"],
                    }
                    for event in stored_events
                ]
            }
        result = self._result_or_prepared(session_id)
        return {
            "items": [
                    {
                        "event_id": f"evt_{index:06d}",
                        "message_id": f"msg_{session_id}_{index:06d}",
                        "correlation_id": session_id,
                        "session_id": event.session_id,
                        "edge_node_id": event.edge_node_id,
                    "type": event.event,
                    "severity": event.severity,
                    "message": event.message,
                    "payload": event.payload,
                    "occurred_at": event.occurred_at,
                }
                for index, event in enumerate(result.events, start=1)
            ]
        }

    def get_uart_log(self, session_id: str) -> dict[str, list[dict[str, str]]]:
        self._require_session(session_id)
        return {
            "lines": [
                {"timestamp": "12:18:00", "text": "[info] STM32-A ready, CAN ID=0x123"},
                {"timestamp": "12:18:01", "text": "[info] Button pressed, TX OK, seq=1"},
                {"timestamp": "12:18:02", "text": "[debug] STM32-B CAN filter StdId=0x321, RX FIFO empty"},
            ]
        }

    def list_node_tasks(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        result = self._result_or_prepared(session_id)
        return {
            "items": [
                self._node_task_payload(session_id, event.edge_node_id, str(event.payload["task_id"]))
                for event in result.events
                if event.event == "node_task_dispatched" and "task_id" in event.payload
            ]
        }

    def run_session_action(self, session_id: str, action: str) -> dict[str, str]:
        self._require_session(session_id)
        if action not in self._SUPPORTED_SESSION_ACTIONS:
            raise ApiError("SESSION_ACTION_UNSUPPORTED", f"Unsupported session action: {action}")

        task_id = f"task_{action}_{uuid4().hex[:12]}"
        payload = {"action": action, "task_id": task_id, "status": "queued"}
        self._event_bus.publish(
            session_id,
            "session_action_requested",
            f"Session action requested: {action}.",
            payload=payload,
        )
        if action in self._HIGH_RISK_SESSION_ACTIONS:
            self._save_approval(
                session_id=session_id,
                approval_id=f"approval_action_{action}",
                approved=True,
                comment=f"User requested high-risk session action: {action}.",
            )
        self._save_audit_log(session_id, "session_action_requested", payload)
        return {"task_id": task_id, "status": "queued"}

    def list_breakpoints(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        return {"breakpoints": list(self._breakpoints.get(session_id, []))}

    def set_breakpoint(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_session(session_id)
        breakpoint = {
            "id": self._next_breakpoint_id,
            "file": str(payload["file"]),
            "line": int(payload["line"]),
            "address": None,
        }
        self._next_breakpoint_id += 1
        self._breakpoints.setdefault(session_id, []).append(breakpoint)
        self._event_bus.publish(
            session_id,
            "breakpoint_set",
            f"Breakpoint set: {breakpoint['file']}:{breakpoint['line']}.",
            payload=breakpoint,
        )
        return breakpoint

    def clear_breakpoint(self, session_id: str, breakpoint_id: int) -> dict[str, bool]:
        self._require_session(session_id)
        self._breakpoints[session_id] = [
            breakpoint
            for breakpoint in self._breakpoints.get(session_id, [])
            if breakpoint["id"] != breakpoint_id
        ]
        self._event_bus.publish(
            session_id,
            "breakpoint_cleared",
            f"Breakpoint cleared: {breakpoint_id}.",
            payload={"breakpoint_id": breakpoint_id},
        )
        return {"ok": True}

    def run_debug_control(self, session_id: str, command: str) -> dict[str, str]:
        self._require_session(session_id)
        command_to_task = {
            "registers": "read_registers",
            "read-memory": "read_memory",
            "backtrace": "backtrace",
            "hardfault": "capture_evidence",
            "fault-inject": "fault_inject",
            "recover": "recover",
        }
        task_type = command_to_task.get(command)
        if task_type is None:
            raise ApiError("DEBUG_COMMAND_UNSUPPORTED", f"Unsupported debug command: {command}")

        task_id = f"task_{task_type}_{uuid4().hex[:12]}"
        payload = {"command": command, "task_type": task_type, "task_id": task_id, "status": "queued"}
        self._event_bus.publish(
            session_id,
            "debug_control_requested",
            f"Debug control requested: {command}.",
            payload=payload,
        )
        if command == "fault-inject":
            self._save_approval(
                session_id=session_id,
                approval_id="approval_debug_fault_inject",
                approved=True,
                comment="User requested high-risk debug control: fault-inject.",
            )
        self._save_audit_log(session_id, "debug_control_requested", payload)
        return {"task_id": task_id, "status": "queued"}

    def get_registers(self, session_id: str, edge_node_id: str) -> dict[str, Any]:
        self._require_session(session_id)
        return {
            "session_id": session_id,
            "edge_node_id": edge_node_id,
            "task_id": "task_read_registers_latest",
            "ok": True,
            "registers": {
                "CAN_MCR": "0x00000040",
                "CAN_MSR": "0x00000C02",
                "CAN_TSR": "0x1C000000",
                "CAN_RF0R": "0x00000000",
                "CAN_FMR": "0x00000001",
                "CAN_ESR": "0x00000000",
            },
        }

    def get_backtrace(self, session_id: str, edge_node_id: str) -> dict[str, Any]:
        self._require_session(session_id)
        return {
            "session_id": session_id,
            "edge_node_id": edge_node_id,
            "task_id": "task_backtrace_latest",
            "ok": True,
            "frames": [
                {
                    "index": 0,
                    "function": "HAL_CAN_RxFifo0MsgPendingCallback",
                    "file": "Core/Src/can_receiver.c",
                    "line": 88,
                    "address": "0x08001842",
                },
                {
                    "index": 1,
                    "function": "CAN1_RX0_IRQHandler",
                    "file": "Core/Src/stm32f1xx_it.c",
                    "line": 142,
                    "address": "0x0800121A",
                },
            ],
        }

    def ai_chat(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_session(session_id)
        message = str(payload.get("message", "")).lower()
        context = str(payload.get("context", "debug"))
        action: dict[str, Any] | None = None
        response = "Mini PC Agent will use the distributed session evidence before recommending a change."
        if "register" in message:
            task = self.run_debug_control(session_id, "registers")
            action = {"requested": True, "task_type": "read_registers", **task}
            response = "Queued a distributed register read through the Mini PC debug control API."
        elif "backtrace" in message or "stack" in message:
            task = self.run_debug_control(session_id, "backtrace")
            action = {"requested": True, "task_type": "backtrace", **task}
            response = "Queued a distributed backtrace capture through the Mini PC debug control API."

        return {
            "ok": True,
            "session_id": session_id,
            "context": context,
            "response": response,
            "plan": None,
            "patches": None,
            "action": action or {"requested": False},
        }

    def apply_patch(
        self,
        session_id: str,
        patch_id_or_payload: str | dict[str, Any],
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._require_session(session_id)
        if isinstance(patch_id_or_payload, dict):
            patch_id = str(patch_id_or_payload.get("patch_id", "patch_inline"))
            payload = patch_id_or_payload
        else:
            patch_id = patch_id_or_payload
            payload = payload or {}
        details: list[dict[str, Any]] = []
        for patch in payload.get("patches", []):
            path = str(patch.get("path") or patch.get("file") or "")
            content = patch.get("content")
            if path and isinstance(content, str):
                before = self.get_file_content(session_id, path)["content"]
                self.put_file_content(session_id, {"path": path, "content": content})
                details.append(
                    {
                        "path": path,
                        "status": "applied",
                        "diff": self._unified_file_diff(path, before, content),
                    }
                )
            else:
                details.append({"path": path, "status": "skipped"})
        applied = sum(1 for detail in details if detail["status"] == "applied")
        result = {
            "ok": True,
            "status": "applied",
            "applied_files": applied,
            "total": len(details),
            "details": details,
        }
        self._save_approval(
            session_id=session_id,
            approval_id=f"approval_{patch_id}",
            approved=True,
            comment=f"User requested code write patch: {patch_id}.",
        )
        self._save_audit_log(session_id, "ai_patch_applied", {"patch_id": patch_id, **result})
        return result

    def _unified_file_diff(self, path: str, before: str, after: str) -> str:
        return "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True),
                after.splitlines(keepends=True),
                fromfile=path,
                tofile=path,
                lineterm="",
            )
        )

    def get_node_task(self, task_id: str) -> dict[str, Any]:
        for session_id in set(self._prepared) | set(self._results):
            for task in self.list_node_tasks(session_id)["items"]:
                if task["task_id"] == task_id:
                    return task
        raise ApiError("NODE_TASK_NOT_FOUND", f"Node task not found: {task_id}")

    def list_evidence(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        if self._storage is not None:
            stored = self._storage.list_evidence_reports(session_id)
            if stored:
                return {"items": stored}
        result = self._result_or_prepared(session_id)
        return {"items": [asdict(report) for report in result.evidence_reports]}

    def get_diff(self, session_id: str) -> dict[str, str]:
        self._require_session(session_id)
        if self._storage is not None:
            fix_result = self._storage.load_fix_result(session_id)
            if fix_result is not None:
                return {"diff": str(fix_result.get("diff", ""))}
        result = self._require_result(session_id)
        return {"diff": result.fix_result.diff}

    def get_root_cause(self, session_id: str) -> dict[str, Any]:
        result = self._result_or_prepared(session_id)
        return asdict(result.root_cause)

    def get_fix_plan(self, session_id: str) -> dict[str, Any]:
        result = self._result_or_prepared(session_id)
        return asdict(result.fix_plan)

    def get_verification(self, session_id: str) -> dict[str, Any]:
        result = self._require_result(session_id)
        return asdict(result.verification)

    def list_approvals(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        if self._storage is not None:
            stored = self._storage.list_approvals(session_id)
            if stored:
                return {"items": stored}
        return {"items": list(self._approvals.get(session_id, []))}

    def list_audit_logs(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        if self._storage is not None:
            stored = self._storage.list_audit_logs(session_id)
            if stored:
                return {"items": stored}
        return {"items": list(self._audit_logs.get(session_id, []))}

    def list_edge_message_envelopes(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        if self._storage is not None:
            stored = self._storage.list_edge_message_envelopes(session_id)
            if stored:
                return {"items": stored}
        if self._edge_stream is None:
            return {"items": []}
        return {
            "items": [
                envelope
                for envelope in self._edge_stream.message_envelopes()
                if envelope.get("session_id") in {"", session_id}
            ]
        }

    def list_model_invocations(self, session_id: str) -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        if self._storage is not None:
            stored = self._storage.list_model_invocations(session_id)
            if stored:
                return {"items": stored}
        return {"items": list(self._model_invocations.get(session_id, []))}

    def list_files(self, session_id: str, path: str = "/") -> dict[str, list[dict[str, str]]]:
        self._require_session(session_id)
        return {"items": self._workspace_for_session(session_id).list_files(path)}

    def get_file_tree(self, session_id: str, path: str = "/") -> dict[str, list[dict[str, Any]]]:
        self._require_session(session_id)
        return {"items": self._workspace_for_session(session_id).list_tree(path)}

    def get_file_content(self, session_id: str, path: str) -> dict[str, str]:
        self._require_session(session_id)
        try:
            return self._workspace_for_session(session_id).get_content(path)
        except WorkspaceFileError as exc:
            raise ApiError(exc.code, exc.message) from exc

    def put_file_content(self, session_id: str, payload: dict[str, Any]) -> dict[str, object]:
        self._require_session(session_id)
        try:
            result = self._workspace_for_session(session_id).put_content(
                path=str(payload.get("path", "")),
                content=str(payload.get("content", "")),
            )
        except WorkspaceFileError as exc:
            raise ApiError(exc.code, exc.message) from exc
        self._event_bus.publish(
            session_id,
            "file_content_updated",
            f"Workspace file updated: {result['path']}",
            payload={"path": result["path"]},
        )
        return result

    def record_agent_file_changed(self, session_id: str, payload: dict[str, Any]) -> dict[str, object]:
        self._require_session(session_id)
        path = str(payload.get("path", ""))
        content = str(payload.get("content", ""))
        try:
            result = self._workspace_for_session(session_id).upsert_content(path=path, content=content)
        except WorkspaceFileError as exc:
            raise ApiError(exc.code, exc.message) from exc

        event_payload = {
            "path": result["path"],
            "edge_node_id": str(payload.get("edge_node_id", "")),
            "diff": str(payload.get("diff", "")),
        }
        self._event_bus.publish(
            session_id,
            "agent_file_changed",
            f"Agent file changed: {result['path']}",
            edge_node_id=event_payload["edge_node_id"],
            payload=event_payload,
        )
        self._save_audit_log(session_id, "agent_file_changed", event_payload)
        return result

    def _require_session(self, session_id: str) -> dict[str, Any]:
        try:
            return self._sessions[session_id]
        except KeyError as exc:
            if self._storage is not None:
                session = self._storage.load_session(session_id)
                if session is not None:
                    self._sessions[session_id] = session
                    return session
            raise ApiError("SESSION_NOT_FOUND", f"Distributed session not found: {session_id}") from exc

    def _require_result(self, session_id: str) -> SessionExecutionResult:
        try:
            return self._results[session_id]
        except KeyError as exc:
            raise ApiError("SESSION_RESULT_NOT_READY", f"Session result is not ready: {session_id}") from exc

    def _result_or_prepared(self, session_id: str) -> SessionExecutionResult | PreApprovalSessionResult:
        if session_id in self._results:
            return self._results[session_id]
        try:
            return self._prepared[session_id]
        except KeyError as exc:
            raise ApiError("SESSION_RESULT_NOT_READY", f"Session result is not ready: {session_id}") from exc

    def _target_payload(self, node: EdgeNode) -> dict[str, Any]:
        return {
            "device_id": node.target_device_id,
            "target_device_id": node.target_device_id,
            "mcu": getattr(node, "mcu", "STM32F103C8"),
            "probe": getattr(node, "probe", "J-Link"),
            "interface": getattr(node, "interface", "SWD"),
            "gdb_port": getattr(node, "gdb_port", 2331),
            "target_voltage": getattr(node, "target_voltage", "3.3V"),
        }

    def _edge_node_payload(self, node: EdgeNode) -> dict[str, Any]:
        return {
            "id": node.edge_node_id,
            "name": getattr(node, "name", node.edge_node_id),
            "role": node.role,
            "status": "online",
            "hostname": getattr(node, "hostname", node.edge_node_id),
            "ip": getattr(node, "ip", ""),
            "agent_version": getattr(node, "agent_version", "1.0.0"),
            "os_version": getattr(node, "os_version", "Debian 12"),
            "capabilities": list(getattr(node, "capabilities", [])),
            "target": self._target_payload(node),
        }

    def _workspace_for_session(self, session_id: str) -> WorkspaceFileRepository:
        if session_id not in self._workspace_files:
            self._workspace_files[session_id] = WorkspaceFileRepository.from_default_project()
        return self._workspace_files[session_id]

    def _node_task_payload(self, session_id: str, edge_node_id: str | None, task_id: str) -> dict[str, Any]:
        return {
            "task_id": task_id,
            "session_id": session_id,
            "edge_node_id": edge_node_id or "",
            "status": "succeeded",
        }

    def _save_session(self, session: dict[str, Any]) -> None:
        if self._storage is not None:
            self._storage.save_session(session)

    def _new_session_id(self) -> str:
        while True:
            self._session_seq += 1
            session_id = f"ds_20260708_{self._session_seq:06d}"
            if session_id in self._sessions:
                continue
            if self._storage is not None and self._storage.load_session(session_id) is not None:
                continue
            return session_id

    def _save_evidence(self, session_id: str, reports: list[Any]) -> None:
        if self._storage is not None:
            self._storage.save_evidence_reports(session_id, reports)

    def _save_model_invocations(self, session_id: str, invocations: list[dict[str, Any]]) -> None:
        existing = {
            item["request_id"]: item
            for item in self._model_invocations.get(session_id, [])
        }
        for invocation in invocations:
            existing[str(invocation["request_id"])] = dict(invocation)
        self._model_invocations[session_id] = list(existing.values())
        if self._storage is not None:
            self._storage.save_model_invocations(session_id, self._model_invocations[session_id])

    def _save_edge_message_envelopes(self, session_id: str) -> None:
        if self._storage is not None and self._edge_stream is not None:
            self._storage.save_edge_message_envelopes(session_id, self._edge_stream.message_envelopes())

    def _save_approval(self, session_id: str, approval_id: str, approved: bool, comment: str) -> None:
        approval = {
            "session_id": session_id,
            "approval_id": approval_id,
            "approved": approved,
            "comment": comment,
            "occurred_at": utc_now(),
        }
        existing = [
            item
            for item in self._approvals.get(session_id, [])
            if item.get("approval_id") != approval_id
        ]
        self._approvals[session_id] = [*existing, approval]
        if self._storage is not None:
            self._storage.save_approval(approval)

    def _save_audit_log(self, session_id: str, action: str, payload: dict[str, Any]) -> None:
        audit_log = {
            "session_id": session_id,
            "audit_id": f"audit_{uuid4().hex[:12]}",
            "action": action,
            "actor": "user",
            "payload": dict(payload),
            "occurred_at": utc_now(),
        }
        self._audit_logs.setdefault(session_id, []).append(audit_log)
        if self._storage is not None:
            self._storage.save_audit_log(audit_log)

    def _save_fix_result(self, fix_result: Any) -> None:
        if self._storage is not None:
            self._storage.save_fix_result(fix_result)

    def _save_verification_result(self, verification_result: Any) -> None:
        if self._storage is not None:
            self._storage.save_verification_result(verification_result)

    def _register_configured_edge_agents(self) -> None:
        if self._edge_stream is None:
            return
        for client in self._edge_stream_clients:
            if hasattr(client, "register_and_report_health"):
                client.register_and_report_health(reported_unix_ms=int(time.time() * 1000))
        for agent in self._edge_agents:
            if hasattr(agent, "registration_payload"):
                self._edge_stream.register_edge(agent.registration_payload())
            if hasattr(agent, "health_report"):
                self._edge_stream.receive_health_report(
                    agent.health_report(reported_unix_ms=int(time.time() * 1000))
                )


from __future__ import annotations

import copy
import time
from typing import Any, Protocol


class EdgeAgent(Protocol):
    edge_node_id: str

    def execute_node_task(self, task: dict[str, Any]) -> dict[str, Any]:
        ...

    def execute_fix_plan(self, fix_plan: dict[str, Any]) -> dict[str, Any]:
        ...

    def execute_verification_task(self, verification_task: dict[str, Any]) -> dict[str, Any]:
        ...


class InProcessEdgeStreamCenter:
    def __init__(self, center_node_id: str = "mini-pc"):
        self.center_node_id = center_node_id
        self._registered_edges: dict[str, dict[str, Any]] = {}
        self._center_messages: list[dict[str, Any]] = []
        self._center_message_log: list[dict[str, Any]] = []
        self._edge_messages: list[dict[str, Any]] = []
        self._latest_health_reports: dict[str, dict[str, Any]] = {}
        self._center_message_seq = 0
        self._edge_message_seq = 0

    def register_edge(self, payload: dict[str, Any]) -> dict[str, Any]:
        edge_node_id = str(payload["edge_node_id"])
        self._registered_edges[edge_node_id] = dict(payload)
        return {
            "accepted": True,
            "center_node_id": self.center_node_id,
            "server_time_unix_ms": self._unix_ms(),
            "message": "registered",
        }

    def registered_edge_node_ids(self) -> list[str]:
        return list(self._registered_edges)

    def center_messages(self) -> list[dict[str, Any]]:
        return [dict(message) for message in self._center_messages]

    def message_envelopes(self) -> list[dict[str, Any]]:
        return [
            *[
                self._flatten_message_envelope("center_to_edge", message)
                for message in self._center_message_log
            ],
            *[
                self._flatten_message_envelope("edge_to_center", message)
                for message in self._edge_messages
            ],
        ]

    def enqueue_center_message(
        self,
        session_id: str,
        edge_node_id: str,
        correlation_id: str,
        body_type: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        self._require_registered(edge_node_id)
        message = {
            "meta": self._center_meta(
                session_id=session_id,
                edge_node_id=edge_node_id,
                correlation_id=correlation_id,
            ),
            "body_type": body_type,
            "body": dict(body),
        }
        self._center_messages.append(message)
        self._center_message_log.append(copy.deepcopy(message))
        return copy.deepcopy(message)

    def drain_center_messages(self, edge_node_id: str) -> list[dict[str, Any]]:
        self._require_registered(edge_node_id)
        drained: list[dict[str, Any]] = []
        remaining: list[dict[str, Any]] = []
        for message in self._center_messages:
            if str(message["meta"]["edge_node_id"]) == edge_node_id:
                drained.append(copy.deepcopy(message))
            else:
                remaining.append(message)
        self._center_messages = remaining
        return drained

    def edge_messages(self) -> list[dict[str, Any]]:
        return [dict(message) for message in self._edge_messages]

    def receive_health_report(self, report: dict[str, Any]) -> dict[str, Any]:
        edge_node_id = str(report["edge_node_id"])
        self._require_registered(edge_node_id)
        message = {
            "meta": self._edge_meta(
                session_id="",
                edge_node_id=edge_node_id,
                correlation_id=f"health_{edge_node_id}",
            ),
            "body_type": "health_report",
            "body": dict(report),
        }
        self._latest_health_reports[edge_node_id] = dict(report)
        self._edge_messages.append(message)
        return message

    def latest_health_report(self, edge_node_id: str) -> dict[str, Any]:
        self._require_registered(edge_node_id)
        return dict(self._latest_health_reports.get(edge_node_id, {}))

    def accept_connect_plan(self, plan: dict[str, Any]) -> dict[str, Any]:
        registration = self.register_edge(dict(plan["registration"]))
        for message in plan.get("outbound_messages", []):
            if message.get("body_type") == "health_report":
                self._record_edge_message(message)
        return registration

    def receive_edge_message(self, message: dict[str, Any]) -> dict[str, Any]:
        self._record_edge_message(message)
        return copy.deepcopy(message)

    def dispatch_node_task(self, agent: EdgeAgent, task: dict[str, Any]) -> dict[str, Any]:
        self._require_registered(agent.edge_node_id)

        center_message = {
            "meta": self._center_meta(
                session_id=str(task["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(task["task_id"]),
            ),
            "body_type": "node_task",
            "body": dict(task),
        }

        status_message = {
            "meta": self._edge_meta(
                session_id=str(task["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(task["task_id"]),
            ),
            "body_type": "task_status",
            "body": {
                "task_id": task["task_id"],
                "status": "TASK_STATUS_RUNNING",
                "message": "Node task is running.",
            },
        }

        evidence_report = agent.execute_node_task(task)
        evidence_message = {
            "meta": self._edge_meta(
                session_id=str(task["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(task["task_id"]),
            ),
            "body_type": "evidence_report",
            "body": evidence_report,
        }
        self._record(center_message, [status_message, evidence_message])

        return {
            "center_message": center_message,
            "edge_messages": [status_message, evidence_message],
        }

    def dispatch_fix_plan(self, agent: EdgeAgent, fix_plan: dict[str, Any]) -> dict[str, Any]:
        self._require_registered(agent.edge_node_id)
        center_message = {
            "meta": self._center_meta(
                session_id=str(fix_plan["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(fix_plan["fix_plan_id"]),
            ),
            "body_type": "fix_plan",
            "body": dict(fix_plan),
        }
        running_message = {
            "meta": self._edge_meta(
                session_id=str(fix_plan["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(fix_plan["fix_plan_id"]),
            ),
            "body_type": "task_status",
            "body": {
                "task_id": fix_plan["fix_plan_id"],
                "status": "TASK_STATUS_RUNNING",
                "message": "Fix plan is running.",
            },
        }
        fix_result = agent.execute_fix_plan(fix_plan)
        result_message = {
            "meta": self._edge_meta(
                session_id=str(fix_plan["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(fix_plan["fix_plan_id"]),
            ),
            "body_type": "fix_result",
            "body": fix_result,
        }
        self._record(center_message, [running_message, result_message])
        return {"center_message": center_message, "edge_messages": [running_message, result_message]}

    def dispatch_verification_task(self, agent: EdgeAgent, verification_task: dict[str, Any]) -> dict[str, Any]:
        self._require_registered(agent.edge_node_id)
        center_message = {
            "meta": self._center_meta(
                session_id=str(verification_task["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(verification_task["verification_task_id"]),
            ),
            "body_type": "verification_task",
            "body": dict(verification_task),
        }
        running_message = {
            "meta": self._edge_meta(
                session_id=str(verification_task["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(verification_task["verification_task_id"]),
            ),
            "body_type": "task_status",
            "body": {
                "task_id": verification_task["verification_task_id"],
                "status": "TASK_STATUS_RUNNING",
                "message": "Verification task is running.",
            },
        }
        verification_result = agent.execute_verification_task(verification_task)
        result_message = {
            "meta": self._edge_meta(
                session_id=str(verification_task["session_id"]),
                edge_node_id=agent.edge_node_id,
                correlation_id=str(verification_task["verification_task_id"]),
            ),
            "body_type": "verification_result",
            "body": verification_result,
        }
        self._record(center_message, [running_message, result_message])
        return {"center_message": center_message, "edge_messages": [running_message, result_message]}

    def _record(self, center_message: dict[str, Any], edge_messages: list[dict[str, Any]]) -> None:
        self._center_messages.append(center_message)
        self._center_message_log.append(copy.deepcopy(center_message))
        self._edge_messages.extend(edge_messages)

    def _record_edge_message(self, message: dict[str, Any]) -> None:
        body_type = str(message["body_type"])
        meta = dict(message["meta"])
        body = dict(message["body"])
        edge_node_id = str(meta["edge_node_id"])
        self._require_registered(edge_node_id)
        envelope = {"meta": meta, "body_type": body_type, "body": body}
        if body_type == "health_report":
            self._latest_health_reports[edge_node_id] = body
        self._edge_messages.append(envelope)

    def _center_meta(self, session_id: str, edge_node_id: str, correlation_id: str) -> dict[str, Any]:
        self._center_message_seq += 1
        return {
            "message_id": f"msg_center_{self._center_message_seq:06d}",
            "correlation_id": correlation_id,
            "session_id": session_id,
            "edge_node_id": edge_node_id,
            "created_unix_ms": self._unix_ms(),
        }

    def _edge_meta(self, session_id: str, edge_node_id: str, correlation_id: str) -> dict[str, Any]:
        self._edge_message_seq += 1
        return {
            "message_id": f"msg_edge_{self._edge_message_seq:06d}",
            "correlation_id": correlation_id,
            "session_id": session_id,
            "edge_node_id": edge_node_id,
            "created_unix_ms": self._unix_ms(),
        }

    def _require_registered(self, edge_node_id: str) -> None:
        if edge_node_id not in self._registered_edges:
            raise ValueError(f"Edge node is not registered: {edge_node_id}")

    def _flatten_message_envelope(self, direction: str, message: dict[str, Any]) -> dict[str, Any]:
        meta = dict(message["meta"])
        return {
            "message_id": str(meta["message_id"]),
            "correlation_id": str(meta["correlation_id"]),
            "session_id": str(meta.get("session_id", "")),
            "edge_node_id": str(meta.get("edge_node_id", "")),
            "created_unix_ms": int(meta["created_unix_ms"]),
            "direction": direction,
            "message_type": str(message["body_type"]),
            "body": copy.deepcopy(message["body"]),
        }

    def _unix_ms(self) -> int:
        return int(time.time() * 1000)


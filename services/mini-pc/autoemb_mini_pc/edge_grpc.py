from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from pathlib import Path
from concurrent import futures
from dataclasses import dataclass
from typing import Any

from .edge_stream import InProcessEdgeStreamCenter


EdgeGrpcBinder = Any
GENERATED_ROOT = Path(__file__).resolve().parent / "generated"


@dataclass
class EdgeGrpcRuntime:
    server: Any
    center: InProcessEdgeStreamCenter
    host: str
    port: int
    service: str = "autoemb.edge.v1.EdgeStreamService"

    def describe(self) -> dict[str, Any]:
        return {
            "ok": True,
            "mode": "edge-grpc-runtime",
            "service": self.service,
            "address": f"{self.host}:{self.port}",
            "rpcs": ["Connect"],
            "registered_edge_node_ids": self.center.registered_edge_node_ids(),
        }

    def start(self) -> None:
        self.server.start()

    def stop(self, grace: int = 5) -> None:
        self.server.stop(grace)

    def wait_for_termination(self) -> None:
        if hasattr(self.server, "wait_for_termination"):
            self.server.wait_for_termination()


def create_edge_grpc_server_descriptor(host: str = "0.0.0.0", port: int = 50051) -> dict[str, Any]:
    return {
        "ok": True,
        "mode": "edge-grpc-server",
        "service": "autoemb.edge.v1.EdgeStreamService",
        "address": f"{host}:{port}",
        "rpcs": ["Connect"],
        "accepts": ["RegisterEdgeRequest", "EdgeMessage.health_report"],
        "emits": ["RegisterEdgeResponse", "CenterMessage"],
    }


def bind_generated_services(
    server: Any,
    center: InProcessEdgeStreamCenter,
    pb2_module: Any | None = None,
    pb2_grpc_module: Any | None = None,
    task_dispatcher: Any | None = None,
) -> None:
    if pb2_module is None or pb2_grpc_module is None:
        pb2_module, pb2_grpc_module = load_generated_edge_modules()

    class RegistrationServicer(pb2_grpc_module.EdgeRegistrationServiceServicer):
        def RegisterEdge(self, request, _context):
            result = center.register_edge(_register_edge_request_to_dict(request))
            return pb2_module.RegisterEdgeResponse(**result)

    class StreamServicer(pb2_grpc_module.EdgeStreamServiceServicer):
        def Connect(self, request_iterator, _context):
            for request in request_iterator:
                envelope = _edge_message_to_envelope(request)
                center._record_edge_message(envelope)
                edge_node_id = str(envelope["meta"]["edge_node_id"])
                drain_dispatcher_tasks_to_center(center, task_dispatcher, edge_node_id)
                for center_envelope in center.drain_center_messages(edge_node_id):
                    yield _center_message_to_proto(pb2_module, center_envelope)

    pb2_grpc_module.add_EdgeRegistrationServiceServicer_to_server(RegistrationServicer(), server)
    pb2_grpc_module.add_EdgeStreamServiceServicer_to_server(StreamServicer(), server)


def drain_dispatcher_tasks_to_center(
    center: InProcessEdgeStreamCenter,
    task_dispatcher: Any | None,
    edge_node_id: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    if task_dispatcher is None:
        return []
    dispatched: list[dict[str, Any]] = []
    for _ in range(limit):
        task = _dequeue_dispatcher_task(task_dispatcher)
        if task is None:
            break
        if not _task_matches_edge(task, edge_node_id):
            continue
        body_type, body = _dispatcher_task_to_center_body(task, edge_node_id)
        envelope = center.enqueue_center_message(
            session_id=str(task.get("session_id", "")),
            edge_node_id=edge_node_id,
            correlation_id=str(task.get("task_id", task.get("correlation_id", ""))),
            body_type=body_type,
            body=body,
        )
        dispatched.append(envelope)
    return dispatched


def _dequeue_dispatcher_task(task_dispatcher: Any) -> dict[str, Any] | None:
    if hasattr(task_dispatcher, "dequeue_global_nowait"):
        return task_dispatcher.dequeue_global_nowait()
    return _run_async_blocking(task_dispatcher.dequeue_global(timeout=0.001))


def _run_async_blocking(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    raise RuntimeError("Cannot synchronously drain EdgeTaskDispatcher while an event loop is running.")


def _task_matches_edge(task: dict[str, Any], edge_node_id: str) -> bool:
    target_edge = task.get("target_edge_node_id") or task.get("edge_node_id")
    return not target_edge or str(target_edge) == str(edge_node_id)


def _dispatcher_task_to_center_body(task: dict[str, Any], edge_node_id: str) -> tuple[str, dict[str, Any]]:
    if "body_type" in task and "body" in task:
        return str(task["body_type"]), dict(task["body"])

    task_type = str(task.get("type", ""))
    if task_type == "node_task":
        return "node_task", dict(task.get("body", task))
    if task_type == "fix_plan":
        return "fix_plan", dict(task.get("body", task))
    if task_type == "verification_task":
        return "verification_task", dict(task.get("body", task))

    tool_name = _dispatcher_task_to_tool_name(task)
    args = {
        key: value
        for key, value in task.items()
        if key not in {"task_id", "session_id", "type", "edge_node_id", "target_edge_node_id"}
    }
    task_id = str(task.get("task_id", ""))
    return "tool_command", {
        "tool_call_id": str(task.get("tool_call_id") or f"tc_{task_id}"),
        "task_id": task_id,
        "tool_name": tool_name,
        "args_json": json.dumps(args, ensure_ascii=False, sort_keys=True),
        "requires_approval": bool(task.get("requires_approval", _dispatcher_task_requires_approval(task))),
    }


def _dispatcher_task_to_tool_name(task: dict[str, Any]) -> str:
    task_type = str(task.get("type", ""))
    if task_type == "build":
        return "build.cmake_ninja"
    if task_type == "flash":
        return "flash.jlink"
    if task_type == "debug":
        action = str(task.get("action", "continue"))
        return {
            "reset_halt": "target.reset_halt",
            "reset_run": "target.reset_run",
            "step": "gdb.read_registers",
            "continue": "target.reset_run",
        }.get(action, "gdb.read_registers")
    if task_type == "file_list":
        return "source.search"
    if task_type == "file_content":
        return "source.read_file"
    if task_type == "file_write":
        return "source.apply_patch"
    return str(task.get("tool_name") or task_type or "tool.execute")


def _dispatcher_task_requires_approval(task: dict[str, Any]) -> bool:
    task_type = str(task.get("type", ""))
    if task_type in {"flash", "file_write"}:
        return True
    return task_type == "debug" and str(task.get("action", "")) in {"reset_halt", "reset_run"}


def load_generated_edge_modules(generated_root: Path | str = GENERATED_ROOT) -> tuple[Any, Any]:
    root = str(Path(generated_root))
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        pb2_module = importlib.import_module("autoemb.edge.v1.edge_pb2")
        pb2_grpc_module = importlib.import_module("autoemb.edge.v1.edge_pb2_grpc")
    except ModuleNotFoundError as exc:
        raise RuntimeError("Generated edge_pb2 and edge_pb2_grpc modules are required.") from exc
    return pb2_module, pb2_grpc_module


def create_edge_grpc_runtime(
    host: str = "0.0.0.0",
    port: int = 50051,
    center: InProcessEdgeStreamCenter | None = None,
    grpc_module: Any | None = None,
    bind_services: EdgeGrpcBinder | None = None,
    max_workers: int = 10,
) -> EdgeGrpcRuntime:
    if grpc_module is None:
        try:
            import grpc as grpc_module
        except ModuleNotFoundError as exc:
            raise RuntimeError("grpcio is required to start edge-grpc runtime.") from exc

    stream_center = center or InProcessEdgeStreamCenter()
    server = grpc_module.server(futures.ThreadPoolExecutor(max_workers=max_workers))
    if bind_services is None:
        bind_services = bind_generated_services
    bind_services(server, stream_center)
    server.add_insecure_port(f"{host}:{port}")
    return EdgeGrpcRuntime(server=server, center=stream_center, host=host, port=port)


def handle_connect_plan(plan: dict[str, Any], center: InProcessEdgeStreamCenter | None = None) -> dict[str, Any]:
    stream_center = center or InProcessEdgeStreamCenter()
    registration = stream_center.accept_connect_plan(plan)
    edge_node_id = str(plan["registration"]["edge_node_id"])
    accepted_messages = [
        {
            "message_id": str(message["meta"]["message_id"]),
            "correlation_id": str(message["meta"]["correlation_id"]),
            "body_type": str(message["body_type"]),
        }
        for message in plan.get("outbound_messages", [])
    ]
    return {
        **registration,
        "registered_edge_node_ids": stream_center.registered_edge_node_ids(),
        "latest_health_report": stream_center.latest_health_report(edge_node_id),
        "accepted_messages": accepted_messages,
    }


def _register_edge_request_to_dict(request: Any) -> dict[str, Any]:
    return {
        "edge_node_id": str(request.edge_node_id),
        "name": str(request.name),
        "hostname": str(request.hostname),
        "ip": str(request.ip),
        "agent_version": str(request.agent_version),
        "os_version": str(request.os_version),
        "capabilities": [str(item) for item in request.capabilities],
        "targets": [_target_device_to_dict(target) for target in request.targets],
    }


def _target_device_to_dict(target: Any) -> dict[str, Any]:
    return {
        "target_device_id": str(target.target_device_id),
        "mcu": str(target.mcu),
        "probe": str(target.probe),
        "interface": str(target.interface),
        "gdb_port": int(target.gdb_port),
        "target_voltage": str(target.target_voltage),
    }


def _edge_message_to_envelope(message: Any) -> dict[str, Any]:
    body_type = str(message.WhichOneof("body"))
    return {
        "meta": _meta_to_dict(message.meta),
        "body_type": body_type,
        "body": _message_body_to_dict(getattr(message, body_type), body_type),
    }


def _meta_to_dict(meta: Any) -> dict[str, Any]:
    return {
        "message_id": str(meta.message_id),
        "correlation_id": str(meta.correlation_id),
        "session_id": str(meta.session_id),
        "edge_node_id": str(meta.edge_node_id),
        "created_unix_ms": int(meta.created_unix_ms),
    }


def _message_body_to_dict(body: Any, body_type: str) -> dict[str, Any]:
    if body_type == "health_report":
        return {
            "edge_node_id": str(body.edge_node_id),
            "status": str(body.status),
            "available_tools": [str(item) for item in body.available_tools],
            "reported_unix_ms": int(body.reported_unix_ms),
        }
    if body_type == "task_status":
        return {
            "task_id": str(body.task_id),
            "status": str(body.status),
            "message": str(body.message),
        }
    if body_type == "tool_result":
        return {
            "tool_call_id": str(body.tool_call_id),
            "task_id": str(body.task_id),
            "success": bool(body.success),
            "output": str(body.output),
            "error": str(body.error),
            "result_json": str(body.result_json),
            "artifacts": [_artifact_to_dict(artifact) for artifact in body.artifacts],
        }
    if body_type == "evidence_report":
        return {
            "report_id": str(body.report_id),
            "task_id": str(body.task_id),
            "session_id": str(body.session_id),
            "edge_node_id": str(body.edge_node_id),
            "target_device_id": str(body.target_device_id),
            "summary": str(body.summary),
            "items": [_evidence_item_to_dict(item) for item in body.items],
            "conclusion_scope": str(body.conclusion_scope),
        }
    if body_type == "fix_result":
        return {
            "fix_plan_id": str(body.fix_plan_id),
            "session_id": str(body.session_id),
            "edge_node_id": str(body.edge_node_id),
            "success": bool(body.success),
            "changed_files": [str(item) for item in body.changed_files],
            "diff": str(body.diff),
            "build_log": str(body.build_log),
            "flash_log": str(body.flash_log),
            "error": str(body.error),
        }
    if body_type == "verification_result":
        return {
            "verification_task_id": str(body.verification_task_id),
            "session_id": str(body.session_id),
            "edge_node_id": str(body.edge_node_id),
            "success": bool(body.success),
            "items": [_evidence_item_to_dict(item) for item in body.items],
            "summary": str(body.summary),
        }
    if body_type == "audit_event":
        return {
            "audit_id": str(body.audit_id),
            "session_id": str(body.session_id),
            "action": str(body.action),
            "actor": str(body.actor),
            "payload_json": str(body.payload_json),
        }
    if body_type == "pong":
        return {"sent_unix_ms": int(body.sent_unix_ms)}
    raise ValueError(f"Unsupported EdgeMessage body type: {body_type}")


def _artifact_to_dict(artifact: Any) -> dict[str, Any]:
    return {
        "artifact_id": str(artifact.artifact_id),
        "kind": str(artifact.kind),
        "path": str(artifact.path),
        "size_bytes": int(artifact.size_bytes),
        "sha256": str(artifact.sha256),
    }


def _evidence_item_to_dict(item: Any) -> dict[str, Any]:
    return {
        "item_id": str(item.item_id),
        "kind": str(item.kind),
        "title": str(item.title),
        "value": str(item.value),
        "raw_json": str(item.raw_json),
        "source": str(item.source),
        "confidence": float(item.confidence),
    }


def _center_message_to_proto(pb2_module: Any, envelope: dict[str, Any]) -> Any:
    body_type = str(envelope["body_type"])
    meta = pb2_module.EnvelopeMeta(**dict(envelope["meta"]))
    if body_type == "node_task":
        return pb2_module.CenterMessage(meta=meta, node_task=_node_task_to_proto(pb2_module, envelope["body"]))
    if body_type == "tool_command":
        return pb2_module.CenterMessage(meta=meta, tool_command=_tool_command_to_proto(pb2_module, envelope["body"]))
    if body_type == "fix_plan":
        return pb2_module.CenterMessage(meta=meta, fix_plan=_fix_plan_to_proto(pb2_module, envelope["body"]))
    if body_type == "verification_task":
        return pb2_module.CenterMessage(
            meta=meta,
            verification_task=_verification_task_to_proto(pb2_module, envelope["body"]),
        )
    raise ValueError(f"Unsupported CenterMessage body type: {body_type}")


def _tool_command_to_proto(pb2_module: Any, body: dict[str, Any]) -> Any:
    return pb2_module.ToolCommand(
        tool_call_id=str(body["tool_call_id"]),
        task_id=str(body["task_id"]),
        tool_name=str(body["tool_name"]),
        args_json=str(body.get("args_json", "{}")),
        requires_approval=bool(body.get("requires_approval", False)),
    )


def _node_task_to_proto(pb2_module: Any, body: dict[str, Any]) -> Any:
    checklist = [pb2_module.ChecklistItem(**dict(item)) for item in body.get("checklist", [])]
    return pb2_module.NodeTask(
        task_id=str(body["task_id"]),
        session_id=str(body["session_id"]),
        edge_node_id=str(body["edge_node_id"]),
        target_device_id=str(body["target_device_id"]),
        role=str(body["role"]),
        task_type=str(body["task_type"]),
        checklist=checklist,
        required_tools=[str(item) for item in body.get("required_tools", [])],
    )


def _fix_plan_to_proto(pb2_module: Any, body: dict[str, Any]) -> Any:
    patches = [pb2_module.FilePatch(**dict(patch)) for patch in body.get("patches", [])]
    return pb2_module.FixPlan(
        fix_plan_id=str(body["fix_plan_id"]),
        session_id=str(body["session_id"]),
        target_edge_node_id=str(body["target_edge_node_id"]),
        target_device_id=str(body["target_device_id"]),
        summary=str(body["summary"]),
        patches=patches,
        verification_steps=[str(item) for item in body.get("verification_steps", [])],
        requires_approval=bool(body["requires_approval"]),
    )


def _verification_task_to_proto(pb2_module: Any, body: dict[str, Any]) -> Any:
    return pb2_module.VerificationTask(
        verification_task_id=str(body["verification_task_id"]),
        session_id=str(body["session_id"]),
        edge_node_ids=[str(item) for item in body.get("edge_node_ids", [])],
        steps=[str(item) for item in body.get("steps", [])],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autoemb-edge-grpc")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=50051)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--connect-plan-json", default="")
    args = parser.parse_args(argv)

    if args.connect_plan_json:
        plan = json.loads(Path(args.connect_plan_json).read_text(encoding="utf-8"))
        result = handle_connect_plan(plan)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["accepted"] else 1

    if args.serve:
        runtime = create_edge_grpc_runtime(host=args.host, port=args.port)
        print(json.dumps(runtime.describe(), ensure_ascii=False, indent=2))
        runtime.start()
        runtime.wait_for_termination()
        return 0

    descriptor = create_edge_grpc_server_descriptor(host=args.host, port=args.port)
    print(json.dumps(descriptor, ensure_ascii=False, indent=2))
    return 0 if descriptor["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())


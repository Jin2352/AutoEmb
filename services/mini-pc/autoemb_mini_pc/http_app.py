from __future__ import annotations

from typing import Any

from .api_service import ApiError, MiniPcApiService
from .auth import AuthService


def create_app(
    service: MiniPcApiService,
    fastapi_cls: type | None = None,
    auth_service: AuthService | None = None,
    enforce_auth: bool = True,
):
    header_default = None
    json_response_cls = None
    if fastapi_cls is None:
        try:
            from fastapi import FastAPI, Header
            from fastapi.responses import JSONResponse
        except ModuleNotFoundError as exc:
            raise RuntimeError("FastAPI is required for mini-pc-linux HTTP serving.") from exc
        fastapi_cls = FastAPI
        header_default = Header(default=None)
        json_response_cls = JSONResponse
    auth = auth_service or AuthService()

    app = fastapi_cls(title="AutoEmb Mini PC API", version="0.1.0")

    def require_auth(authorization: str | None) -> None:
        if enforce_auth:
            auth.me(authorization)

    def api_error_handler(_request, exc: ApiError):
        payload = exc.to_response()
        if json_response_cls is None:
            return payload
        return json_response_cls(status_code=400, content=payload)

    if hasattr(app, "exception_handler"):
        app.exception_handler(ApiError)(api_error_handler)

    @app.post("/api/auth/login")
    def login(payload: dict[str, str]) -> dict[str, object]:
        return auth.login(payload)

    @app.get("/api/auth/me")
    def me(authorization: str | None = header_default) -> dict[str, object]:
        return auth.me(authorization)

    @app.post("/api/auth/logout")
    def logout(authorization: str | None = header_default) -> dict[str, bool]:
        return auth.logout(authorization)

    @app.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/edge-nodes")
    def list_edge_nodes(authorization: str | None = header_default) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_edge_nodes()

    @app.get("/api/edge-nodes/{edge_node_id}")
    def get_edge_node(edge_node_id: str, authorization: str | None = header_default) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_edge_node(edge_node_id)

    @app.get("/api/target-devices")
    def list_target_devices(
        edge_node_id: str | None = None,
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_target_devices(edge_node_id)

    @app.post("/api/distributed-sessions")
    def create_distributed_session(
        payload: dict[str, Any],
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.create_distributed_session(payload)

    @app.get("/api/distributed-sessions/{session_id}")
    def get_distributed_session(session_id: str, authorization: str | None = header_default) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_distributed_session(session_id)

    @app.post("/api/distributed-sessions/{session_id}/close")
    def close_session(session_id: str, authorization: str | None = header_default) -> dict[str, bool]:
        require_auth(authorization)
        return service.close_session(session_id)

    @app.post("/api/distributed-sessions/{session_id}/agent/start")
    def start_agent(
        session_id: str,
        payload: dict[str, Any],
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.start_agent(session_id, payload)

    @app.post("/api/distributed-sessions/{session_id}/start")
    def start_session(
        session_id: str,
        payload: dict[str, Any],
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.start_agent(session_id, payload)

    @app.post("/api/distributed-sessions/{session_id}/agent/stop")
    def stop_agent(session_id: str, authorization: str | None = header_default) -> dict[str, bool]:
        require_auth(authorization)
        return service.stop_agent(session_id)

    @app.post("/api/distributed-sessions/{session_id}/agent/confirm")
    def confirm_agent(
        session_id: str,
        payload: dict[str, Any],
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.confirm_agent(session_id, payload)

    @app.get("/api/distributed-sessions/{session_id}/timeline")
    def list_timeline(session_id: str, authorization: str | None = header_default) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_timeline(session_id)

    @app.get("/api/distributed-sessions/{session_id}/uart")
    def get_uart_log(session_id: str, authorization: str | None = header_default) -> dict[str, list[dict[str, str]]]:
        require_auth(authorization)
        return service.get_uart_log(session_id)

    @app.get("/api/distributed-sessions/{session_id}/node-tasks")
    def list_node_tasks(
        session_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_node_tasks(session_id)

    @app.post("/api/distributed-sessions/{session_id}/actions/{action}")
    def run_session_action(
        session_id: str,
        action: str,
        authorization: str | None = header_default,
    ) -> dict[str, str]:
        require_auth(authorization)
        return service.run_session_action(session_id, action)

    @app.get("/api/distributed-sessions/{session_id}/breakpoints")
    def list_breakpoints(
        session_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_breakpoints(session_id)

    @app.post("/api/distributed-sessions/{session_id}/breakpoints")
    def set_breakpoint(
        session_id: str,
        payload: dict[str, Any],
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.set_breakpoint(session_id, payload)

    @app.delete("/api/distributed-sessions/{session_id}/breakpoints/{breakpoint_id}")
    def clear_breakpoint(
        session_id: str,
        breakpoint_id: int,
        authorization: str | None = header_default,
    ) -> dict[str, bool]:
        require_auth(authorization)
        return service.clear_breakpoint(session_id, breakpoint_id)

    @app.post("/api/distributed-sessions/{session_id}/debug/control")
    def run_debug_control(
        session_id: str,
        command: str,
        authorization: str | None = header_default,
    ) -> dict[str, str]:
        require_auth(authorization)
        return service.run_debug_control(session_id, command)

    @app.get("/api/distributed-sessions/{session_id}/registers")
    def get_registers(
        session_id: str,
        edge_node_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_registers(session_id, edge_node_id)

    @app.get("/api/distributed-sessions/{session_id}/backtrace")
    def get_backtrace(
        session_id: str,
        edge_node_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_backtrace(session_id, edge_node_id)

    @app.post("/api/distributed-sessions/{session_id}/ai/chat")
    def ai_chat(
        session_id: str,
        message: str,
        context: str,
        edge_node_id: str | None = None,
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.ai_chat(
            session_id,
            {"message": message, "context": context, "edge_node_id": edge_node_id},
        )

    @app.post("/api/distributed-sessions/{session_id}/ai/apply-patch")
    def apply_patch(
        session_id: str,
        patch_id: str,
        payload: dict[str, Any],
        authorization: str | None = header_default,
    ) -> dict[str, Any]:
        require_auth(authorization)
        return service.apply_patch(session_id, patch_id, payload)

    @app.get("/api/node-tasks/{task_id}")
    def get_node_task(task_id: str, authorization: str | None = header_default) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_node_task(task_id)

    @app.get("/api/distributed-sessions/{session_id}/evidence")
    def list_evidence(session_id: str, authorization: str | None = header_default) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_evidence(session_id)

    @app.get("/api/distributed-sessions/{session_id}/root-cause")
    def get_root_cause(session_id: str, authorization: str | None = header_default) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_root_cause(session_id)

    @app.get("/api/distributed-sessions/{session_id}/fix-plan")
    def get_fix_plan(session_id: str, authorization: str | None = header_default) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_fix_plan(session_id)

    @app.get("/api/distributed-sessions/{session_id}/diff")
    def get_diff(session_id: str, authorization: str | None = header_default) -> dict[str, str]:
        require_auth(authorization)
        return service.get_diff(session_id)

    @app.get("/api/distributed-sessions/{session_id}/verification")
    def get_verification(session_id: str, authorization: str | None = header_default) -> dict[str, Any]:
        require_auth(authorization)
        return service.get_verification(session_id)

    @app.get("/api/distributed-sessions/{session_id}/approvals")
    def list_approvals(
        session_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_approvals(session_id)

    @app.get("/api/distributed-sessions/{session_id}/audit")
    def list_audit_logs(
        session_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_audit_logs(session_id)

    @app.get("/api/distributed-sessions/{session_id}/edge-messages")
    def list_edge_message_envelopes(
        session_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_edge_message_envelopes(session_id)

    @app.get("/api/distributed-sessions/{session_id}/model-invocations")
    def list_model_invocations(
        session_id: str,
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.list_model_invocations(session_id)

    @app.get("/api/distributed-sessions/{session_id}/files")
    def list_files(
        session_id: str,
        path: str = "/",
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, str]]]:
        require_auth(authorization)
        return service.list_files(session_id, path)

    @app.get("/api/distributed-sessions/{session_id}/files/tree")
    def get_file_tree(
        session_id: str,
        path: str = "/",
        authorization: str | None = header_default,
    ) -> dict[str, list[dict[str, Any]]]:
        require_auth(authorization)
        return service.get_file_tree(session_id, path)

    @app.get("/api/distributed-sessions/{session_id}/files/content")
    def get_file_content(
        session_id: str,
        path: str,
        authorization: str | None = header_default,
    ) -> dict[str, str]:
        require_auth(authorization)
        return service.get_file_content(session_id, path)

    @app.put("/api/distributed-sessions/{session_id}/files/content")
    def put_file_content(
        session_id: str,
        payload: dict[str, Any],
        authorization: str | None = header_default,
    ) -> dict[str, object]:
        require_auth(authorization)
        return service.put_file_content(session_id, payload)

    @app.websocket("/ws")
    async def websocket_events(websocket):
        session_id = websocket.query_params["session_id"]
        token = websocket.query_params.get("token")
        try:
            auth.me(f"Bearer {token}" if token else None)
        except ApiError:
            await websocket.close(code=4001, reason="Authentication token is missing or invalid.")
            return
        try:
            events = service.stream_session_events(session_id, websocket.query_params.get("after_event_id"))["items"]
        except ApiError as exc:
            if exc.code == "SESSION_NOT_FOUND":
                await websocket.close(code=4004, reason="Distributed session not found.")
                return
            raise
        await websocket.accept()
        for event in events:
            await websocket.send_json(event)

    return app


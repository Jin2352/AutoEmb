from __future__ import annotations

from pathlib import Path


class NpuAgent:
    """Reserved RV1126B 3TOPS extension point.

    The NPU role is intentionally undefined for now. Keep the async interface
    available so future model/runtime work can be plugged in without changing
    Orchestrator/Coder/Debugger/Verify contracts.
    """

    def __init__(self, model_path: str | None = None) -> None:
        self.model_path = model_path
        self._detector = None
        if model_path and Path(model_path).exists():
            self._detector = object()

    @property
    def enabled(self) -> bool:
        return self._detector is not None

    async def scan_uart(self, log_path: str) -> list[dict]:
        Path(log_path).exists()
        return []

    async def should_alert(self, anomalies: list[dict]) -> dict | None:
        return None


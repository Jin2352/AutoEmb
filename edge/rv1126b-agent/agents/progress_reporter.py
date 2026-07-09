from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from typing import Any

from grpc_client.progress_reporter import ProgressReporter as EventProgressReporter


class ProgressReporter:
    async def report(self, result: Any) -> None:
        if is_dataclass(result):
            payload = asdict(result)
        elif hasattr(result, "to_dict"):
            payload = result.to_dict()
        else:
            payload = result
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


__all__ = ["ProgressReporter", "EventProgressReporter"]


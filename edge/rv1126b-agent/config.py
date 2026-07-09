from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class AgentMode(Enum):
    EDIT = "edit"
    PLAN = "plan"
    AUTO = "auto"
    GOAL = "goal"


@dataclass(frozen=True)
class Config:
    mode: str = AgentMode.AUTO.value
    goal: str = ""
    api_key: str | None = None
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-v4-pro"
    timeout_seconds: int = 60
    data_root: Path = Path("/userdata/autoemb")
    project_root: Path = Path("/userdata/autoemb/projects")
    session_root: Path = Path("/userdata/autoemb/sessions")
    cache_root: Path = Path("/userdata/autoemb/cache")
    jlink_device: str = "STM32F103C8"
    jlink_iface: str = "SWD"
    jlink_speed: int = 4000
    jlink_port: int = 2331
    skill: str | None = None
    approve_risk: bool = False
    preflight_only: bool = False
    center_url: str = ""
    edge_node_id: str = "rv1126b-local"
    target_device_id: int = 1
    session_id: str = ""

    @classmethod
    def load(cls) -> "Config":
        env_path = Path(os.environ.get("AUTOEMB_ENV", "/etc/autoemb/agent.env"))
        values: dict[str, str] = {}
        if env_path.exists():
            for raw in env_path.read_text().splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")

        def get(name: str, default: str | None = None) -> str | None:
            return os.environ.get(name, values.get(name, default))

        data_root = Path(get("AUTOEMB_DATA_ROOT", "/userdata/autoemb") or "/userdata/autoemb")
        return cls(
            mode=(get("AUTOEMB_MODE", cls.mode) or cls.mode).lower(),
            goal=get("AUTOEMB_GOAL", "") or "",
            api_key=get("DEEPSEEK_API_KEY"),
            base_url=get("DEEPSEEK_BASE_URL", get("DEEPSEEK_API_BASE", "https://api.deepseek.com")) or "https://api.deepseek.com",
            model=get("DEEPSEEK_MODEL", "deepseek-v4-pro") or "deepseek-v4-pro",
            timeout_seconds=int(get("DEEPSEEK_TIMEOUT_SECONDS", "60") or "60"),
            data_root=data_root,
            project_root=Path(get("AUTOEMB_PROJECT_ROOT", str(data_root / "projects")) or data_root / "projects"),
            session_root=Path(get("AUTOEMB_SESSION_ROOT", str(data_root / "sessions")) or data_root / "sessions"),
            cache_root=Path(get("AUTOEMB_CACHE_ROOT", str(data_root / "cache")) or data_root / "cache"),
            jlink_device=get("AUTOEMB_JLINK_DEVICE", "STM32F103C8") or "STM32F103C8",
            jlink_iface=get("AUTOEMB_JLINK_IFACE", "SWD") or "SWD",
            jlink_speed=int(get("AUTOEMB_JLINK_SPEED", "4000") or "4000"),
            jlink_port=int(get("AUTOEMB_JLINK_PORT", "2331") or "2331"),
            skill=get("AUTOEMB_SKILL"),
            approve_risk=(get("AUTOEMB_APPROVE_RISK", "false") or "false").lower() in {"1", "true", "yes"},
            preflight_only=(get("AUTOEMB_PREFLIGHT_ONLY", "false") or "false").lower() in {"1", "true", "yes"},
            center_url=get("AUTOEMB_CENTER_URL", "") or "",
            edge_node_id=get("AUTOEMB_EDGE_NODE_ID", "rv1126b-local") or "rv1126b-local",
            target_device_id=int(get("AUTOEMB_TARGET_DEVICE_ID", "1") or "1"),
            session_id=get("AUTOEMB_SESSION_ID", "") or "",
        )


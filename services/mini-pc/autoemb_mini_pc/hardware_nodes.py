from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RegisteredHardwareNode:
    edge_node_id: str
    name: str
    role: str
    hostname: str
    ip: str
    target_device_id: str
    mcu: str = "STM32F103C8"
    probe: str = "J-Link"
    interface: str = "SWD"
    gdb_port: int = 2331
    target_voltage: str = "3.3V"
    agent_version: str = "1.0.0"
    os_version: str = "Debian 12"
    sent_std_id: str = "0x123"
    filter_std_id: str = "0x123"
    capabilities: tuple[str, ...] = (
        "source.read_file",
        "source.apply_patch",
        "build.cmake_ninja",
        "flash.jlink",
        "uart.snapshot",
        "can.snapshot",
        "gpio.read",
        "gpio.write",
        "gdb.read_registers",
        "target.reset_halt",
        "target.reset_run",
    )

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "RegisteredHardwareNode":
        return cls(
            edge_node_id=str(payload["edge_node_id"]),
            name=str(payload.get("name") or payload["edge_node_id"]),
            role=str(payload["role"]),
            hostname=str(payload["hostname"]),
            ip=str(payload["ip"]),
            target_device_id=str(payload["target_device_id"]),
            mcu=str(payload.get("mcu", "STM32F103C8")),
            probe=str(payload.get("probe", "J-Link")),
            interface=str(payload.get("interface", "SWD")),
            gdb_port=int(payload.get("gdb_port", 2331)),
            target_voltage=str(payload.get("target_voltage", "3.3V")),
            agent_version=str(payload.get("agent_version", "1.0.0")),
            os_version=str(payload.get("os_version", "Debian 12")),
            sent_std_id=str(payload.get("sent_std_id", "0x123")),
            filter_std_id=str(payload.get("filter_std_id", "0x123")),
            capabilities=tuple(str(item) for item in payload.get("capabilities", cls.capabilities)),
        )


def load_hardware_nodes(config_path: Path | str) -> list[RegisteredHardwareNode]:
    path = Path(config_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [RegisteredHardwareNode.from_dict(item) for item in payload["edge_nodes"]]


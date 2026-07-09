from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any


DEFAULT_PROJECT_FILES: dict[str, str] = {
    "Core/Src/main.c": """#include "main.h"
#include "autoemb_can.h"
#include "board_config.h"
#include "debug_uart.h"

CAN_HandleTypeDef hcan;
UART_HandleTypeDef huart1;

int main(void)
{
    HAL_Init();
    SystemClock_Config();
    MX_GPIO_Init();
    MX_CAN_Init();
    MX_USART1_UART_Init();

    AutoEmb_CAN_StartSender(&hcan);
    Debug_UART_Printf(&huart1, "STM32-A ready, CAN ID=0x123\\r\\n");

    while (1)
    {
        if (Button_IsPressed())
        {
            AutoEmb_CAN_SendButtonFrame(&hcan, 1U, 0x2AU);
        }
    }
}
""",
    "Core/Src/can_receiver.c": """#include "main.h"
#include "board_config.h"

void MX_CAN_Filter_Config(CAN_HandleTypeDef *hcan)
{
    CAN_FilterTypeDef filter = {0};
    filter.FilterIdHigh = (0x321 << 5);
    HAL_CAN_ConfigFilter(hcan, &filter);
}
""",
    "Core/Inc/board_config.h": """#ifndef BOARD_CONFIG_H
#define BOARD_CONFIG_H

#define AUTOEMB_CAN_STD_ID 0x123U
#define AUTOEMB_RECEIVER_FILTER_ID 0x321U

#endif
""",
    "Core/Inc/main.h": """#ifndef MAIN_H
#define MAIN_H

#include "stm32f1xx_hal.h"

#endif
""",
}


class WorkspaceFileError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class WorkspaceFileRepository:
    files: dict[str, str]

    @classmethod
    def from_default_project(cls) -> "WorkspaceFileRepository":
        return cls(files=deepcopy(DEFAULT_PROJECT_FILES))

    def list_files(self, root: str = "/") -> list[dict[str, str]]:
        root = self._normalize_root(root)
        result = []
        for path, content in sorted(self.files.items()):
            if root and not path.startswith(f"{root}/") and path != root:
                continue
            result.append(
                {
                    "name": path.rsplit("/", 1)[-1],
                    "path": path,
                    "type": "file",
                    "content": content,
                }
            )
        return result

    def list_tree(self, root: str = "/") -> list[dict[str, Any]]:
        root = self._normalize_root(root)
        tree: dict[str, Any] = {}
        for path in sorted(self.files):
            if root and not path.startswith(f"{root}/") and path != root:
                continue
            visible_path = path[len(root) + 1 :] if root and path.startswith(f"{root}/") else path
            if not visible_path:
                continue
            parts = [part for part in visible_path.split("/") if part]
            node = tree
            prefix = root.split("/") if root else []
            prefix = [part for part in prefix if part]
            for index, part in enumerate(parts):
                full_parts = [*prefix, *parts[: index + 1]]
                full_path = "/".join(full_parts)
                is_file = index == len(parts) - 1
                if part not in node:
                    node[part] = {
                        "name": part,
                        "path": full_path,
                        "type": "file" if is_file else "dir",
                        "children": {},
                    }
                if not is_file:
                    node[part]["type"] = "dir"
                    node = node[part]["children"]
        return self._tree_nodes(tree)

    def get_content(self, path: str) -> dict[str, str]:
        normalized = self._normalize_file_path(path)
        try:
            return {"path": normalized, "content": self.files[normalized]}
        except KeyError as exc:
            raise WorkspaceFileError("FILE_NOT_FOUND", f"Workspace file not found: {normalized}") from exc

    def put_content(self, path: str, content: str) -> dict[str, object]:
        normalized = self._normalize_file_path(path)
        if normalized not in self.files:
            raise WorkspaceFileError("FILE_NOT_FOUND", f"Workspace file not found: {normalized}")
        self.files[normalized] = content
        return {"ok": True, "path": normalized}

    def upsert_content(self, path: str, content: str) -> dict[str, object]:
        normalized = self._normalize_file_path(path)
        self.files[normalized] = content
        return {"ok": True, "path": normalized}

    def _normalize_root(self, path: str) -> str:
        if path in ("", "/"):
            return ""
        return self._normalize_file_path(path).rstrip("/")

    def _normalize_file_path(self, path: str) -> str:
        normalized = path.strip().replace("\\", "/").lstrip("/")
        parts = [part for part in normalized.split("/") if part]
        if any(part == ".." for part in parts):
            raise WorkspaceFileError("FILE_PATH_INVALID", "Workspace file path must stay inside the session workspace.")
        if not parts:
            raise WorkspaceFileError("FILE_PATH_INVALID", "Workspace file path is required.")
        return "/".join(parts)

    def _tree_nodes(self, children: dict[str, Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for child in sorted(children.values(), key=lambda item: (item["type"] != "dir", item["name"])):
            node = {
                "name": child["name"],
                "path": child["path"],
                "type": child["type"],
            }
            if child["type"] == "dir":
                node["children"] = self._tree_nodes(child["children"])
            result.append(node)
        return result


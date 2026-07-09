from __future__ import annotations

import os
from pathlib import Path

from .api_service import MiniPcApiService
from .edge_stream import InProcessEdgeStreamCenter
from .hardware_nodes import load_hardware_nodes
from .http_app import create_app
from .sqlite_store import SQLiteStore


def create_default_service(profile: str = "mini-pc-linux") -> MiniPcApiService:
    if profile != "mini-pc-linux":
        raise ValueError(f"Unsupported Mini PC profile: {profile}")

    repo_root = Path(__file__).resolve().parents[3]
    config_path = Path(os.environ.get("AUTOEMB_NODE_CONFIG", repo_root / "config" / "nodes.json"))
    storage = SQLiteStore(data_dir=Path(os.environ.get("AUTOEMB_DATA_DIR", "/data/autoemb")))
    edge_stream = InProcessEdgeStreamCenter(center_node_id=os.environ.get("AUTOEMB_CENTER_NODE_ID", "mini-pc"))

    return MiniPcApiService(
        edge_nodes=load_hardware_nodes(config_path),
        edge_stream=edge_stream,
        storage=storage,
    )


def create_mini_pc_app(profile: str = "mini-pc-linux", fastapi_cls: type | None = None):
    return create_app(service=create_default_service(profile), fastapi_cls=fastapi_cls)


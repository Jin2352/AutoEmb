# AutoEmb Mini PC + RV1126B Runtime Source

AutoEmb is a distributed embedded debugging system for STM32 projects. The Mini PC runs the web UI, REST API, session state, DS V4 Pro total Agent, and gRPC center service. Each RV1126B board runs an edge Agent that connects back to the Mini PC, executes local hardware tools, and returns evidence, build, flash, debug, and verification results.

## Runtime Topology

- Mini PC: FastAPI service on `:8000`, gRPC center on `:50051`, Next.js frontend on `:3000`.
- RV1126B Node A: controls STM32-A button/CAN transmitter through UART, SocketCAN, J-Link, and GDB.
- RV1126B Node B: controls STM32-B CAN receiver/LED firmware through UART, SocketCAN, J-Link, and GDB.
- DS V4 Pro: called by the Mini PC total Agent for cross-node diagnosis, root-cause analysis, and fix planning.

## Main Source Directories

- `app/`, `components/`, `lib/`: frontend workspace and dashboard.
- `services/mini-pc/`: Mini PC API, task dispatcher, gRPC center, session state, DS V4 Pro model runtime.
- `edge/rv1126b-agent/`: RV1126B edge Agent, tool registry, GDB/J-Link integration, file/build/debug tools, gRPC client loop.
- `contracts/proto/`: Mini PC/RV gRPC protocol.
- `config/nodes.json`: production edge-node registry.
- `deploy/`: Linux systemd and environment templates.

## Mini PC Startup

```bash
cd /opt/autoemb
python3 -m venv .venv
. .venv/bin/activate
pip install -r services/mini-pc/requirements.txt
export PYTHONPATH=/opt/autoemb/services/mini-pc
export AUTOEMB_PROFILE=mini-pc-linux
export AUTOEMB_NODE_CONFIG=/opt/autoemb/config/nodes.json
export DEEPSEEK_API_KEY=<ds-v4-pro-api-key>
uvicorn autoemb_mini_pc.main:create_mini_pc_app --factory --host 0.0.0.0 --port 8000
```

Start the gRPC center in a second service process:

```bash
python -m autoemb_mini_pc.edge_grpc --serve --host 0.0.0.0 --port 50051
```

## RV1126B Agent Startup

```bash
cd /userdata/autoemb/rv1126b-agent
python3 -m venv /userdata/autoemb/.venv
. /userdata/autoemb/.venv/bin/activate
pip install -e .
export AUTOEMB_CENTER_URL=grpc://192.168.43.40:50051
export AUTOEMB_EDGE_NODE_ID=rv1126b-receiver-b
export AUTOEMB_DATA_ROOT=/userdata/autoemb
export DEEPSEEK_API_KEY=<ds-v4-pro-api-key>
python main.py --center-url "$AUTOEMB_CENTER_URL" --edge-node-id "$AUTOEMB_EDGE_NODE_ID" --approve-risk
```

The Agent registers itself to the Mini PC, reports health, listens for center tasks, executes local tools, and streams results back over gRPC.

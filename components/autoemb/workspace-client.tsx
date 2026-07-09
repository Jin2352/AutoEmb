"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Cpu,
  Flashlight,
  Hammer,
  Play,
  RotateCcw,
  SendToBack,
  SkipForward,
  Square,
} from "lucide-react";

import AgentPanel, { type AgentEventItem } from "@/components/autoemb/agent-panel";
import UartConsole from "@/components/autoemb/uart-console";
import { Button } from "@/components/ui/button";
import ComponentFileViewer, { type ApiComponent } from "@/components/ui/file-viewer";
import { ModalDialog } from "@/components/ui/modal-dialog";
import { apiClient } from "@/lib/api/client";
import type { Breakpoint, FileNode, UartLine, WsEvent } from "@/lib/api/types";
import { hardwareEdgeNodes, hardwareProjectFiles } from "@/lib/hardware-defaults";
import type { EdgeNode } from "@/lib/types";

interface WorkspaceClientProps {
  sessionId: string;
}

const highRiskActions = new Set(["flash", "reset"]);
const actionLabel: Record<string, string> = {
  build: "鏋勫缓",
  flash: "鐑у綍",
  continue: "杩愯",
  reset: "澶嶄綅",
  step: "鍗曟鎵ц",
};

const actionStatusLabel: Record<string, string> = {
  running: "杩愯涓?,
  succeeded: "宸插畬鎴?,
};

const emptyGeneratedProject: ApiComponent = {
  name: "鏂伴」鐩?,
  version: "",
  files: [],
};

function flattenFiles(nodes: FileNode[]): { path: string; content?: string }[] {
  const result: { path: string; content?: string }[] = [];
  const walk = (list: FileNode[]) => {
    for (const node of list) {
      const content = (node as FileNode & { content?: string }).content;
      if (node.type === "file") result.push({ path: node.path, content });
      if (node.children) walk(node.children);
    }
  };
  walk(nodes);
  return result;
}

function objectValue(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

function normalizedAgentItem(event: WsEvent, evType: string): AgentEventItem {
  const payload = objectValue(event.payload) ?? {};
  const nestedPayload = objectValue(payload.payload) ?? objectValue(payload.payload_json);
  const effectivePayload = nestedPayload ?? payload;
  const message =
    event.message ??
    (typeof payload.message === "string" ? payload.message : undefined) ??
    (typeof effectivePayload.message === "string" ? effectivePayload.message : undefined) ??
    "";
  const occurredAt =
    (typeof payload.occurred_at === "string" ? payload.occurred_at : undefined) ??
    (typeof effectivePayload.occurred_at === "string" ? effectivePayload.occurred_at : undefined) ??
    new Date().toISOString();

  return {
    id: `ws-${evType}-${Date.now()}-${Math.random()}`,
    type: evType,
    message,
    payload: effectivePayload,
    occurredAt,
  };
}

export default function WorkspaceClient({ sessionId }: WorkspaceClientProps) {
  const router = useRouter();
  const [edgeNodes, setEdgeNodes] = React.useState<EdgeNode[]>([]);
  const [selectedNodeId, setSelectedNodeId] = React.useState<string>("");
  const [agentRunning, setAgentRunning] = React.useState(false);
  const [agentEvents, setAgentEvents] = React.useState<AgentEventItem[]>([]);
  const [pendingConfirm, setPendingConfirm] = React.useState<{ tool_call_id: string; message: string } | null>(null);
  const [uartLines, setUartLines] = React.useState<UartLine[]>([]);
  const [breakpoints, setBreakpoints] = React.useState<Breakpoint[]>([]);
  const [fileComponent, setFileComponent] = React.useState<ApiComponent>(emptyGeneratedProject);
  const [pendingAction, setPendingAction] = React.useState<string | null>(null);
  const [actionResult, setActionResult] = React.useState<string | null>(null);

  React.useEffect(() => {
    apiClient
      .getEdgeNodes()
      .then((nodes) => {
        setEdgeNodes(nodes);
        if (nodes.length > 0) setSelectedNodeId((previous) => previous || nodes[0].id);
      })
      .catch(() => {
        setEdgeNodes(hardwareEdgeNodes);
        setSelectedNodeId((previous) => previous || hardwareEdgeNodes[0]?.id || "");
      });
  }, []);

  React.useEffect(() => {
    apiClient
      .getTimeline(sessionId)
      .then((items) => {
        setAgentEvents(
          items.map((item, index) => ({
            id: `hist-${index}-${item.type}`,
            type: item.type,
            message: item.message,
            payload: item.payload,
            occurredAt: item.occurred_at,
          })),
        );
      })
      .catch(() => {});

    apiClient.getUartLog(sessionId).then(setUartLines).catch(() => {});
    apiClient.getBreakpoints(sessionId).then(setBreakpoints).catch(() => {});
    apiClient
      .getFiles(sessionId, "/")
      .then((files) => {
        if (files.length > 0) {
          setFileComponent({
            name: "project",
            version: sessionId,
            files: flattenFiles(files),
          });
        }
      })
      .catch(() => {});
  }, [sessionId]);

  React.useEffect(() => {
    const ws = apiClient.connectWebSocket(sessionId);

    ws.onEvent((event: WsEvent) => {
      const evType = event.event ?? event.type ?? "";
      const payload = objectValue(event.payload) ?? {};

      if (evType.startsWith("agent_")) {
        const item = normalizedAgentItem(event, evType);
        setAgentEvents((previous) => [...previous, item]);

        if (evType === "agent_completed" || evType === "agent_error" || evType === "agent_stopped") {
          setAgentRunning(false);
        }
        if (evType === "agent_confirm_required") {
          setPendingConfirm({
            tool_call_id: (payload.tool_call_id as string) ?? "",
            message:
              (event.message as string | undefined) ??
              (payload.message as string | undefined) ??
              "High-risk operation needs approval",
          });
        }
      }

      if (evType === "uart_line") {
        setUartLines((previous) => [
          ...previous,
          {
            timestamp: (payload.timestamp as string) ?? new Date().toISOString(),
            text: (payload.text as string) ?? (payload.message as string) ?? "",
          },
        ]);
      }

      if (evType === "device_status") {
        setEdgeNodes((previous) =>
          previous.map((node) =>
            node.id === (payload.edge_node_id as string)
              ? { ...node, status: (payload.status as EdgeNode["status"]) ?? node.status }
              : node,
          ),
        );
      }
    });

    return () => ws.close();
  }, [sessionId]);

  const allNodes = edgeNodes.length > 0 ? edgeNodes : hardwareEdgeNodes;
  const currentNode = allNodes.find((node) => node.id === selectedNodeId) ?? allNodes[0];

  const executeAction = async (action: string) => {
    setActionResult(null);
    try {
      let result: { task_id: string; status: string };
      switch (action) {
        case "build":
          result = await apiClient.build(sessionId);
          break;
        case "flash":
          result = await apiClient.flash(sessionId);
          break;
        case "continue":
          result = await apiClient.debugContinue(sessionId);
          break;
        case "reset":
          result = await apiClient.debugReset(sessionId);
          break;
        case "step":
          result = await apiClient.debugStep(sessionId);
          break;
        default:
          return;
      }
      const label = actionLabel[action] ?? action;
      const status = actionStatusLabel[result.status] ?? result.status;
      setActionResult(`${label}锛?{status}`);
    } catch (err) {
      setActionResult(`${action} failed: ${err instanceof Error ? err.message : "unknown"}`);
    }
    setPendingAction(null);
  };

  const handleActionClick = (action: string) => {
    if (highRiskActions.has(action)) setPendingAction(action);
    else executeAction(action);
  };

  const handleSendGoal = async (goal: string, mode: string) => {
    try {
      await apiClient.agentStart(sessionId, goal, mode);
      setAgentRunning(true);
      setAgentEvents((previous) => [
        ...previous,
        {
          id: `goal-${Date.now()}`,
          type: "agent_started",
          message: goal,
          payload: { goal, mode },
          occurredAt: new Date().toISOString(),
        },
      ]);
    } catch (err) {
      setAgentEvents((previous) => [
        ...previous,
        {
          id: `error-${Date.now()}`,
          type: "agent_error",
          message: `Start failed: ${err instanceof Error ? err.message : "unknown"}`,
          payload: null,
          occurredAt: new Date().toISOString(),
        },
      ]);
    }
  };

  const handleStopAgent = async () => {
    try {
      await apiClient.agentStop(sessionId);
    } catch {}
    setAgentRunning(false);
  };

  const handleConfirm = async (toolCallId: string, approved: boolean) => {
    try {
      await apiClient.agentConfirm(sessionId, toolCallId, approved);
    } catch {}
    setPendingConfirm(null);
  };

  const handleProjectGenerated = React.useCallback(() => {
    setFileComponent(hardwareProjectFiles);
  }, []);

  const handleBackToDashboard = async () => {
    try {
      await apiClient.closeSession(sessionId);
    } catch {}
    router.push("/dashboard");
  };

  const handleFileLineClick = async (file: string, line: number) => {
    const existing = breakpoints.find((breakpoint) => breakpoint.file === file && breakpoint.line === line);
    if (existing) {
      try {
        await apiClient.clearBreakpoint(sessionId, existing.id);
        setBreakpoints((previous) => previous.filter((breakpoint) => breakpoint.id !== existing.id));
      } catch {}
      return;
    }

    try {
      const breakpoint = await apiClient.setBreakpoint(sessionId, file, line);
      setBreakpoints((previous) => [...previous, breakpoint]);
    } catch {}
  };

  return (
    <main className="flex h-screen flex-col overflow-hidden bg-slate-50 text-slate-950">
      <header className="flex h-14 shrink-0 items-center justify-between border-b bg-white px-4">
        <div className="flex items-center gap-4">
          <button type="button" className="flex items-center gap-2" onClick={handleBackToDashboard}>
            <span className="flex size-8 items-center justify-center rounded-md bg-blue-600 text-white">
              <Cpu className="size-4" />
            </span>
            <span className="font-semibold">AutoEmb Workspace</span>
          </button>
          <div className="hidden h-6 w-px bg-slate-200 md:block" />
          <select
            value={currentNode?.id ?? ""}
            onChange={(event) => setSelectedNodeId(event.target.value)}
            className="hidden rounded-md border bg-white px-3 py-1.5 text-sm text-slate-700 outline-none focus:ring-2 focus:ring-blue-200 md:block"
          >
            {allNodes.map((node) => (
              <option key={node.id} value={node.id}>
                {node.name}
              </option>
            ))}
          </select>
          <div className="hidden items-center gap-2 text-xs text-slate-500 lg:flex">
            <span className="size-2 rounded-full bg-emerald-500" />
            {currentNode?.target.mcu ?? "STM32"} / {currentNode?.target.interface ?? "SWD"}
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <Button variant="ghost" size="sm" onClick={() => handleActionClick("build")}>
            <Hammer className="mr-1 size-3.5" /> Build
          </Button>
          <Button variant="ghost" size="sm" onClick={() => handleActionClick("flash")}>
            <Flashlight className="mr-1 size-3.5" /> Flash
          </Button>
          <Button variant="ghost" size="sm" onClick={() => handleActionClick("continue")}>
            <Play className="mr-1 size-3.5" /> Run
          </Button>
          <Button variant="ghost" size="sm" onClick={() => handleActionClick("reset")}>
            <RotateCcw className="mr-1 size-3.5" /> Reset
          </Button>
          <Button variant="ghost" size="sm" onClick={() => handleActionClick("step")}>
            <SkipForward className="mr-1 size-3.5" /> Step
          </Button>
          {agentRunning && (
            <Button variant="outline" size="sm" onClick={handleStopAgent} className="text-red-600">
              <Square className="mr-1 size-3" /> Stop
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={handleBackToDashboard}>
            <SendToBack className="mr-1 size-3.5" /> Dashboard
          </Button>
        </div>
      </header>

      {actionResult && (
        <div className="shrink-0 border-b bg-white px-4 py-2">
          <div className="mx-auto max-w-[1520px] rounded-md bg-slate-100 px-3 py-1.5 text-xs text-slate-600">
            {actionResult}
          </div>
        </div>
      )}

      <div className="mx-auto flex min-h-0 w-full max-w-[1520px] flex-1 gap-3 overflow-hidden px-4 py-3">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3">
          <div className="min-h-0 flex-[2] overflow-hidden rounded-lg border bg-white">
            <ComponentFileViewer
              component={fileComponent}
              breakpoints={breakpoints}
              onLineClick={handleFileLineClick}
              onSaveFile={async (path, content) => {
                await apiClient.putFileContent(sessionId, path, content);
              }}
            />
          </div>
          <div className="min-h-0 flex-1 overflow-hidden rounded-lg border bg-white">
            <UartConsole sessionId={sessionId} lines={uartLines} />
          </div>
        </div>

        <div className="h-full min-h-0 w-[460px] shrink-0">
          <AgentPanel
            sessionId={sessionId}
            events={agentEvents}
            isRunning={agentRunning}
            onSendGoal={handleSendGoal}
            onStop={handleStopAgent}
            onConfirm={handleConfirm}
            pendingConfirm={pendingConfirm}
            onProjectGenerated={handleProjectGenerated}
          />
        </div>
      </div>

      <ModalDialog
        open={Boolean(pendingAction)}
        onOpenChange={(open) => !open && setPendingAction(null)}
        title={`纭${pendingAction ? actionLabel[pendingAction] ?? pendingAction : "鎿嶄綔"}`}
        description="楂橀闄╂搷浣滈渶瑕佺‘璁ゅ悗鎵ц銆?
        confirmText={`鎵ц${pendingAction ? actionLabel[pendingAction] ?? pendingAction : ""}`}
        cancelText="鍙栨秷"
        confirmVariant={pendingAction === "flash" ? "destructive" : "default"}
        onConfirm={() => pendingAction && executeAction(pendingAction)}
      >
        <div className="space-y-3 text-sm">
          <p>璇ユ搷浣滀細浣滅敤浜庡綋鍓嶇洰鏍囨澘锛岃纭浼氳瘽銆佺洰鏍囪姱鐗囧拰鎿嶄綔绫诲瀷鏃犺銆?/p>
          <div className="rounded-md bg-secondary p-3 font-mono text-xs">
            session_id={sessionId}
            <br />
            action={pendingAction ? actionLabel[pendingAction] ?? pendingAction : ""}
          </div>
        </div>
      </ModalDialog>
    </main>
  );
}


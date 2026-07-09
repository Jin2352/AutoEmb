"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  ArrowRight,
  Cable,
  CheckCircle2,
  Cpu,
  Info,
  PlugZap,
  Search,
  ShieldCheck,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ModalDialog } from "@/components/ui/modal-dialog";
import { apiClient } from "@/lib/api/client";
import type { EdgeNode } from "@/lib/types";

type PinDetail = {
  peripheral: string;
  bus: string;
  pins: string;
  purpose: string;
  status: string;
};

const defaultProject = {
  name: "Dual CAN Button LED Runtime",
  nameZh: "双节点 CAN 按键点灯运行工程",
  description: "STM32-A sends a CAN frame on button press; STM32-B receives it and drives an LED.",
  descriptionZh: "A 节点按键触发 CAN 发送，B 节点接收 0x123 测试帧后驱动 LED 点亮，用于排查 CAN Filter 与收发链路。",
};
const defaultPinDetails: PinDetail[] = [
  {
    peripheral: "按键输入",
    bus: "GPIO",
    pins: "PA0",
    purpose: "A 节点按键触发发送 0x123 测试帧",
    status: "ready",
  },
  {
    peripheral: "CAN1 总线",
    bus: "CAN1",
    pins: "PA11 / RX, PA12 / TX",
    purpose: "A/B 节点收发 500 kbps CAN 测试帧",
    status: "configured",
  },
  {
    peripheral: "状态 LED",
    bus: "GPIO",
    pins: "PC13",
    purpose: "B 节点接收匹配帧后点亮",
    status: "configured",
  },
  {
    peripheral: "J-Link SWD 调试",
    bus: "SWD",
    pins: "PA13 / SWDIO, PA14 / SWCLK, NRST",
    purpose: "烧录、复位和调试 STM32F103C8",
    status: "ready",
  },
  {
    peripheral: "USART1 调试日志",
    bus: "USART1",
    pins: "PA9 / TX, PA10 / RX",
    purpose: "输出按键触发、CAN TX/RX 和 LED 状态日志",
    status: "ready",
  },
];

const statusLabels: Record<string, string> = {
  online: "在线",
  offline: "离线",
  ready: "就绪",
  configured: "已配置",
  skipped: "已跳过",
  not_tested: "未验证",
  locked: "已锁定",
};

function statusVariant(status: string) {
  if (status === "ready" || status === "configured" || status === "online") return "success";
  if (status === "skipped" || status === "not_tested") return "warning";
  if (status === "offline") return "destructive";
  return "secondary";
}

function displayStatus(status: string) {
  return statusLabels[status] ?? status.replaceAll("_", " ");
}

function getProjectInfo(edge: EdgeNode | null) {
  const raw = edge as (EdgeNode & {
    project?: Partial<typeof defaultProject>;
    project_name?: string;
    project_description?: string;
  }) | null;

  return {
    name: raw?.project?.name ?? raw?.project_name ?? defaultProject.name,
    nameZh: raw?.project?.nameZh ?? defaultProject.nameZh,
    description: raw?.project?.description ?? raw?.project_description ?? defaultProject.description,
    descriptionZh: raw?.project?.descriptionZh ?? defaultProject.descriptionZh,
  };
}

function getPinDetails(edge: EdgeNode | null): PinDetail[] {
  const raw = edge as (EdgeNode & { pinDetails?: PinDetail[]; pin_details?: PinDetail[] }) | null;
  return raw?.pinDetails ?? raw?.pin_details ?? defaultPinDetails;
}

function isOnline(edge: EdgeNode) {
  return edge.status === "online";
}

export default function DashboardClient() {
  const router = useRouter();
  const [edgeNodes, setEdgeNodes] = React.useState<EdgeNode[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [selectedNodes, setSelectedNodes] = React.useState<string[]>([]);
  const [detailsNode, setDetailsNode] = React.useState<EdgeNode | null>(null);
  const [creating, setCreating] = React.useState(false);
  const [createError, setCreateError] = React.useState<string | null>(null);

  React.useEffect(() => {
    apiClient
      .getEdgeNodes()
      .then((nodes) => {
        setEdgeNodes(nodes);
        if (nodes.length > 0) setSelectedNodes([nodes[0].id]);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.message ?? "边缘节点加载失败");
        setLoading(false);
      });
  }, []);

  const selectedEdges = edgeNodes.filter((edge) => selectedNodes.includes(edge.id));
  const primaryNodeId = selectedNodes[0] ?? edgeNodes[0]?.id ?? "";
  const primaryNode = edgeNodes.find((edge) => edge.id === primaryNodeId) ?? edgeNodes[0] ?? null;
  const project = getProjectInfo(primaryNode);

  const toggleNode = (edge: EdgeNode) => {
    if (!edge.selectable) return;
    setSelectedNodes((current) =>
      current.includes(edge.id) ? current.filter((id) => id !== edge.id) : [...current, edge.id],
    );
  };

  const handleCreateSession = async () => {
    if (creating || selectedNodes.length === 0) return;
    setCreating(true);
    setCreateError(null);
    try {
      const session = await apiClient.createSession({
        edgeNodeIds: selectedNodes,
        primaryEdgeNodeId: primaryNodeId,
        mode: "goal",
      });
      router.push(`/workspace/${encodeURIComponent(session.session_id)}`);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "工作区创建失败");
      setCreating(false);
    }
  };

  if (loading) {
    return (
      <main className="flex h-screen items-center justify-center bg-slate-50">
        <div className="flex items-center gap-3 text-sm text-slate-500">
          <Activity className="size-4 animate-pulse text-blue-600" />
          正在加载边缘节点...
        </div>
      </main>
    );
  }

  if (error && edgeNodes.length === 0) {
    return (
      <main className="flex h-screen flex-col items-center justify-center gap-3 bg-slate-50 px-6">
        <p className="font-medium text-destructive">边缘节点加载失败</p>
        <p className="text-sm text-muted-foreground">{error}</p>
        <Button variant="outline" onClick={() => window.location.reload()}>
          重试
        </Button>
      </main>
    );
  }

  return (
    <main className="min-h-screen overflow-hidden bg-slate-50 px-6 py-6 text-slate-950">
      <div className="mx-auto flex h-[calc(100vh-48px)] max-w-[1440px] flex-col">
        <header className="flex shrink-0 flex-col justify-between gap-4 border-b border-slate-200 pb-5 md:flex-row md:items-end">
          <div>
            <button
              type="button"
              onClick={() => router.push("/")}
              className="mb-5 flex items-center gap-3 text-left"
            >
              <span className="flex size-9 items-center justify-center rounded-lg bg-blue-600 text-white">
                <Cpu className="size-5" />
              </span>
              <span className="text-xl font-semibold tracking-normal">AutoEmb</span>
            </button>
            <h1 className="text-3xl font-semibold tracking-normal">边缘节点控制台</h1>
            <p className="mt-2 text-sm text-slate-500">
              选择要接入的 Linux 边缘节点，确认板端项目和调试资源后再进入工作区。
            </p>
          </div>
        </header>

        <div className="grid min-h-0 flex-1 gap-5 pt-5 lg:grid-cols-[minmax(0,1fr)_390px]">
          <section className="min-h-0 overflow-auto rounded-lg border bg-white">
            <div className="flex items-center justify-between border-b px-5 py-4">
              <div>
                <h2 className="text-base font-semibold">可用节点</h2>
                <p className="mt-1 text-xs text-slate-500">选择要接入的边缘节点，进入对应工作区。</p>
              </div>
              <div className="hidden items-center gap-2 rounded-md border bg-slate-50 px-3 py-2 text-xs text-slate-500 sm:flex">
                <Search className="size-3.5" />
                仅显示 Linux 边缘端
              </div>
            </div>

            <div className="grid gap-3 p-4 xl:grid-cols-2">
              {edgeNodes.map((edge) => {
                const selected = selectedNodes.includes(edge.id);
                const nodeProject = getProjectInfo(edge);
                return (
                  <button
                    key={edge.id}
                    type="button"
                    onClick={() => toggleNode(edge)}
                    className={`rounded-lg border p-4 text-left transition ${
                      selected
                        ? "border-blue-500 bg-blue-50/60 shadow-sm"
                        : "border-slate-200 bg-white hover:border-blue-200 hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-4">
                      <div className="flex min-w-0 gap-3">
                        <span className="flex size-11 shrink-0 items-center justify-center rounded-lg border bg-white text-blue-600">
                          <Cpu className="size-5" />
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-base font-semibold text-slate-950">{edge.name}</span>
                          <span className="mt-1 block truncate text-xs text-slate-500">
                            {edge.hostname || edge.ip || edge.id}
                          </span>
                        </span>
                      </div>
                      <Badge variant={isOnline(edge) ? "default" : "secondary"} className="shrink-0">
                        {displayStatus(edge.status)}
                      </Badge>
                    </div>

                    <div className="mt-4 rounded-md border bg-white/75 p-3">
                      <div className="flex items-center gap-2 text-sm font-medium text-slate-900">
                        <ShieldCheck className="size-4 text-emerald-600" />
                        {nodeProject.nameZh}
                      </div>
                      <p className="mt-2 text-sm leading-6 text-slate-600">
                        {nodeProject.descriptionZh}
                      </p>
                    </div>

                    <div className="mt-4 grid grid-cols-3 gap-3 text-xs">
                      <div>
                        <span className="block text-slate-400">MCU</span>
                        <span className="mt-1 block font-medium text-slate-700">{edge.target.mcu}</span>
                      </div>
                      <div>
                        <span className="block text-slate-400">调试器</span>
                        <span className="mt-1 block font-medium text-slate-700">{edge.target.probe}</span>
                      </div>
                      <div>
                        <span className="block text-slate-400">电压</span>
                        <span className="mt-1 block font-medium text-slate-700">{edge.target.target_voltage}</span>
                      </div>
                    </div>

                    <div className="mt-4 flex items-center justify-between">
                      <span className="flex items-center gap-1.5 text-xs text-slate-500">
                        <PlugZap className="size-3.5" />
                        {edge.peripherals.length} 个外设
                      </span>
                      {selected && (
                        <span className="flex items-center gap-1.5 text-xs font-medium text-blue-700">
                          <CheckCircle2 className="size-3.5" />
                          已选
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </section>

          <aside className="flex min-h-0 flex-col rounded-lg border bg-white">
            <div className="border-b p-5">
              <h2 className="text-base font-semibold">当前节点</h2>
              <p className="mt-1 text-xs text-slate-500">确认项目背景、调试接口和启动参数。</p>
            </div>
            <div className="min-h-0 flex-1 overflow-auto p-5">
              {primaryNode ? (
                <div className="space-y-4">
                  <div className="rounded-lg border bg-slate-50 p-4">
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate font-semibold">{primaryNode.name}</p>
                        <p className="mt-1 truncate text-xs text-slate-500">{primaryNode.hostname || primaryNode.ip}</p>
                      </div>
                      <Badge variant={statusVariant(primaryNode.status)}>{displayStatus(primaryNode.status)}</Badge>
                    </div>
                  </div>

                  <div className="rounded-lg border p-4">
                    <div className="flex items-center gap-2 text-sm font-semibold">
                      <Info className="size-4 text-blue-600" />
                      关联项目
                    </div>
                    <p className="mt-3 text-base font-semibold">{project.nameZh}</p>
                    <p className="mt-3 text-sm leading-6 text-slate-600">
                      {project.descriptionZh}
                    </p>
                  </div>

                  <div className="rounded-lg border p-4">
                    <div className="grid grid-cols-[92px_1fr] gap-y-2 text-sm">
                      <span className="text-slate-500">MCU</span>
                      <span className="font-medium">{primaryNode.target.mcu}</span>
                      <span className="text-slate-500">调试接口</span>
                      <span className="font-medium">{primaryNode.target.probe} / {primaryNode.target.interface}</span>
                      <span className="text-slate-500">GDB 端口</span>
                      <span className="font-medium">{primaryNode.target.gdb_port}</span>
                    </div>
                  </div>

                  <Button
                    variant="outline"
                    className="w-full justify-between"
                    onClick={() => setDetailsNode(primaryNode)}
                  >
                    <span className="flex items-center gap-2">
                      <Cable className="size-4" />
                      外设引脚与连接详情
                    </span>
                    <ArrowRight className="size-4" />
                  </Button>

                  <div className="rounded-lg border p-4">
                    <h3 className="text-sm font-semibold">已选节点</h3>
                    <div className="mt-3 space-y-2">
                      {selectedEdges.map((edge) => (
                        <div key={edge.id} className="flex items-center justify-between gap-3 text-sm">
                          <span className="truncate">{edge.name}</span>
                          <Badge variant={edge.status === "online" ? "default" : "secondary"}>
                            {displayStatus(edge.status)}
                          </Badge>
                        </div>
                      ))}
                    </div>
                  </div>

                  {createError && <p className="text-xs text-destructive">{createError}</p>}
                </div>
              ) : (
                <p className="text-sm text-slate-500">
                  {edgeNodes.length === 0
                    ? "当前没有在线节点，请检查边缘端连接。"
                    : "请选择一个在线节点继续。"}
                </p>
              )}
            </div>
            <div className="border-t p-5">
              <Button className="h-11 w-full gap-2" disabled={selectedNodes.length === 0 || creating} onClick={handleCreateSession}>
                {creating ? "正在创建工作区..." : "进入工作区"}
                <ArrowRight className="size-4" />
              </Button>
            </div>
          </aside>
        </div>
      </div>

      <ModalDialog
        open={Boolean(detailsNode)}
        onOpenChange={(open) => !open && setDetailsNode(null)}
        title={`${detailsNode?.name ?? "边缘节点"} 外设引脚`}
        description="根据当前项目整理出的 STM32 外设连接关系。"
        cancelText="关闭"
      >
        <div className="space-y-5">
          <div className="grid gap-3">
            {detailsNode?.peripherals.map((item) => (
              <div key={`${item.type}-${item.label}`} className="rounded-lg border p-3">
                <div className="flex items-center justify-between gap-3">
                  <div className="font-medium">{item.label}</div>
                  <Badge variant={statusVariant(item.status)}>{displayStatus(item.status)}</Badge>
                </div>
                <p className="mt-1 text-sm leading-6 text-muted-foreground">{item.detail}</p>
              </div>
            ))}
          </div>

          <div className="overflow-hidden rounded-lg border">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-medium">外设</th>
                  <th className="px-3 py-2 font-medium">总线</th>
                  <th className="px-3 py-2 font-medium">STM32 引脚</th>
                  <th className="px-3 py-2 font-medium">用途</th>
                  <th className="px-3 py-2 font-medium">状态</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {getPinDetails(detailsNode).map((item) => (
                  <tr key={`${item.peripheral}-${item.pins}`}>
                    <td className="px-3 py-3 font-medium text-slate-800">{item.peripheral}</td>
                    <td className="px-3 py-3 text-slate-600">{item.bus}</td>
                    <td className="px-3 py-3 font-mono text-xs text-slate-700">{item.pins}</td>
                    <td className="px-3 py-3 text-slate-600">{item.purpose}</td>
                    <td className="px-3 py-3">
                      <Badge variant={statusVariant(item.status)}>{displayStatus(item.status)}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

        </div>
      </ModalDialog>
    </main>
  );
}



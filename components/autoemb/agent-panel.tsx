"use client";

import * as React from "react";
import {
  CircleDot,
  Loader2,
  Send,
  ShieldAlert,
  Square,
  TerminalSquare,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ModalDialog } from "@/components/ui/modal-dialog";

export interface AgentEventItem {
  id: string;
  type: string;
  message: string;
  payload: Record<string, unknown> | null;
  occurredAt: string | null;
}

interface AgentPanelProps {
  sessionId: string;
  events: AgentEventItem[];
  isRunning: boolean;
  onSendGoal: (goal: string, mode: string) => void;
  onStop: () => void;
  onConfirm?: (toolCallId: string, approved: boolean) => void;
  pendingConfirm?: { tool_call_id: string; message: string } | null;
  onProjectGenerated?: () => void;
}

type ChatStatus = "pending" | "running" | "success" | "warning" | "error";
type ChatRole = "user" | "agent";
type ActionKind = "advance" | "detail" | "confirm" | "secondary";

interface ChatAction {
  id: string;
  label: string;
  kind: ActionKind;
  target?: string;
}

interface ChatMessage {
  id: string;
  role: ChatRole;
  stage: string;
  status?: ChatStatus;
  content: string;
  summary?: string[];
  actions?: ChatAction[];
}

interface DelayOptions {
  initialDelay?: number;
  interval?: number;
  itemDelays?: number[];
  thinkingText?: string;
}

const defaultPrompt = "甯垜渚濇嵁鏉跨鐜版湁鐨凩ED鐢熸垚涓€涓祦姘寸伅椤圭洰";
const DEFAULT_THINKING_TEXT = "鎬?Agent 姝ｅ湪鎬濊€冧笅涓€姝?..";
const DEFAULT_INITIAL_DELAY_MS = 1200;
const DEFAULT_CARD_INTERVAL_MS = 1800;
const PROJECT_GENERATION_REVEAL_DELAY_MS = 1500;

const statusLabel: Record<ChatStatus, string> = {
  pending: "寰呯‘璁?,
  running: "鐢熸垚涓?,
  success: "瀹屾垚",
  warning: "闇€纭",
  error: "寮傚父",
};

const statusClass: Record<ChatStatus, string> = {
  pending: "border-slate-200 bg-slate-100 text-slate-600",
  running: "border-cyan-200 bg-cyan-50 text-cyan-700",
  success: "border-emerald-200 bg-emerald-50 text-emerald-700",
  warning: "border-amber-200 bg-amber-50 text-amber-700",
  error: "border-red-200 bg-red-50 text-red-700",
};

const messageChromeClass: Record<ChatStatus, string> = {
  pending: "border-slate-200 border-l-slate-400 bg-white",
  running: "border-cyan-200 border-l-cyan-500 bg-cyan-50/35",
  success: "border-emerald-200 border-l-emerald-500 bg-emerald-50/30",
  warning: "border-amber-200 border-l-amber-500 bg-amber-50/35",
  error: "border-red-200 border-l-red-500 bg-red-50/35",
};

const detailContent: Record<string, { title: string; description: string; content: string }> = {
  led_pins: {
    title: "鏉跨 LED 璧勬簮",
    description: "鏍规嵁鐜版湁鏉跨 LED 璧勬簮鏁寸悊鍑虹殑 GPIO 鏄犲皠銆?,
    content: [
      "LED1 -> PA11锛岄珮鐢靛钩鐐逛寒",
      "LED2 -> PB3锛岄珮鐢靛钩鐐逛寒锛岄渶鍏抽棴 JTAG",
      "LED3 -> PB4锛岄珮鐢靛钩鐐逛寒锛岄渶鍏抽棴 JTAG",
      "LED4 -> PB5锛岄珮鐢靛钩鐐逛寒",
      "LED5 -> PB7锛岄珮鐢靛钩鐐逛寒",
    ].join("\n"),
  },
  generated_files: {
    title: "鐢熸垚鏂囦欢娓呭崟",
    description: "杩欐鍙敓鎴愪唬鐮佹枃浠讹紝涓嶆斁 README銆?,
    content: [
      "Core/Src/main.c",
      "- HAL 鍒濆鍖?,
      "- 72MHz 绯荤粺鏃堕挓閰嶇疆",
      "- LED GPIO 鍒濆鍖?,
      "- 宸﹀彸鎵弿銆佸崟鍚戝惊鐜€佺疮绉偣浜€佷袱绔眹鍚堛€佸叏閮ㄩ棯鐑?,
      "",
      "Core/Inc/main.h",
      "- LED1-LED5 寮曡剼瀹氫箟",
      "- 楂樼數骞崇偣浜畯",
      "- 娴佹按鐏嚱鏁板０鏄?,
    ].join("\n"),
  },
  flash_log: {
    title: "鐑у綍鏃ュ織",
    description: "纭鍚庢墽琛岀殑鐩爣鏉跨儳褰曠粨鏋溿€?,
    content: ["Build Success", "Target: STM32F103C8T6", "Probe: J-Link / SWD", "Flash Success", "Reset Done"].join("\n"),
  },
};

function createMessage(message: Omit<ChatMessage, "id">): ChatMessage {
  return {
    id: `${message.stage}-${Date.now()}-${Math.random().toString(16).slice(2)}`,
    ...message,
  };
}

function createUserInputMessage(prompt: string): ChatMessage {
  return createMessage({
    role: "user",
    stage: "鐢ㄦ埛杈撳叆",
    content: prompt,
  });
}

const generationSequence: Array<Omit<ChatMessage, "id">> = [
  {
    role: "agent",
    stage: "鐞嗚В鐢ㄦ埛鎰忓浘",
    status: "running",
    content: "宸叉敹鍒扮敓鎴愯姹傘€備綘鐨勭洰鏍囨槸鍩轰簬鏉跨鐜版湁 LED 璧勬簮锛岀敓鎴愪竴涓?STM32F103C8T6 HAL 搴撶増鏈殑娴佹按鐏」鐩€?,
    summary: ["浠诲姟绫诲瀷锛氫唬鐮佺敓鎴?, "鐩爣宸ョ▼锛氭祦姘寸伅 HAL 椤圭洰", "杈撳嚭浣嶇疆锛氬乏渚т唬鐮佹爲灏嗗湪纭鍚庡～鍏?],
  },
  {
    role: "agent",
    stage: "璇嗗埆鏉跨 LED",
    status: "success",
    content: "宸茶瘑鍒?5 涓澘绔?LED銆侺ED1 浣跨敤 PA11锛孡ED2 浣跨敤 PB3锛孡ED3 浣跨敤 PB4锛孡ED4 浣跨敤 PB5锛孡ED5 浣跨敤 PB7锛屽叏閮ㄤ负楂樼數骞崇偣浜€?,
    summary: ["PB3/PB4 榛樿澶嶇敤涓?JTAG锛岄渶瑕佸叧闂?JTAG 骞朵繚鐣?SWD", "GPIOA/GPIOB 鏃堕挓闇€瑕佸紑鍚?, "鎵€鏈?LED 缁熶竴灏佽涓?LED_Def 鏁扮粍"],
    actions: [{ id: "led_pins", label: "鏌ョ湅 LED 寮曡剼", kind: "detail", target: "led_pins" }],
  },
  {
    role: "agent",
    stage: "瑙勫垝椤圭洰缁撴瀯",
    status: "running",
    content: "鎴戝皢鐢熸垚涓や釜鏍稿績浠ｇ爜鏂囦欢锛欳ore/Src/main.c 鍜?Core/Inc/main.h銆備唬鐮佸寘鍚郴缁熸椂閽熴€丟PIO 鍒濆鍖栥€佸涓祦姘寸伅妯″紡鍜岄敊璇棯鐑佸鐞嗐€?,
    summary: ["涓嶇敓鎴?README", "涓嶅睍寮€ HAL/CMSIS 妯℃澘渚濊禆鐩綍", "淇濈暀鍙洿鎺ユ帴鍏ョ幇鏈?STM32Cube/HAL 宸ョ▼鐨勪唬鐮佺粨鏋?],
    actions: [{ id: "generated_files", label: "鏌ョ湅鏂囦欢娓呭崟", kind: "detail", target: "generated_files" }],
  },
  {
    role: "agent",
    stage: "鐢熸垚瀹屾垚",
    status: "warning",
    content: "娴佹按鐏」鐩唬鐮佸凡鐢熸垚瀹屾垚锛岀瓑寰呬綘纭鍐欏叆宸︿晶宸ヤ綔鍖恒€傜‘璁ゅ悗浠ｇ爜鏍戜細鏄剧ず瀹屾暣鐢熸垚浠ｇ爜銆?,
    summary: ["Core/Src/main.c锛氭祦姘寸伅涓婚€昏緫", "Core/Inc/main.h锛歀ED 寮曡剼涓庡嚱鏁板０鏄?, "LED 椤哄簭锛歅A11 -> PB3 -> PB4 -> PB5 -> PB7"],
    actions: [{ id: "confirm_generate_project", label: "纭鐢熸垚椤圭洰", kind: "advance" }],
  },
];

const projectGeneratedMessage: Omit<ChatMessage, "id"> = {
  role: "agent",
  stage: "椤圭洰宸茬敓鎴?,
  status: "success",
  content: "椤圭洰鏂囦欢宸插啓鍏ュ乏渚т唬鐮佹爲銆備綘鐜板湪鍙互鏌ョ湅 main.c 鍜?main.h 鐨勫畬鏁翠唬鐮併€傛槸鍚︾户缁儳褰曞埌鐩爣鏉匡紵",
  summary: ["鐩爣鑺墖锛歋TM32F103C8T6", "鐑у綍鍔ㄤ綔浼氬啓鍏ョ洰鏍囨澘 Flash", "缁х画鍓嶉渶瑕佷綘鍐嶆纭"],
  actions: [{ id: "confirm_flash", label: "纭鐑у綍", kind: "confirm" }],
};

const flashSequence: Array<Omit<ChatMessage, "id">> = [
  {
    role: "agent",
    stage: "鎵ц鐑у綍",
    status: "running",
    content: "宸叉敹鍒扮儳褰曠‘璁ゃ€傛鍦ㄦ墽琛岀儳褰曟祦绋嬶細鏋勫缓鍥轰欢銆佽繛鎺?J-Link銆佹摝闄ょ洰鏍?Flash 骞跺啓鍏ユ祦姘寸伅绋嬪簭銆?,
    summary: ["鏋勫缓锛氶€氳繃", "鐩爣锛歋TM32F103C8T6", "鎺ュ彛锛欽-Link / SWD"],
  },
  {
    role: "agent",
    stage: "鐑у綍瀹屾垚",
    status: "success",
    content: "鐑у綍瀹屾垚锛岀洰鏍囨澘宸插浣嶃€傛祦姘寸伅绋嬪簭鍚姩鍚庝細鍏堝叏鐏棯鐑?3 娆★紝鐒跺悗渚濇灞曠ず宸﹀彸鎵弿銆佸崟鍚戝惊鐜€佺疮绉偣浜€佷袱绔眹鍚堝拰鍏ㄩ儴闂儊銆?,
    summary: ["Flash Success", "Reset Done", "寤鸿瑙傚療 LED1-LED5 鏄惁鎸?PA11銆丳B3銆丳B4銆丳B5銆丳B7 椤哄簭娴佸姩"],
    actions: [{ id: "flash_log", label: "鏌ョ湅鐑у綍鏃ュ織", kind: "detail", target: "flash_log" }],
  },
];

function StageBadge({ status }: { status?: ChatStatus }) {
  if (!status) return null;
  return (
    <span className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${statusClass[status]}`}>
      {statusLabel[status]}
    </span>
  );
}

function DetailBody({ detail }: { detail: { content: string } | null }) {
  if (!detail) return null;
  return (
    <pre className="whitespace-pre-wrap rounded-md bg-slate-950 p-3 font-mono text-xs leading-5 text-slate-100">
      {detail.content}
    </pre>
  );
}

function MessageBubble({
  message,
  onAction,
}: {
  message: ChatMessage;
  onAction: (action: ChatAction) => void;
}) {
  const isUser = message.role === "user";
  const [leadLine, ...restLines] = message.content.split(/(?<=[銆傦紒锛?!?])\s*/).filter(Boolean);
  const restContent = restLines.join("");
  const status = message.status ?? "pending";

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={
          isUser
            ? "max-w-[84%] rounded-lg rounded-tr-sm bg-blue-600 px-3.5 py-2.5 text-sm leading-6 text-white shadow-sm"
            : `max-w-[96%] flex-1 rounded-lg border border-l-4 px-3.5 py-3 text-sm leading-6 text-slate-700 shadow-sm ${messageChromeClass[status]}`
        }
      >
        {!isUser && (
          <div className="mb-3 flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="truncate text-[15px] font-bold leading-5 text-slate-950">{message.stage}</div>
              <div className="mt-0.5 text-[11px] font-medium uppercase tracking-wide text-slate-400">
                AutoEmb code generation
              </div>
            </div>
            <StageBadge status={message.status} />
          </div>
        )}
        {isUser ? (
          <p className="whitespace-pre-line">{message.content}</p>
        ) : (
          <div className="space-y-1.5">
            <p className="whitespace-pre-line text-[15px] font-semibold leading-6 text-slate-900">{leadLine}</p>
            {restContent && <p className="whitespace-pre-line text-[13px] leading-6 text-slate-600">{restContent}</p>}
          </div>
        )}
        {message.summary && (
          <div className="mt-3 rounded-md border border-slate-200 bg-white/80 px-3 py-2.5">
            <div className="mb-1.5 text-[11px] font-bold tracking-wide text-slate-500">鍏抽敭瑕佺偣</div>
            <ul className="space-y-1.5 text-xs leading-5 text-slate-600">
              {message.summary.map((item) => (
                <li key={item} className="flex gap-2">
                  <span className="mt-2 size-1.5 shrink-0 rounded-full bg-teal-500/70" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {message.actions && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-200/70 pt-3">
            {message.actions.map((action) => (
              <Button
                key={action.id}
                type="button"
                size="sm"
                variant={action.kind === "advance" || action.kind === "confirm" ? "default" : "outline"}
                className={
                  action.kind === "confirm"
                    ? "h-8 bg-red-600 px-2.5 text-xs hover:bg-red-700"
                    : action.kind === "advance"
                      ? "h-8 bg-teal-600 px-2.5 text-xs hover:bg-teal-700"
                      : "h-8 px-2.5 text-xs"
                }
                onClick={() => onAction(action)}
              >
                {action.label}
              </Button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function EmptyState({ onPick }: { onPick: (value: string) => void }) {
  return (
    <div className="flex h-full flex-col justify-between">
      <div className="pt-12">
        <div className="rounded-lg border bg-white p-4 shadow-sm">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <TerminalSquare className="size-4 text-teal-600" />
            AutoEmb 鎬?Agent
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-500">
            杈撳叆鐢熸垚闇€姹傚悗锛屾垜浼氬厛鐞嗚В鎰忓浘锛屽啀璇嗗埆鏉跨 LED 璧勬簮锛岀敓鎴愪唬鐮佸苟绛夊緟浣犵‘璁ゅ啓鍏ュ伐浣滃尯銆?          </p>
        </div>
      </div>
      <button
        type="button"
        onClick={() => onPick(defaultPrompt)}
        className="mb-4 rounded-lg border bg-white px-3 py-2.5 text-left text-xs leading-5 text-slate-600 shadow-sm hover:border-teal-200 hover:bg-teal-50"
      >
        {defaultPrompt}
      </button>
    </div>
  );
}

export default function AgentPanel({
  isRunning,
  onStop,
  onConfirm,
  pendingConfirm,
  onProjectGenerated,
}: AgentPanelProps) {
  const [goalInput, setGoalInput] = React.useState("");
  const [messages, setMessages] = React.useState<ChatMessage[]>([]);
  const [generationRunning, setGenerationRunning] = React.useState(false);
  const [thinkingText, setThinkingText] = React.useState(DEFAULT_THINKING_TEXT);
  const [detailId, setDetailId] = React.useState<string | null>(null);
  const [flashConfirmOpen, setFlashConfirmOpen] = React.useState(false);
  const scrollRef = React.useRef<HTMLDivElement>(null);
  const timersRef = React.useRef<number[]>([]);

  const running = isRunning || generationRunning;
  const activeDetail = detailId ? detailContent[detailId] : null;

  React.useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, running]);

  React.useEffect(() => {
    return () => {
      timersRef.current.forEach((timer) => window.clearTimeout(timer));
    };
  }, []);

  const appendWithDelay = React.useCallback(
    (items: Array<Omit<ChatMessage, "id">>, onDone?: () => void, options: DelayOptions = {}) => {
      const initialDelay = options.initialDelay ?? DEFAULT_INITIAL_DELAY_MS;
      const interval = options.interval ?? DEFAULT_CARD_INTERVAL_MS;

      if (items.length === 0) {
        setGenerationRunning(false);
        setThinkingText(DEFAULT_THINKING_TEXT);
        onDone?.();
        return;
      }

      setThinkingText(options.thinkingText ?? DEFAULT_THINKING_TEXT);
      setGenerationRunning(true);
      items.forEach((item, index) => {
        const delay = options.itemDelays?.[index] ?? initialDelay + index * interval;
        const timer = window.setTimeout(() => {
          setMessages((previous) => [...previous, createMessage(item)]);
          if (index === items.length - 1) {
            setGenerationRunning(false);
            setThinkingText(DEFAULT_THINKING_TEXT);
            onDone?.();
          }
        }, delay);
        timersRef.current.push(timer);
      });
    },
    [],
  );

  const clearTimers = () => {
    timersRef.current.forEach((timer) => window.clearTimeout(timer));
    timersRef.current = [];
  };

  const handleSend = () => {
    const trimmed = goalInput.trim();
    if (!trimmed || running) return;
    clearTimers();
    setMessages([createUserInputMessage(trimmed)]);
    setGoalInput("");
    appendWithDelay(generationSequence, undefined, {
      itemDelays: [1200, 3200, 5400, 7600],
      thinkingText: "鎬?Agent 姝ｅ湪鐞嗚В鎰忓浘骞剁敓鎴愭祦姘寸伅椤圭洰...",
    });
  };

  const handleAction = (action: ChatAction) => {
    if (generationRunning) return;
    if (action.kind === "detail" && action.target) {
      setDetailId(action.target);
      return;
    }
    if (action.id === "confirm_generate_project") {
      setThinkingText("鎬?Agent 姝ｅ湪鍐欏叆椤圭洰鏂囦欢...");
      setGenerationRunning(true);
      const timer = window.setTimeout(() => {
        onProjectGenerated?.();
        setMessages((previous) => [...previous, createMessage(projectGeneratedMessage)]);
        setGenerationRunning(false);
        setThinkingText(DEFAULT_THINKING_TEXT);
      }, PROJECT_GENERATION_REVEAL_DELAY_MS);
      timersRef.current.push(timer);
      return;
    }
    if (action.id === "confirm_flash") {
      setFlashConfirmOpen(true);
    }
  };

  const handleFlashConfirm = () => {
    appendWithDelay(flashSequence, undefined, {
      itemDelays: [1200, 3600],
      thinkingText: "鎬?Agent 姝ｅ湪鎵ц鐑у綍...",
    });
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSend();
    }
  };

  return (
    <aside className="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border bg-white">
      <div className="flex shrink-0 items-center justify-between border-b px-4 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold tracking-normal">AI Chat</h2>
            {running ? (
              <Badge className="gap-1 bg-cyan-100 text-cyan-700 hover:bg-cyan-100">
                <Loader2 className="size-3 animate-spin" />
                Running
              </Badge>
            ) : (
              <Badge variant="outline" className="gap-1 text-emerald-700">
                <CircleDot className="size-3 fill-emerald-500 text-emerald-500" />
                Online
              </Badge>
            )}
          </div>
        </div>
        {running && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              clearTimers();
              setGenerationRunning(false);
              setThinkingText(DEFAULT_THINKING_TEXT);
              onStop();
            }}
            className="gap-2 text-red-600"
          >
            <Square className="size-3.5" />
            Stop
          </Button>
        )}
      </div>

      {pendingConfirm && (
        <div className="shrink-0 border-b border-amber-200 bg-amber-50 px-4 py-3">
          <div className="flex gap-3">
            <ShieldAlert className="mt-0.5 size-4 shrink-0 text-amber-700" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-amber-900">闇€瑕佺‘璁?/p>
              <p className="mt-1 text-xs leading-5 text-amber-800">{pendingConfirm.message}</p>
              <div className="mt-3 flex gap-2">
                <Button size="sm" onClick={() => onConfirm?.(pendingConfirm.tool_call_id, true)}>
                  Approve
                </Button>
                <Button size="sm" variant="outline" onClick={() => onConfirm?.(pendingConfirm.tool_call_id, false)}>
                  Reject
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      <div ref={scrollRef} className="min-h-0 flex-1 overflow-auto bg-slate-50/40 px-4 py-5">
        {messages.length === 0 ? (
          <EmptyState onPick={setGoalInput} />
        ) : (
          <div className="space-y-3">
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} onAction={handleAction} />
            ))}
            {generationRunning && (
              <div className="ml-2 flex items-center gap-2 text-xs text-slate-500">
                <Loader2 className="size-3.5 animate-spin text-cyan-600" />
                {thinkingText}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="shrink-0 border-t bg-white px-3 py-3">
        <div className="rounded-lg border bg-slate-50/50 p-2.5 shadow-sm transition focus-within:border-teal-200 focus-within:bg-white focus-within:ring-2 focus-within:ring-teal-50">
          <div className="mb-1.5 flex items-center justify-between px-1">
            <span className="rounded-md border bg-white px-2 py-0.5 text-[11px] font-medium text-slate-500">
              Code generation
            </span>
            <span className="text-[11px] text-slate-400">Enter 鍙戦€?/ Shift+Enter 鎹㈣</span>
          </div>
          <textarea
            value={goalInput}
            onChange={(event) => setGoalInput(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={defaultPrompt}
            className="min-h-[58px] w-full resize-none bg-transparent px-1 py-2 text-sm leading-6 outline-none placeholder:text-slate-400"
            rows={2}
            disabled={running}
          />
          <div className="flex items-center justify-end border-t border-slate-200/70 pt-2">
            <Button
              size="sm"
              className="h-8 rounded-lg bg-teal-600 px-3 text-xs font-medium hover:bg-teal-700"
              onClick={handleSend}
              disabled={running || !goalInput.trim()}
              aria-label="Send message"
            >
              Send
              <Send className="ml-1.5 size-3.5" />
            </Button>
          </div>
        </div>
      </div>

      <ModalDialog
        open={Boolean(activeDetail)}
        onOpenChange={(open) => !open && setDetailId(null)}
        title={activeDetail?.title ?? ""}
        description={activeDetail?.description}
        size="wide"
        bodyClassName="p-4"
        cancelText="鍏抽棴"
      >
        <DetailBody detail={activeDetail} />
      </ModalDialog>

      <ModalDialog
        open={flashConfirmOpen}
        onOpenChange={setFlashConfirmOpen}
        title="纭鐑у綍 STM32F103C8T6"
        description="鎺ヤ笅鏉ヤ細鎶婄敓鎴愮殑娴佹按鐏▼搴忕儳褰曞埌鐩爣鏉裤€傝鎿嶄綔浼氭洿鏂板綋鍓嶆澘绔▼搴忋€?
        confirmText="纭鐑у綍"
        cancelText="鍙栨秷"
        confirmVariant="destructive"
        onConfirm={handleFlashConfirm}
      >
        <div className="space-y-3 text-sm leading-6 text-slate-700">
          <div className="rounded-md border border-red-200 bg-red-50 p-3 text-red-800">
            杩欐槸楂橀闄╁啓鍏ユ搷浣溿€傜‘璁ゅ悗灏嗗啓鍏ョ洰鏍囨澘 Flash锛屽苟澶嶄綅鐩爣鏉裤€?          </div>
          <div className="grid grid-cols-[88px_1fr] gap-y-2 rounded-md bg-slate-50 p-3 text-xs">
            <span className="text-slate-500">鐩爣鑺墖</span>
            <span className="font-medium text-slate-900">STM32F103C8T6</span>
            <span className="text-slate-500">绋嬪簭</span>
            <span className="font-medium text-slate-900">STM32_LED_Flow_HAL</span>
            <span className="text-slate-500">鎺ュ彛</span>
            <span className="font-medium text-slate-900">J-Link / SWD</span>
          </div>
        </div>
      </ModalDialog>
    </aside>
  );
}


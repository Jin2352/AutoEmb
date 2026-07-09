import Link from "next/link";
import {
  Box,
  CheckCircle2,
  Code2,
  Gauge,
  Play,
  Sparkles,
  Terminal,
  Zap,
} from "lucide-react";

import { Button } from "@/components/ui/button";

const capabilityCards = [
  {
    icon: Sparkles,
    title: "鏅鸿兘鍗忎綔",
    description: "鎶婃帓鏌ユ€濊矾銆佹搷浣滄楠ゅ拰缁撴灉鍒ゆ柇涓叉垚涓€鏉℃竻鏅版祦绋嬨€?,
  },
  {
    icon: Code2,
    title: "浠ｇ爜闂幆",
    description: "鍦ㄥ悓涓€涓伐浣滃尯鏌ョ湅婧愮爜銆佽皟鏁撮€昏緫骞惰窡韪瀯寤哄弽棣堛€?,
  },
  {
    icon: Zap,
    title: "杩滅▼楠岃瘉",
    description: "鐢ㄥ彈鎺ф祦绋嬪畬鎴愮儳褰曘€佽繍琛屽拰鍏抽敭璋冭瘯鍔ㄤ綔銆?,
  },
  {
    icon: Gauge,
    title: "缁撴灉娌夋穩",
    description: "鎶婃棩蹇椼€佽皟鐢ㄦ爤鍜岃ˉ涓佺嚎绱㈡暣鐞嗘垚鍙鐩樼殑缁撹銆?,
  },
];


const uartLines = [
  "14:32:10.123  [SYS] Booting workspace",
  "14:32:10.126  [DRV] I2C init OK",
  "14:32:11.203  [ERR] SHT30 read failed (-1)",
  "14:32:11.306  [AGENT] Inspecting source files",
];

export default function WelcomePage() {
  return (
    <main className="relative min-h-screen overflow-hidden bg-[#f8fbff] text-slate-950">
      <div className="pointer-events-none absolute inset-0 welcome-grid" />
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-80 welcome-signal" />

      <header className="relative z-10 mx-auto flex max-w-[1500px] items-center justify-between px-6 py-8 lg:px-10">
        <Link href="/" className="flex items-center gap-3 text-left" aria-label="AutoEmb home">
          <span className="flex size-10 items-center justify-center rounded-lg bg-blue-600 text-white shadow-sm">
            <Box className="size-5" />
          </span>
          <span className="text-2xl font-semibold tracking-normal">AutoEmb</span>
        </Link>
        <nav className="hidden items-center gap-8 text-sm font-medium text-slate-600 md:flex">
          <a href="#features" className="hover:text-slate-950">Features</a>
          <a href="#workspace" className="hover:text-slate-950">Workspace</a>
          <Button variant="outline" size="sm" asChild>
            <Link href="/dashboard">Open Dashboard</Link>
          </Button>
        </nav>
      </header>

      <section className="relative z-10 mx-auto grid min-h-[calc(100vh-132px)] max-w-[1500px] items-center gap-12 px-6 pb-28 pt-8 lg:grid-cols-[0.92fr_1fr] lg:px-10">
        <div className="max-w-3xl">
          <h1 className="max-w-[720px] text-[clamp(2.85rem,3.65vw,4.25rem)] font-semibold leading-[1.14] tracking-normal text-slate-950">
            <span className="block lg:whitespace-nowrap">宓屽叆寮忚皟璇曞伐浣滃彴</span>
            <span className="block lg:whitespace-nowrap">鍦ㄦ祻瑙堝櫒閲屽畬鏁村憟鐜?/span>
          </h1>
          <p className="mt-7 max-w-2xl text-xl leading-8 text-slate-600">
            闈㈠悜鍥轰欢寮€鍙戝拰纭欢鑱旇皟鐨勫彲瑙嗗寲宸ヤ綔鍖猴細浠庢棩蹇楃嚎绱㈠埌浠ｇ爜淇敼锛屼粠鏋勫缓鍙嶉鍒扮粨鏋滆В閲婏紝閮借兘鍦ㄤ竴涓伐浣滃彴閲屽畬鎴愯仈璋冧笌楠岃瘉銆?          </p>
          <div className="mt-10 flex flex-col gap-4 sm:flex-row">
            <Button size="lg" className="h-14 gap-3 px-7 text-base" asChild>
              <Link href="/dashboard">
                <Play className="size-4" />
                Start Workspace
              </Link>
            </Button>
            <Button size="lg" variant="outline" className="h-14 gap-3 px-7 text-base" asChild>
              <Link href="/dashboard">
                <Box className="size-4" />
                Open Dashboard
              </Link>
            </Button>
          </div>

          <div id="features" className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {capabilityCards.map((item) => (
              <div key={item.title} className="flex gap-3">
                <span className="mt-1 flex size-9 shrink-0 items-center justify-center rounded-lg border bg-white text-blue-600 shadow-sm">
                  <item.icon className="size-4" />
                </span>
                <span>
                  <span className="block text-sm font-semibold text-slate-900">{item.title}</span>
                  <span className="mt-1 block text-xs leading-5 text-slate-500">{item.description}</span>
                </span>
              </div>
            ))}
          </div>
        </div>

        <div id="workspace" className="relative min-h-[540px]">
          <div className="absolute left-4 top-16 w-[360px] rounded-lg border border-white/70 bg-slate-950/95 p-4 text-white shadow-2xl shadow-blue-950/20 backdrop-blur">
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <div className="flex items-center gap-2 text-sm font-semibold">
                <span className="size-2.5 rounded-full bg-emerald-400" />
                Live Agent
              </div>
              <Terminal className="size-4 text-slate-400" />
            </div>
            <p className="mt-4 text-sm leading-6 text-slate-200">
              I have connected to your workspace. Let me check the latest logs and build status.
            </p>
            <div className="mt-4 space-y-3 text-sm">
              {["Reading UART logs", "Analyzing crash context", "Inspecting source files"].map((label, index) => (
                <div key={label} className="flex items-center justify-between gap-3 text-slate-300">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="size-4 text-emerald-400" />
                    {label}
                  </span>
                  <span className="text-xs text-slate-500">{(index + 1.2).toFixed(1)}s</span>
                </div>
              ))}
            </div>
            <div className="mt-5 rounded-md border border-white/10 bg-white/5 px-3 py-2 text-xs text-slate-400">
              Root cause identified. Preparing a patch.
            </div>
          </div>

          <div className="absolute right-0 top-0 w-[430px] rounded-lg border bg-white/80 p-4 shadow-xl shadow-slate-200/80 backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-800">
              <span className="size-2.5 rounded-full bg-emerald-500" />
              UART logs
            </div>
            <div className="rounded-md bg-slate-950 p-4 font-mono text-xs leading-6 text-emerald-200">
              {uartLines.map((line) => (
                <div key={line} className={line.includes("[ERR]") ? "text-red-300" : undefined}>
                  {line}
                </div>
              ))}
            </div>
          </div>

          <div className="absolute bottom-16 right-10 w-[355px] rounded-lg border bg-white/85 p-4 shadow-xl shadow-slate-200/80 backdrop-blur">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <span className="size-2.5 rounded-full bg-emerald-500" />
              Patch preview
            </div>
            <pre className="mt-3 overflow-hidden rounded-md bg-slate-50 p-3 font-mono text-[11px] leading-5 text-slate-700">
{`drivers/sht30.c
- if (ret) return -1;
+ log_warn("SHT30 status read failed");
+ return ret;

Build status: succeeded`}
            </pre>
          </div>

          <div className="absolute bottom-0 left-28 w-[260px] rounded-lg border bg-white/85 p-4 shadow-xl shadow-slate-200/80 backdrop-blur">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <span className="size-2.5 rounded-full bg-emerald-500" />
              Build status
            </div>
            <div className="mt-4 flex items-center gap-3 text-sm text-emerald-700">
              <CheckCircle2 className="size-5" />
              Build succeeded
            </div>
            <div className="mt-3 text-xs text-slate-500">Firmware.elf - 128.4 KB</div>
          </div>
        </div>
      </section>

    </main>
  );
}


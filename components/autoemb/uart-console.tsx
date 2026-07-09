"use client";

import * as React from "react";
import { Terminal } from "lucide-react";

import type { UartLine } from "@/lib/api/types";

interface UartConsoleProps {
  sessionId: string;
  lines: UartLine[];
  autoScroll?: boolean;
}

export default function UartConsole({
  lines,
  autoScroll = true,
}: UartConsoleProps) {
  const scrollRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [lines.length, autoScroll]);

  const displayLines = lines;

  return (
    <div className="flex h-full flex-col rounded-lg border bg-stone-50">
      {/* Title bar */}
      <div className="flex shrink-0 items-center justify-between border-b border-stone-200 px-3 py-2 bg-white rounded-t-lg">
        <div className="flex items-center gap-2">
          <Terminal className="size-3.5 text-stone-500" />
          <span className="text-xs font-medium text-stone-700">UART Console</span>
          <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] text-stone-500 font-mono border border-stone-200">
            STM32 USART1
          </span>
        </div>
        <div className="flex items-center gap-2 text-[10px] text-stone-400">
          <span>{displayLines.length} lines</span>
          {lines.length > 0 && (
            <>
              <span className="inline-block size-1.5 rounded-full bg-emerald-500" />
              <span className="text-emerald-600">Live</span>
            </>
          )}
        </div>
      </div>

      {/* Log area */}
      <div ref={scrollRef} className="min-h-0 flex-1 overflow-auto p-3 font-mono">
        <div className="space-y-0.5">
          {displayLines.map((line, i) => (
            <div key={i} className="flex gap-2 text-xs leading-relaxed hover:bg-stone-100/80 rounded px-1 -mx-1">
              <span className="shrink-0 select-none text-stone-400">
                {formatTimestamp(line.timestamp)}
              </span>
              <span className="text-stone-700">{line.text}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function formatTimestamp(ts: string): string {
  try {
    const d = new Date(ts);
    return d.toLocaleTimeString("en-US", { hour12: false });
  } catch {
    return ts.slice(11, 23);
  }
}


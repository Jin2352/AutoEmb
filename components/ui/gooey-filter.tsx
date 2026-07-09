"use client";

import * as React from "react";
import { motion } from "framer-motion";

import { cn } from "@/lib/utils";

export const GooeyFilter = ({
  id = "goo-filter",
  strength = 10,
}: {
  id?: string;
  strength?: number;
}) => {
  return (
    <svg className="absolute hidden">
      <defs>
        <filter id={id}>
          <feGaussianBlur in="SourceGraphic" stdDeviation={strength} result="blur" />
          <feColorMatrix
            in="blur"
            type="matrix"
            values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 19 -9"
            result="goo"
          />
          <feComposite in="SourceGraphic" in2="goo" operator="atop" />
        </filter>
      </defs>
    </svg>
  );
};

interface GooeyTabsProps {
  tabs: { id: string; label: string; count?: number }[];
  value: string;
  onChange: (value: string) => void;
  className?: string;
}

export function GooeyTabs({ tabs, value, onChange, className }: GooeyTabsProps) {
  const filterId = React.useId().replace(/:/g, "");

  return (
    <div className={cn("relative", className)}>
      <GooeyFilter id={filterId} strength={8} />
      <div className="relative flex rounded-lg border bg-secondary/60 p-1" style={{ filter: `url(#${filterId})` }}>
        {tabs.map((tab) => {
          const active = tab.id === value;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onChange(tab.id)}
              className={cn(
                "relative z-10 h-8 flex-1 rounded-md px-3 text-xs font-medium transition-colors",
                active ? "text-primary-foreground" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {active && (
                <motion.span
                  layoutId="autoemb-gooey-tab"
                  className="absolute inset-0 z-[-1] rounded-md bg-primary"
                  transition={{ type: "spring", bounce: 0.05, duration: 0.35 }}
                />
              )}
              <span>{tab.label}</span>
              {typeof tab.count === "number" && <span className="ml-1 opacity-75">{tab.count}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}


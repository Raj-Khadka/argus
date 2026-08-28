"use client";

import type { CellConfidence } from "@/types/models";

type Props = {
  confidence: CellConfidence;
  status?: string; // for error vs blocked distinct
  isError?: boolean;
};

const config: Record<CellConfidence, { label: string; dot: string; cls: string }> = {
  high: { label: "High", dot: "●", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  medium: { label: "Med", dot: "●", cls: "bg-amber-50 text-amber-700 ring-amber-200" },
  low: { label: "Low", dot: "●", cls: "bg-orange-50 text-orange-700 ring-orange-200" },
  blocked: { label: "Blocked", dot: "○", cls: "bg-zinc-100 text-zinc-600 ring-zinc-200" },
};

export function Badge({ confidence, isError }: Props) {
  if (isError) {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium tracking-wide ring-1 bg-red-50 text-red-700 ring-red-200"
        aria-label="error"
      >
        <span aria-hidden>⚠</span> Error
      </span>
    );
  }
  const c = config[confidence] ?? config.low;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium tracking-wide ring-1 ${c.cls}`}>
      <span aria-hidden className="text-[10px] leading-none">
        {c.dot}
      </span>
      {c.label}
    </span>
  );
}

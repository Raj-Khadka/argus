"use client";

import { ShieldCheck, ShieldAlert, ShieldX, Ban, AlertTriangle } from "@/components/animate/icons";
import type { CellConfidence } from "@/types/models";

type Props = {
  confidence: CellConfidence;
  status?: string;
  isError?: boolean;
};

const config: Record<CellConfidence, { label: string; cls: string; Icon: typeof ShieldCheck }> = {
  // AA-validated: 700-800 text on 50 tint passes 4.5:1
  high: { label: "High", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200", Icon: ShieldCheck },
  medium: { label: "Med", cls: "bg-amber-50 text-amber-700 ring-amber-200", Icon: ShieldAlert },
  low: { label: "Low", cls: "bg-orange-50 text-orange-800 ring-orange-200", Icon: ShieldX },
  blocked: { label: "Blocked", cls: "bg-zinc-100 text-zinc-600 ring-zinc-200", Icon: Ban },
};

export function Badge({ confidence, isError }: Props) {
  if (isError) {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-medium tracking-wide text-red-700 ring-1 ring-red-200"
        aria-label="error"
      >
        <AlertTriangle animateOnHover className="h-3 w-3 shrink-0" aria-hidden />
        Error
      </span>
    );
  }
  const c = config[confidence] ?? config.low;
  const Icon = c.Icon;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium tracking-wide ring-1 ${c.cls}`}>
      <Icon animateOnHover className="h-3 w-3 shrink-0" aria-hidden />
      {c.label}
    </span>
  );
}

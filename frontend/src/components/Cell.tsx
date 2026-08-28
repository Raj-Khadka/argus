"use client";

import type { CellUIState } from "@/types/models";
import { Badge } from "./Badge";

/**
 * Per-cell renderer for the grid.
 * Honest status: queued/retrieving/generating are CLIENT-SIMULATED
 * for progressive feel (Phase 4 POST /query is sync). The comment
 * makes the gap explicit for Phase 8 observability.
 */
export function GridCell({ state }: { state: CellUIState | undefined }) {
  if (!state || state.status === "queued") {
    return (
      <div className="flex h-full min-h-[88px] flex-col justify-center gap-2 p-3">
        <div className="flex items-center gap-2 text-[12px] text-zinc-400">
          <span className="h-2 w-2 animate-pulse rounded-full bg-zinc-300" aria-hidden />
          Queued
        </div>
        <div className="space-y-1.5">
          <div className="h-2 w-full animate-pulse rounded bg-zinc-100" />
          <div className="h-2 w-4/5 animate-pulse rounded bg-zinc-100" />
        </div>
      </div>
    );
  }

  if (state.status === "retrieving" || state.status === "generating") {
    const label = state.status === "retrieving" ? "Retrieving" : "Generating";
    return (
      <div className="flex h-full min-h-[88px] flex-col justify-center gap-2 p-3" aria-live="polite">
        <div className="flex items-center gap-2 text-[12px] font-medium text-zinc-600">
          <span className="inline-flex h-3 w-3 animate-spin rounded-full border border-zinc-300 border-t-zinc-700" aria-hidden />
          {label}
          <span className="text-zinc-400">· {state.status === "retrieving" ? "hybrid search" : "grounded answer"}</span>
        </div>
        <div className="h-2 w-full animate-pulse rounded bg-zinc-100" />
        <span className="text-[11px] text-zinc-400">client-side stage (API is sync) — Phase 8 will stream true trace</span>
      </div>
    );
  }

  if (state.status === "error") {
    return (
      <div className="flex h-full min-h-[88px] flex-col gap-2 bg-red-50/60 p-3">
        <div className="flex items-start justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-widest text-red-700">Error</span>
          <Badge confidence="blocked" isError />
        </div>
        <p className="line-clamp-3 text-[13px] leading-5 text-red-800">
          {/* React escapes by default — no dangerouslySetInnerHTML */}
          {state.error ?? "Query failed — see console."}
        </p>
        <span className="text-[11px] text-red-600/70">Infra failure, distinct from “not enough information”</span>
      </div>
    );
  }

  // Backend returned Cell with done/blocked
  const cell = state.cell;
  if (!cell) {
    return (
      <div className="p-3 text-[13px] text-zinc-400">No data</div>
    );
  }

  // Backend status blocked means all parts blocked
  if (cell.status === "blocked") {
    const part = cell.parts[0];
    return (
      <div className="flex h-full min-h-[88px] flex-col gap-2 bg-zinc-50 p-3">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold uppercase tracking-widest text-zinc-500">Blocked</span>
          <Badge confidence="blocked" />
        </div>
        <p className="text-[13px] italic leading-5 text-zinc-500">{part?.answer ?? "not enough information"}</p>
        <span className="text-[11px] text-zinc-400">No citing chunks — “not enough information” per guardrail</span>
      </div>
    );
  }

  // Done: may have 1+ parts (multi-part). Render each part sequentially with its badge.
  // For portfolio readability, show parts stacked with divider.
  return (
    <div className="flex h-full min-h-[88px] flex-col gap-3 p-3">
      {cell.parts.map((part, idx) => {
        const isBlockedPart = part.confidence === "blocked";
        return (
          <div key={idx} className={idx > 0 ? "border-t border-zinc-100 pt-3" : ""}>
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium uppercase tracking-widest text-zinc-500">
                {cell.parts.length > 1 ? `Part ${idx + 1}` : "Answer"}
              </span>
              <Badge confidence={part.confidence} />
            </div>
            {isBlockedPart ? (
              <p className="text-[13px] italic leading-5 text-zinc-500">{part.answer}</p>
            ) : (
              <p className="line-clamp-4 text-[13px] leading-5 text-zinc-900">{part.answer}</p>
            )}
            {part.citations.length > 0 && !isBlockedPart && (
              <span className="mt-1 block text-[11px] text-zinc-500">
                {part.citations.length} citation{part.citations.length > 1 ? "s" : ""} · p.{" "}
                {part.citations.map((c) => c.page_number).join(", ")}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

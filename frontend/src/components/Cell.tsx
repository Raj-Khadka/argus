"use client";

import { useState } from "react";
import type { CellUIState } from "@/types/models";
import { FileText, Clock3, Search, Ban, AlertTriangle, Copy, Check, Eye, MoreHorizontal } from "lucide-react";
import { Badge } from "./Badge";

type Props = {
  state: CellUIState | undefined;
  isExpanded?: boolean;
  onOpenDetail?: () => void;
};

function ExpandedActions({
  text,
  onOpenDetail,
}: {
  text: string;
  onOpenDetail?: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {
      // clipboard may be blocked — no-op
    }
  };
  const handleDetail = (e: React.MouseEvent) => {
    e.stopPropagation();
    onOpenDetail?.();
  };
  return (
    <div className="absolute bottom-2 right-2 flex items-center gap-1 rounded-md border border-zinc-200 bg-white px-1 py-1 shadow-sm">
      <button
        type="button"
        onClick={handleCopy}
        className="inline-flex h-6 w-6 items-center justify-center rounded text-zinc-500 hover:bg-zinc-50 hover:text-zinc-700 focus:outline-none focus:ring-1 focus:ring-zinc-300"
        aria-label={copied ? "Copied" : "Copy answer"}
        title={copied ? "Copied" : "Copy"}
      >
        {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
      </button>
      <button
        type="button"
        onClick={handleDetail}
        className="inline-flex h-6 w-6 items-center justify-center rounded text-zinc-500 hover:bg-zinc-50 hover:text-zinc-700 focus:outline-none focus:ring-1 focus:ring-zinc-300"
        aria-label="View details"
        title="View details"
      >
        <Eye className="h-3.5 w-3.5" aria-hidden />
      </button>
      <span className="inline-flex h-6 w-6 items-center justify-center rounded text-zinc-400" aria-hidden title="More actions">
        <MoreHorizontal className="h-3.5 w-3.5" />
      </span>
    </div>
  );
}

export function GridCell({ state, isExpanded = false, onOpenDetail }: Props) {
  if (!state || state.status === "queued") {
    return (
      <div className="flex h-full min-h-[64px] flex-col justify-center gap-2 p-2.5">
        <div className="flex items-center gap-1.5 text-[12px] font-medium text-zinc-500">
          <Clock3 className="h-3.5 w-3.5 text-zinc-400" aria-hidden />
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
    const Icon = state.status === "retrieving" ? Search : FileText;
    return (
      <div className="flex h-full min-h-[64px] flex-col justify-center gap-2 p-2.5" aria-live="polite">
        <div className="flex items-center gap-1.5 text-[12px] font-medium text-zinc-600">
          <Icon className="h-3.5 w-3.5 text-zinc-500" aria-hidden />
          {label}
          <span className="font-normal text-zinc-500">· {state.status === "retrieving" ? "hybrid search" : "grounded answer"}</span>
          <span className="ml-1 inline-flex h-3 w-3 animate-spin rounded-full border border-zinc-300 border-t-zinc-600" aria-hidden />
        </div>
        <div className="h-2 w-full animate-pulse rounded bg-zinc-100" />
      </div>
    );
  }

  if (state.status === "error") {
    const errText = state.error ?? "Query failed — see console.";
    return (
      <div className="relative flex h-full min-h-[64px] flex-col gap-2 bg-red-50/60 p-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-widest text-red-700">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
            Error
          </span>
          <Badge confidence="blocked" isError />
        </div>
        <p className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] leading-5 text-red-800`}>{errText}</p>
        <span className={`${isExpanded ? "" : "line-clamp-2"} text-[11px] text-red-600/70`}>
          Infra failure, distinct from “not enough information”
        </span>
        {isExpanded && <ExpandedActions text={errText} onOpenDetail={onOpenDetail} />}
      </div>
    );
  }

  const cell = state.cell;
  if (!cell) {
    return <div className="p-2.5 text-[13px] text-zinc-500">No data</div>;
  }

  if (cell.status === "blocked") {
    const part = cell.parts[0];
    const answer = part?.answer ?? "not enough information";
    return (
      <div className="relative flex h-full min-h-[64px] flex-col gap-2 bg-zinc-50 p-2.5">
        <div className="flex items-center justify-between">
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-widest text-zinc-500">
            <Ban className="h-3.5 w-3.5" aria-hidden />
            Blocked
          </span>
          <Badge confidence="blocked" />
        </div>
        <p className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] italic leading-5 text-zinc-500`}>{answer}</p>
        <span className={`${isExpanded ? "" : "line-clamp-2"} text-[11px] text-zinc-500`}>
          No citing chunks — “not enough information” per guardrail
        </span>
        {isExpanded && <ExpandedActions text={answer} onOpenDetail={onOpenDetail} />}
      </div>
    );
  }

  // Done: may have 1+ parts (multi-part). Badge stays visible in both collapsed and expanded states.
  const fullText = cell.parts.map((p) => p.answer).join("\n\n");
  return (
    <div className="relative flex h-full min-h-[64px] flex-col gap-2 p-2.5">
      {cell.parts.map((part, idx) => {
        const isBlockedPart = part.confidence === "blocked";
        return (
          <div key={idx} className={idx > 0 ? "border-t border-zinc-100 pt-2.5" : ""}>
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium uppercase tracking-widest text-zinc-500">
                {cell.parts.length > 1 ? `Part ${idx + 1}` : "Answer"}
              </span>
              <Badge confidence={part.confidence} />
            </div>
            {isBlockedPart ? (
              <p className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] italic leading-5 text-zinc-500`}>{part.answer}</p>
            ) : (
              <p className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] leading-5 text-zinc-900`}>{part.answer}</p>
            )}
            {part.citations.length > 0 && !isBlockedPart && (
              <span className="mt-2 inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-white px-2.5 py-1 text-[11px] font-medium leading-none text-zinc-700 shadow-sm">
                <FileText className="h-3 w-3 shrink-0 text-zinc-500" aria-hidden />
                <span>
                  {part.citations.length} {part.citations.length === 1 ? "citation" : "citations"}
                </span>
                <span className="h-3 w-px bg-zinc-200" aria-hidden />
                <span className="inline-flex items-center gap-1 text-zinc-600">
                  <FileText className="h-3 w-3 shrink-0 text-zinc-400" aria-hidden />
                  p. {part.citations.map((c) => c.page_number).join(", ")}
                </span>
              </span>
            )}
          </div>
        );
      })}
      {isExpanded && <ExpandedActions text={fullText} onOpenDetail={onOpenDetail} />}
    </div>
  );
}

"use client";

import { useState } from "react";
import type { CellUIState } from "@/types/models";
import { FileText, Clock3, Search, Ban, AlertTriangle, Copy, Check, Eye } from "@/components/animate/icons";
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
    <div className="mt-3 flex items-center justify-between gap-2 border-t border-[#ebebeb] pt-2.5">
      <button
        type="button"
        onClick={handleCopy}
        className="inline-flex items-center gap-1 rounded-[6px] border border-[#ebebeb] bg-white px-2 py-1 text-[11px] font-medium leading-4 text-[#171717] hover:bg-[#fafafa] hover:text-[#171717] focus:outline-none focus:ring-1 focus:ring-[#0070f3]"
        aria-label={copied ? "Copied" : "Copy answer"}
        title={copied ? "Copied" : "Copy"}
      >
        {copied ? <Check animateOnHover className="h-3 w-3 text-emerald-600" aria-hidden /> : <Copy animateOnHover className="h-3 w-3" aria-hidden />}
        {copied ? "Copied" : "Copy"}
      </button>
      <button
        type="button"
        onClick={handleDetail}
        className="inline-flex items-center gap-1.5 rounded-[6px] bg-[#171717] px-2.5 py-1 text-[11px] font-medium leading-4 text-white hover:bg-black focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1"
        aria-label="View cell detail"
        title="View cell detail"
      >
        <Eye animateOnHover className="h-3 w-3" aria-hidden />
        View cell detail
      </button>
    </div>
  );
}

export function GridCell({ state, isExpanded = false, onOpenDetail }: Props) {
  if (!state || state.status === "queued") {
    return (
      <div className="flex h-full min-h-[48px] flex-col justify-center gap-1.5 p-2">
        <div className="flex items-center gap-1.5 text-[12px] font-normal leading-4 text-[#8f8f8f]">
          <Clock3 animateOnHover className="h-3 w-3 text-[#8f8f8f]" aria-hidden />
          Queued
        </div>
        <div className="space-y-1.5">
          <div className="h-2 w-full animate-pulse rounded bg-[#f2f2f2]" />
          <div className="h-2 w-4/5 animate-pulse rounded bg-[#f2f2f2]" />
        </div>
      </div>
    );
  }

  if (state.status === "retrieving" || state.status === "generating") {
    const label = state.status === "retrieving" ? "Retrieving" : "Generating";
    const isRetrieving = state.status === "retrieving";
    return (
      <div className="flex h-full min-h-[48px] flex-col justify-center gap-1.5 p-2" aria-live="polite">
        <div className="flex items-center gap-1.5 text-[12px] font-normal leading-4 text-[#4d4d4d]">
          {isRetrieving ? <Search animate loop className="h-3 w-3 text-[#8f8f8f]" aria-hidden /> : <FileText animateOnHover className="h-3 w-3 text-[#8f8f8f]" aria-hidden />}
          {label}
          <span className="font-normal text-[#8f8f8f]">· {state.status === "retrieving" ? "hybrid search" : "grounded answer"}</span>
          <span className="ml-1 inline-flex h-3 w-3 animate-spin rounded-full border border-[#ebebeb] border-t-[#4d4d4d]" aria-hidden />
        </div>
        <div className="h-2 w-full animate-pulse rounded bg-[#f2f2f2]" />
      </div>
    );
  }

  if (state.status === "error") {
    const errText = state.error ?? "Query failed — see console.";
    return (
      <div className="relative flex h-full min-h-[48px] flex-col gap-1.5 bg-red-50/60 p-2">
        <div className="flex items-center justify-between gap-2">
          <span
            className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-widest text-red-700"
            title="Generation service returned an error"
          >
            <AlertTriangle animateOnHover className="h-3.5 w-3.5" aria-hidden />
            Error
          </span>
          <span title={errText}>
            <Badge confidence="blocked" isError />
          </span>
        </div>
        <p
          className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] leading-5 text-red-800`}
          title={errText}
        >
          Couldn&apos;t generate an answer. Try again.
        </p>
        {isExpanded && <ExpandedActions text={errText} onOpenDetail={onOpenDetail} />}
      </div>
    );
  }

  const cell = state.cell;
  if (!cell) {
    return <div className="p-2.5 text-[13px] font-normal leading-5 text-[#8f8f8f]">No data</div>;
  }

  if (cell.status === "blocked") {
    const part = cell.parts[0];
    const answer = part?.answer ?? "not enough information";
    return (
      <div className="relative flex h-full min-h-[48px] flex-col gap-1.5 bg-[#fafafa] p-2">
        <div className="flex items-center justify-between">
          <span
            className="inline-flex items-center gap-1 text-[11px] font-medium uppercase tracking-widest text-[#8f8f8f]"
            title="Retrieval score below the minimum evidence threshold"
          >
            <Ban animateOnHover className="h-3.5 w-3.5" aria-hidden />
            Blocked
          </span>
          <span title="Retrieval score below the minimum evidence threshold">
            <Badge confidence="blocked" />
          </span>
        </div>
        <p
          className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] font-normal italic leading-5 text-[#8f8f8f]`}
          title={answer}
        >
          Not enough information to answer confidently
        </p>
        {isExpanded && <ExpandedActions text={answer} onOpenDetail={onOpenDetail} />}
      </div>
    );
  }

  // Done: may have 1+ parts (multi-part). Badge stays visible in both collapsed and expanded states.
  const fullText = cell.parts.map((p) => p.answer).join("\n\n");
  return (
    <div className="relative flex h-full min-h-[48px] flex-col gap-1.5 p-2">
      {cell.parts.map((part, idx) => {
        const isBlockedPart = part.confidence === "blocked";
        return (
          <div key={idx} className={idx > 0 ? "border-t border-[#ebebeb] pt-2.5" : ""}>
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium uppercase tracking-widest text-[#8f8f8f]">
                {cell.parts.length > 1 ? `Part ${idx + 1}` : "Answer"}
              </span>
              {isBlockedPart ? (
                <span title="Retrieval score below the minimum evidence threshold">
                  <Badge confidence={part.confidence} />
                </span>
              ) : (
                <Badge confidence={part.confidence} />
              )}
            </div>
            {isBlockedPart ? (
              <p
                className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] font-normal italic leading-5 text-[#8f8f8f]`}
                title={part.answer}
              >
                Not enough information to answer confidently
              </p>
            ) : (
              <p className={`${isExpanded ? "" : "line-clamp-3"} text-[13px] font-normal leading-5 text-[#171717]`}>{part.answer}</p>
            )}
            {part.citations.length > 0 && !isBlockedPart && (
              <span className="mt-2 inline-flex items-center gap-1.5 rounded-full border border-[#ebebeb] bg-white px-2.5 py-1 text-[11px] font-medium leading-none text-[#171717]">
                <FileText animateOnHover className="h-3 w-3 shrink-0 text-[#8f8f8f]" aria-hidden />
                <span>
                  {part.citations.length} {part.citations.length === 1 ? "citation" : "citations"}
                </span>
                <span className="h-3 w-px bg-[#ebebeb]" aria-hidden />
                <span className="inline-flex items-center gap-1 text-[#4d4d4d]">
                  <FileText animateOnHover className="h-3 w-3 shrink-0 text-[#8f8f8f]" aria-hidden />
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

"use client";

/* eslint-disable react-hooks/set-state-in-effect -- mount/visible choreography for 200ms slide animation is intentional */

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X, Eye, FileText } from "lucide-react";
import type { CellUIState, ColumnDef, UploadedDoc } from "@/types/models";

type Props = {
  open: boolean;
  onClose: () => void;
  row: UploadedDoc | null;
  col: ColumnDef | null;
  state: CellUIState | undefined;
};

/**
 * G02 slide-over drawer — wraps the existing Phase 6 detail content (no redesign of inner data).
 * No external dependency (Radix/Headless UI not installed — see frontend/package.json).
 * Minimal custom focus-trap + restore, backdrop click, Esc, body scroll lock without losing grid scroll.
 */
export function CellDetailDrawer({ open, onClose, row, col, state }: Props) {
  const panelRef = useRef<HTMLDivElement>(null);
  const prevActiveRef = useRef<HTMLElement | null>(null);
  const [mounted, setMounted] = useState(open);
  const [visible, setVisible] = useState(false);

  // Mount/unmount with slide transition so close animates before removal.
  useEffect(() => {
    if (open) {
      setMounted(true);
      // next frame triggers CSS transition from translate-x-full -> 0
      const id = requestAnimationFrame(() => {
        requestAnimationFrame(() => setVisible(true));
      });
      return () => cancelAnimationFrame(id);
    }
    setVisible(false);
    const t = setTimeout(() => setMounted(false), 200);
    return () => clearTimeout(t);
  }, [open]);

  // Focus trap, Esc, body scroll lock, and restore focus on close.
  useEffect(() => {
    if (!mounted || !open) return;

    // Capture trigger for restore (eye button that opened drawer)
    prevActiveRef.current = document.activeElement as HTMLElement | null;

    // Move focus to close button inside drawer after visible
    const focusTimer = setTimeout(() => {
      const closeBtn = panelRef.current?.querySelector<HTMLElement>("[data-drawer-close]");
      closeBtn?.focus();
    }, 30);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key === "Tab" && panelRef.current) {
        const focusable = Array.from(
          panelRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        ).filter((el) => el.offsetParent !== null || el === document.activeElement);
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey) {
          if (document.activeElement === first) {
            e.preventDefault();
            last.focus();
          }
        } else {
          if (document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };

    document.addEventListener("keydown", onKeyDown);

    // Lock body scroll but preserve inner grid scroll positions (grid's scroll containers are divs, not body).
    // This does not touch gridRef's scrollTop/scrollLeft — those are preserved because Grid stays mounted behind backdrop.
    const prevOverflow = document.body.style.overflow;
    const prevPaddingRight = document.body.style.paddingRight;
    const scrollbarW = window.innerWidth - document.documentElement.clientWidth;
    if (scrollbarW > 0) document.body.style.paddingRight = `${scrollbarW}px`;
    document.body.style.overflow = "hidden";

    return () => {
      clearTimeout(focusTimer);
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = prevOverflow;
      document.body.style.paddingRight = prevPaddingRight;
      // Restore focus to trigger (or fallback to body)
      // Delay to after exit animation so focus doesn't jump during close
      const restore = prevActiveRef.current;
      if (restore && document.contains(restore)) {
        setTimeout(() => restore.focus(), 0);
      }
    };
  }, [mounted, open, onClose]);

  if (!mounted || typeof document === "undefined") return null;
  if (!row || !col) return null;

  const inner = (
    <div aria-hidden={!open} className="fixed inset-0 z-50">
      {/* Backdrop — dim + click to close (standard overlay pattern) */}
      <div
        data-drawer-backdrop=""
        className={`absolute inset-0 bg-zinc-900/40 backdrop-blur-[1px] transition-opacity duration-200 ${visible ? "opacity-100" : "opacity-0"}`}
        onClick={onClose}
        aria-hidden="true"
      />
      {/* Panel — slides from right, overlays grid without resizing it */}
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={`Cell detail — ${row.filename} · ${col.question.slice(0, 48)}`}
        className={`absolute inset-y-0 right-0 flex w-full max-w-[520px] flex-col overflow-hidden border-l border-zinc-100 bg-white shadow-[0_16px_48px_rgba(0,0,0,0.12)] transition-transform duration-200 ease-out ${visible ? "translate-x-0" : "translate-x-full"}`}
        onClick={(e) => e.stopPropagation()}
        data-detail-panel=""
      >
        {/* Header — minimal modern, Hebbia-aligned */}
        <div className="flex shrink-0 items-start justify-between gap-4 border-b border-zinc-100 bg-white px-5 py-4">
          <div className="flex min-w-0 items-start gap-2.5">
            <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-zinc-900">
              <Eye className="h-3 w-3 text-white" aria-hidden />
            </span>
            <div className="min-w-0">
              <div className="text-[12px] font-semibold leading-4 tracking-tight text-zinc-900">Cell detail</div>
              <div className="mt-1 line-clamp-2 break-words text-[12px] leading-4 text-zinc-500">
                {row.filename} · {col.question}
              </div>
            </div>
          </div>
          <button
            data-drawer-close=""
            onClick={onClose}
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-zinc-900 text-white hover:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-2"
            aria-label="Close detail drawer"
            title="Close (Esc)"
          >
            <X className="h-3.5 w-3.5" aria-hidden />
          </button>
        </div>

        {/* Content — reuses Phase 6 inner layout, restyled chrome only */}
        <div className="flex-1 overflow-auto overscroll-contain bg-[#fcfcfc] px-5 py-5">
          {!state || !state.cell ? (
            <p className="text-[13px] leading-5 text-zinc-500">
              {state?.status === "error"
                ? state.error ?? "Query failed."
                : state?.status === "queued"
                  ? "Queued — waiting to run."
                  : state?.status === "retrieving"
                    ? "Retrieving — hybrid search in progress."
                    : state?.status === "generating"
                      ? "Generating — grounded answer in progress."
                      : "No data for this cell yet."}
            </p>
          ) : state.cell.status === "blocked" ? (
            <div>
              <p className="text-[13px] italic leading-5 text-zinc-600">
                {(state.cell as NonNullable<typeof state.cell>).parts[0]?.answer ?? "not enough information"}
              </p>
              <p className="mt-2 text-[11px] leading-4 text-zinc-500">
                Blocked — no citing chunks. Faithfulness: {(state.cell as NonNullable<typeof state.cell>).parts[0]?.faithfulness_score ?? "—"} · Confidence: blocked
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              {(state.cell as NonNullable<typeof state.cell>).parts.map((part, idx) => (
                <div key={idx} className={idx > 0 ? "border-t border-zinc-100 pt-4" : ""}>
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold uppercase tracking-widest text-zinc-500">
                      {(state.cell as NonNullable<typeof state.cell>).parts.length > 1 ? `Part ${idx + 1}` : "Answer"}
                    </span>
                    <span className="text-[11px] text-zinc-500">
                      confidence {part.confidence} · faithfulness {part.faithfulness_score ?? "—"}
                    </span>
                  </div>
                  <p className="whitespace-pre-wrap break-words text-[13px] leading-6 text-zinc-900">{part.answer}</p>
                  {part.citations.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {part.citations.map((c) => (
                        <span
                          key={c.chunk_id}
                          className="inline-flex items-center gap-1.5 rounded-full border border-zinc-100 bg-white px-2.5 py-1 text-[11px] font-medium text-zinc-700 shadow-sm"
                          title={c.snippet.slice(0, 280)}
                        >
                          <FileText className="h-3 w-3 shrink-0 text-zinc-400" aria-hidden />p. {c.page_number} · {c.section_type}
                        </span>
                      ))}
                    </div>
                  )}
                  {part.citations.length > 0 && (
                    <div className="mt-3 space-y-2">
                      {part.citations.map((c) => (
                        <div key={`${c.chunk_id}-snippet`} className="rounded-lg border border-zinc-100 bg-white px-3 py-2.5 shadow-sm">
                          <div className="text-[11px] font-medium text-zinc-500">
                            p. {c.page_number} · {c.section_type} · {c.chunk_id.slice(0, 8)}…
                          </div>
                          <p className="mt-1 text-[12px] leading-5 text-zinc-700">“{c.snippet}”</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
              <p className="text-[11px] leading-4 text-zinc-500">Detail — citation chips, faithfulness score, and full trace.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );

  // Portal to body so fixed positioning isn't clipped by any parent overflow/isolation stacking contexts.
  return createPortal(inner, document.body);
}

"use client";

import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Clock3, FileText, AlertCircle, X } from "lucide-react";
import type { CellUIState, ColumnDef, UploadedDoc } from "@/types/models";
import { GridCell } from "./Cell";
import { CellDetailDrawer } from "./CellDetailDrawer";

function cellKey(rowId: string, colId: string): string {
  return `${rowId}::${colId}`;
}

function DocStatus({ status }: { status: string }) {
  const s = status.toLowerCase();
  if (s === "ready") {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
        <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden />
        Ready
      </span>
    );
  }
  if (s === "indexing" || s === "parsing" || s === "uploaded") {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-700">
        <Clock3 className="h-3 w-3 shrink-0 animate-pulse" aria-hidden />
        Indexing
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-red-700">
      <AlertCircle className="h-3 w-3 shrink-0" aria-hidden />
      Error
    </span>
  );
}

function docTooltip(doc: UploadedDoc): string {
  const parts = [`ID: ${doc.id}`, `Status: ${doc.status}`];
  if (doc.total_pages != null) parts.push(`Pages: ${doc.total_pages}`);
  if (doc.chunk_count != null) parts.push(`Chunks: ${doc.chunk_count}`);
  if (doc.file_size_bytes != null) parts.push(`Size: ${(doc.file_size_bytes / 1024).toFixed(1)} KB`);
  return parts.join(" · ");
}

type Props = {
  rows: UploadedDoc[];
  cols: ColumnDef[];
  getCell: (rowId: string, colId: string) => CellUIState | undefined;
  onRemoveColumn: (colId: string) => void;
};

export function Grid({ rows, cols, getCell, onRemoveColumn }: Props) {
  const [expandedCellId, setExpandedCellId] = useState<string | null>(null);
  const [detailKey, setDetailKey] = useState<string | null>(null);
  const gridRef = useRef<HTMLDivElement>(null);

  const toggleExpand = useCallback((key: string) => {
    setExpandedCellId((prev) => (prev === key ? null : key));
  }, []);

  // Esc collapses expanded cell and/or detail panel
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (detailKey) setDetailKey(null);
        else if (expandedCellId) setExpandedCellId(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [expandedCellId, detailKey]);

  // Click outside expanded cell collapses it (does not affect detail panel)
  useEffect(() => {
    if (!expandedCellId) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest("[data-expanded-cell]")) return;
      if (target.closest("[data-detail-panel]")) return;
      setExpandedCellId(null);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [expandedCellId]);

  if (rows.length === 0) {
    return (
      <div className="flex min-h-[280px] items-center justify-center rounded-xl border border-dashed border-zinc-300 bg-zinc-50/40 p-8 text-center shadow-sm">
        <div>
          <p className="text-[13px] font-medium text-zinc-800">No documents yet</p>
          <p className="mt-1 text-[12px] leading-5 text-zinc-500">Upload a PDF or add the sample doc to create rows.</p>
        </div>
      </div>
    );
  }

  if (cols.length === 0) {
    // G01 container refactor: same outer token as populated state — rounded-xl / border-zinc-200 / shadow-sm / bg-white / overflow-hidden + isolate.
    // Sticky header/column remain relative to inner scroll port (overflow-auto), so sticky behavior is preserved.
    // Defensive per-corner rounding (rounded-tl/tr/bl/br) ensures outer radius is visible even if a browser
    // imperfectly clips position:sticky under overflow:hidden.
    return (
      <div className="isolate overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm">
        <div className="max-h-[560px] overflow-auto overscroll-contain">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="bg-zinc-900 text-white">
                <th className="sticky left-0 top-0 z-20 w-[200px] rounded-tl-xl bg-zinc-900 px-2.5 py-2.5 text-[11px] font-semibold uppercase tracking-widest shadow-[4px_0_12px_rgba(0,0,0,0.12)]">
                  Document
                </th>
                <th className="sticky top-0 z-10 rounded-tr-xl px-2.5 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-zinc-300">
                  No questions yet
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, rowIdx) => {
                const isLastRow = rowIdx === rows.length - 1;
                return (
                  <tr key={r.id} className="border-t border-zinc-200">
                    <td
                      className={`sticky left-0 z-10 w-[200px] border-r border-zinc-200 bg-white px-2.5 py-2.5 shadow-[4px_0_12px_rgba(0,0,0,0.06)] ${isLastRow ? "rounded-bl-xl" : ""}`}
                      title={docTooltip(r)}
                    >
                      <div className="flex items-start gap-2">
                        <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                        <div className="min-w-0 flex-1">
                          <div className="line-clamp-3 break-words text-[13px] font-medium leading-5 text-zinc-900">{r.filename}</div>
                          <div className="mt-1">
                            <DocStatus status={r.status} />
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className={`px-2.5 py-2.5 text-[12px] text-zinc-500 ${isLastRow ? "rounded-br-xl" : ""}`}>Add a question above to populate cells.</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  // Phase 3: Fixed-width grid columns (200px doc + 320px per question column), truncated with click-to-expand
  // Single-expand pattern reused from Phase 2/6: one cell open at a time, absolute overlay, badge/chips preserved
  const detailCell = (() => {
    if (!detailKey) return null;
    const [rowId, colId] = detailKey.split("::");
    const st = getCell(rowId, colId);
    const row = rows.find((r) => r.id === rowId);
    const col = cols.find((c) => c.id === colId);
    if (!row || !col) return null;
    return { row, col, state: st };
  })();

  return (
    <>
      {/* G01 container refactor — isolate + overflow-hidden keeps sticky via inner scroll port; per-corner rounded-* fallback for sticky clipping */}
      <div className="isolate overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm">
        <div ref={gridRef} className="max-h-[560px] overflow-auto overscroll-contain">
          <div
            className="min-w-max bg-zinc-200"
            style={{ display: "grid", gridTemplateColumns: `200px repeat(${cols.length}, 320px)`, gap: "1px" }}
          >
            {/* Header row — fixed widths, sticky; defensive corner rounding */}
            <div className="sticky left-0 top-0 z-30 rounded-tl-xl border-r border-zinc-800 bg-zinc-900 px-2.5 py-2.5 text-[11px] font-semibold uppercase tracking-widest text-white shadow-[4px_0_12px_rgba(0,0,0,0.18)]">
              Document
            </div>
            {cols.map((c, idx) => (
              <div
                key={c.id}
                className={`sticky top-0 z-20 bg-zinc-900 px-2.5 py-2.5 ${idx === cols.length - 1 ? "rounded-tr-xl" : ""}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="line-clamp-3 text-[12px] font-medium leading-4 text-white">{c.question}</span>
                  <button
                    onClick={() => onRemoveColumn(c.id)}
                    className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-zinc-400 hover:bg-zinc-800 hover:text-white focus:outline-none focus:ring-1 focus:ring-white/20"
                    aria-label={`Remove question ${c.question}`}
                    title="Remove column"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden />
                  </button>
                </div>
              </div>
            ))}

            {/* Rows — fixed 320px question cols, line-clamp-3 trunc, click-to-expand; bottom-row corner rounding */}
            {rows.map((row, rowIdx) => {
              const docKey = `doc::${row.id}`;
              const isDocExpanded = expandedCellId === docKey;
              const isLastRow = rowIdx === rows.length - 1;
              return (
                <Fragment key={`row-${row.id}`}>
                  {/* Document cell — also expandable, preserves fixed width */}
                  <div
                    role="button"
                    tabIndex={0}
                    aria-expanded={isDocExpanded}
                    onClick={() => toggleExpand(docKey)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        toggleExpand(docKey);
                      }
                    }}
                    className={`relative min-h-[64px] cursor-pointer border-r border-zinc-200 bg-white px-2.5 py-2.5 shadow-[4px_0_12px_rgba(0,0,0,0.06)] hover:bg-zinc-50/60 focus:outline-none focus:ring-1 focus:ring-zinc-300 ${isDocExpanded ? "z-30" : "sticky left-0 z-10"} ${isLastRow ? "rounded-bl-xl" : ""}`}
                    title={isDocExpanded ? undefined : docTooltip(row)}
                    data-expanded-cell={isDocExpanded ? "" : undefined}
                  >
                    {isDocExpanded ? (
                      <div className={`absolute left-0 right-0 top-0 z-30 min-h-[64px] rounded border border-zinc-200 bg-white p-2.5 shadow-[0_8px_24px_rgba(0,0,0,0.12)] ${isLastRow ? "rounded-bl-xl" : ""}`}>
                        <div className="flex items-start gap-2 pr-16">
                          <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                          <div className="min-w-0 flex-1">
                            <div className="break-words text-[13px] font-medium leading-5 text-zinc-900">{row.filename}</div>
                            <div className="mt-1">
                              <DocStatus status={row.status} />
                            </div>
                            <div className="mt-1.5 text-[11px] leading-4 text-zinc-500">{docTooltip(row)}</div>
                          </div>
                        </div>
                        <div className="absolute bottom-2 right-2 flex items-center gap-1">
                          <span className="inline-flex h-6 items-center rounded bg-zinc-900 px-2 text-[11px] font-medium text-white">Expanded</span>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setExpandedCellId(null);
                            }}
                            className="inline-flex h-6 w-6 items-center justify-center rounded border border-zinc-200 bg-white text-zinc-500 hover:bg-zinc-50"
                            aria-label="Collapse"
                            title="Collapse"
                          >
                            <X className="h-3.5 w-3.5" aria-hidden />
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex items-start gap-2">
                        <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                        <div className="min-w-0 flex-1">
                          <div className="line-clamp-3 break-words text-[13px] font-medium leading-5 text-zinc-900">{row.filename}</div>
                          <div className="mt-1">
                            <DocStatus status={row.status} />
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                  {cols.map((col, colIdx) => {
                    const key = cellKey(row.id, col.id);
                    const state = getCell(row.id, col.id);
                    const isExpanded = expandedCellId === key;
                    const isLastCol = colIdx === cols.length - 1;
                    const cornerClass = isLastRow && isLastCol ? "rounded-br-xl" : "";
                    return (
                      <div
                        key={key}
                        role="button"
                        tabIndex={0}
                        aria-expanded={isExpanded}
                        data-expanded-cell={isExpanded ? "" : undefined}
                        onClick={() => toggleExpand(key)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            toggleExpand(key);
                          }
                        }}
                        className={`relative min-h-[64px] cursor-pointer bg-white hover:bg-zinc-50/40 focus:outline-none focus:ring-1 focus:ring-inset focus:ring-zinc-300 ${cornerClass} ${isExpanded ? "z-20" : "z-0"}`}
                      >
                        <div
                          className={
                            isExpanded
                              ? `absolute left-0 right-0 top-0 z-20 min-h-[64px] rounded border border-zinc-200 bg-white shadow-[0_8px_24px_rgba(0,0,0,0.12)] ${cornerClass}`
                              : `h-full min-h-[64px] ${cornerClass}`
                          }
                        >
                          <GridCell state={state} isExpanded={isExpanded} onOpenDetail={() => setDetailKey(key)} />
                        </div>
                      </div>
                    );
                  })}
                </Fragment>
              );
            })}
          </div>
        </div>
      </div>

      <CellDetailDrawer
        open={!!detailCell}
        onClose={() => setDetailKey(null)}
        row={detailCell?.row ?? null}
        col={detailCell?.col ?? null}
        state={detailCell?.state}
      />
    </>
  );
}

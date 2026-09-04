"use client";

import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Clock3, FileText, AlertCircle, X, Trash2 } from "lucide-react";
import type { CellUIState, ColumnDef, UploadedDoc } from "@/types/models";
import { GridCell } from "./Cell";
import { CellDetailDrawer } from "./CellDetailDrawer";
import { CellOverlay } from "./CellOverlay";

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
  onRemoveRow: (rowId: string) => void;
};

export function Grid({ rows, cols, getCell, onRemoveColumn, onRemoveRow }: Props) {
  const gridOuterRef = useRef<HTMLDivElement>(null);
  const gridScrollRef = useRef<HTMLDivElement>(null);
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [anchorRect, setAnchorRect] = useState<DOMRect | null>(null);
  const [gridRect, setGridRect] = useState<DOMRect | null>(null);
  const [detailKey, setDetailKey] = useState<string | null>(null);
  const [confirmRowId, setConfirmRowId] = useState<string | null>(null);

  const closeOverlay = useCallback(() => {
    setExpandedKey(null);
    setAnchorRect(null);
    setGridRect(null);
  }, []);

  const openOverlay = useCallback((key: string, triggerEl: HTMLElement) => {
    const aRect = triggerEl.getBoundingClientRect();
    const gRect = gridOuterRef.current?.getBoundingClientRect() ?? triggerEl.getBoundingClientRect();
    setExpandedKey(key);
    setAnchorRect(aRect);
    setGridRect(gRect);
  }, []);

  const toggleCell = useCallback(
    (key: string, el: HTMLElement) => {
      if (expandedKey === key) {
        closeOverlay();
      } else {
        openOverlay(key, el);
      }
    },
    [expandedKey, closeOverlay, openOverlay],
  );

  const handleOpenDetail = useCallback(
    (key: string) => {
      closeOverlay();
      setDetailKey(key);
    },
    [closeOverlay],
  );

  // Esc: detail first, then overlay, then row-confirm
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (confirmRowId) setConfirmRowId(null);
        else if (detailKey) setDetailKey(null);
        else if (expandedKey) closeOverlay();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [detailKey, expandedKey, closeOverlay, confirmRowId]);

  // Click outside overlay closes it (approved data-cell-trigger / data-cell-overlay)
  useEffect(() => {
    if (!expandedKey) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest("[data-cell-overlay]")) return;
      if (target.closest("[data-cell-trigger]")) return;
      if (target.closest("[data-detail-panel]")) return;
      closeOverlay();
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [expandedKey, closeOverlay]);

  // Close on scroll (simpler, less jitter) — grid scroll + window scroll
  useEffect(() => {
    if (!expandedKey) return;
    const scrollEl = gridScrollRef.current;
    const onScroll = () => closeOverlay();
    scrollEl?.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      scrollEl?.removeEventListener("scroll", onScroll);
      window.removeEventListener("scroll", onScroll);
    };
  }, [expandedKey, closeOverlay]);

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
    return (
      <div ref={gridOuterRef} className="isolate overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm">
        <div ref={gridScrollRef} className="argus-grid-scroll max-h-[560px] overflow-auto overscroll-contain">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="bg-zinc-900 text-white">
                <th className="sticky left-0 top-0 z-20 w-[200px] rounded-tl-xl bg-zinc-900 px-2.5 py-2 text-[11px] font-semibold uppercase tracking-widest shadow-[4px_0_12px_rgba(0,0,0,0.12)]">
                  Document
                </th>
                <th className="sticky top-0 z-10 rounded-tr-xl px-2.5 py-2 text-left text-[11px] font-semibold uppercase tracking-widest text-zinc-300">
                  No questions yet
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, rowIdx) => {
                const isLastRow = rowIdx === rows.length - 1;
                const isConfirming = confirmRowId === r.id;
                return (
                  <tr key={r.id} className="group border-t border-zinc-200">
                    <td
                      className={`sticky left-0 z-10 w-[200px] border-r border-zinc-200 bg-white px-2.5 py-2 shadow-[4px_0_12px_rgba(0,0,0,0.06)] ${isLastRow ? "rounded-bl-xl" : ""}`}
                      title={docTooltip(r)}
                    >
                      <div className="flex items-start gap-2">
                        <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                        <div className="min-w-0 flex-1">
                          <div className="line-clamp-3 break-words text-[13px] font-medium leading-5 text-zinc-900">{r.filename}</div>
                          {isConfirming ? (
                            <div className="mt-1.5 rounded-md border border-amber-200 bg-amber-50 px-2 py-1.5">
                              <p className="text-[11px] font-medium leading-tight text-amber-800">Remove this file?</p>
                              <div className="mt-1.5 flex gap-1.5">
                                <button
                                  onClick={() => {
                                    onRemoveRow(r.id);
                                    setConfirmRowId(null);
                                  }}
                                  className="rounded-md bg-zinc-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-zinc-800 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                                >
                                  Confirm
                                </button>
                                <button
                                  onClick={() => setConfirmRowId(null)}
                                  className="rounded-md border border-zinc-300 bg-white px-2 py-1 text-[11px] font-medium text-zinc-700 hover:bg-zinc-50 focus:outline-none focus:ring-1 focus:ring-zinc-300"
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          ) : (
                            <div className="mt-1">
                              <DocStatus status={r.status} />
                            </div>
                          )}
                        </div>
                        {!isConfirming && (
                          <button
                            onClick={() => setConfirmRowId(r.id)}
                            className="ml-auto inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-zinc-300 opacity-0 transition-opacity hover:bg-zinc-100 hover:text-red-600 focus:opacity-100 focus:outline-none focus:ring-1 focus:ring-zinc-300 group-hover:opacity-100"
                            aria-label={`Remove document ${r.filename}`}
                            title="Remove document"
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden />
                          </button>
                        )}
                      </div>
                    </td>
                    <td className={`px-2.5 py-2 text-[12px] text-zinc-500 ${isLastRow ? "rounded-br-xl" : ""}`}>Add a question above to populate cells.</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  const detailCell = (() => {
    if (!detailKey) return null;
    const [rowId, colId] = detailKey.split("::");
    const st = getCell(rowId, colId);
    const row = rows.find((r) => r.id === rowId);
    const col = cols.find((c) => c.id === colId);
    if (!row || !col) return null;
    return { row, col, state: st };
  })();

  const expandedState = expandedKey ? (() => {
    const [rowId, colId] = expandedKey.split("::");
    return getCell(rowId, colId);
  })() : undefined;

  return (
    <>
      <div ref={gridOuterRef} className="isolate overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm">
        <div ref={gridScrollRef} className="argus-grid-scroll max-h-[560px] overflow-auto overscroll-contain">
          <div
            className="min-w-max bg-zinc-200"
            style={{ display: "grid", gridTemplateColumns: `200px repeat(${cols.length}, 320px)`, gap: "1px" }}
          >
            {/* Header — sticky, compact py-2 for Hebbia density */}
            <div className="sticky left-0 top-0 z-30 rounded-tl-xl border-r border-zinc-800 bg-zinc-900 px-2.5 py-2 text-[11px] font-semibold uppercase tracking-widest text-white shadow-[4px_0_12px_rgba(0,0,0,0.18)]">
              Document
            </div>
            {cols.map((c, idx) => (
              <div
                key={c.id}
                className={`sticky top-0 z-20 bg-zinc-900 px-2.5 py-2 ${idx === cols.length - 1 ? "rounded-tr-xl" : ""}`}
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

            {/* Rows — compact 48px min, tighter p-2, Hebbia thin borders */}
            {rows.map((row, rowIdx) => {
              const isLastRow = rowIdx === rows.length - 1;
              const isConfirming = confirmRowId === row.id;
              return (
                <Fragment key={`row-${row.id}`}>
                  {/* Document cell — sticky, tooltip only (no expansion per Q5) */}
                  <div
                    className={`group sticky left-0 z-10 flex min-h-[48px] items-start gap-2 border-r border-zinc-200 bg-white px-2.5 py-2 shadow-[4px_0_12px_rgba(0,0,0,0.06)] ${isLastRow ? "rounded-bl-xl" : ""}`}
                    title={docTooltip(row)}
                  >
                    <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                    <div className="min-w-0 flex-1">
                      <div className="line-clamp-3 break-words text-[13px] font-medium leading-5 text-zinc-900">{row.filename}</div>
                      {isConfirming ? (
                        <div className="mt-1.5 rounded-md border border-amber-200 bg-amber-50 px-2 py-1.5">
                          <p className="text-[11px] font-medium leading-tight text-amber-800">Remove this file?</p>
                          <div className="mt-1.5 flex gap-1.5">
                            <button
                              onClick={() => {
                                onRemoveRow(row.id);
                                setConfirmRowId(null);
                              }}
                              className="rounded-md bg-zinc-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-zinc-800 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                            >
                              Confirm
                            </button>
                            <button
                              onClick={() => setConfirmRowId(null)}
                              className="rounded-md border border-zinc-300 bg-white px-2 py-1 text-[11px] font-medium text-zinc-700 hover:bg-zinc-50 focus:outline-none focus:ring-1 focus:ring-zinc-300"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div className="mt-1">
                          <DocStatus status={row.status} />
                        </div>
                      )}
                    </div>
                    {!isConfirming && (
                      <button
                        onClick={() => setConfirmRowId(row.id)}
                        className="ml-auto inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-zinc-300 opacity-0 transition-opacity hover:bg-zinc-100 hover:text-red-600 focus:opacity-100 focus:outline-none focus:ring-1 focus:ring-zinc-300 group-hover:opacity-100"
                        aria-label={`Remove document ${row.filename}`}
                        title="Remove document"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden />
                      </button>
                    )}
                  </div>
                  {cols.map((col, colIdx) => {
                    const key = cellKey(row.id, col.id);
                    const state = getCell(row.id, col.id);
                    const isExpanded = expandedKey === key;
                    const isLastCol = colIdx === cols.length - 1;
                    const cornerClass = isLastRow && isLastCol ? "rounded-br-xl" : "";
                    return (
                      <div
                        key={key}
                        role="button"
                        tabIndex={0}
                        aria-expanded={isExpanded}
                        data-cell-trigger=""
                        onClick={(e) => toggleCell(key, e.currentTarget)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            toggleCell(key, e.currentTarget as HTMLElement);
                          }
                        }}
                        className={`relative flex min-h-[48px] cursor-pointer flex-col bg-white hover:bg-zinc-50/60 focus:outline-none focus-visible:ring-1 focus-visible:ring-zinc-300 ${cornerClass} ${isExpanded ? "ring-1 ring-inset ring-zinc-900/10" : ""}`}
                      >
                        <GridCell state={state} isExpanded={false} />
                      </div>
                    );
                  })}
                </Fragment>
              );
            })}
          </div>
        </div>
      </div>

      {/* Floating overlay — anchored to cell, clamped to grid container, never breaks layout */}
      {expandedKey && anchorRect && gridRect && (
        <CellOverlay anchorRect={anchorRect} gridRect={gridRect} onClose={closeOverlay}>
          <GridCell state={expandedState} isExpanded onOpenDetail={() => handleOpenDetail(expandedKey)} />
        </CellOverlay>
      )}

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

"use client";

import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Clock3, FileText, AlertCircle, X, Eye } from "lucide-react";
import type { CellUIState, ColumnDef, UploadedDoc } from "@/types/models";
import { GridCell } from "./Cell";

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
    return (
      <div className="overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm">
        <div className="max-h-[560px] overflow-auto overscroll-contain">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="bg-zinc-900 text-white">
                <th className="sticky left-0 top-0 z-20 w-[200px] bg-zinc-900 px-2.5 py-2.5 text-[11px] font-semibold uppercase tracking-widest shadow-[4px_0_12px_rgba(0,0,0,0.12)]">
                  Document
                </th>
                <th className="sticky top-0 z-10 px-2.5 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-zinc-300">
                  No questions yet
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-zinc-200">
                  <td
                    className="sticky left-0 z-10 w-[200px] border-r border-zinc-200 bg-white px-2.5 py-2.5 shadow-[4px_0_12px_rgba(0,0,0,0.06)]"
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
                  <td className="px-2.5 py-2.5 text-[12px] text-zinc-500">Add a question above to populate cells.</td>
                </tr>
              ))}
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
      <div className="overflow-hidden rounded-xl border border-zinc-200 bg-zinc-200 shadow-sm">
        <div ref={gridRef} className="max-h-[560px] overflow-auto overscroll-contain">
          <div
            className="min-w-max bg-zinc-200"
            style={{ display: "grid", gridTemplateColumns: `200px repeat(${cols.length}, 320px)`, gap: "1px" }}
          >
            {/* Header row — fixed widths, sticky */}
            <div className="sticky left-0 top-0 z-30 border-r border-zinc-800 bg-zinc-900 px-2.5 py-2.5 text-[11px] font-semibold uppercase tracking-widest text-white shadow-[4px_0_12px_rgba(0,0,0,0.18)]">
              Document
            </div>
            {cols.map((c) => (
              <div key={c.id} className="sticky top-0 z-20 bg-zinc-900 px-2.5 py-2.5">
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

            {/* Rows — fixed 320px question cols, line-clamp-3 trunc, click-to-expand */}
            {rows.map((row) => {
              const docKey = `doc::${row.id}`;
              const isDocExpanded = expandedCellId === docKey;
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
                    className={`relative min-h-[64px] cursor-pointer border-r border-zinc-200 bg-white px-2.5 py-2.5 shadow-[4px_0_12px_rgba(0,0,0,0.06)] hover:bg-zinc-50/60 focus:outline-none focus:ring-1 focus:ring-zinc-300 ${isDocExpanded ? "z-30" : "sticky left-0 z-10"}`}
                    title={isDocExpanded ? undefined : docTooltip(row)}
                    data-expanded-cell={isDocExpanded ? "" : undefined}
                  >
                    {isDocExpanded ? (
                      <div className="absolute left-0 right-0 top-0 z-30 min-h-[64px] rounded border border-zinc-200 bg-white p-2.5 shadow-[0_8px_24px_rgba(0,0,0,0.12)]">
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
                  {cols.map((col) => {
                    const key = cellKey(row.id, col.id);
                    const state = getCell(row.id, col.id);
                    const isExpanded = expandedCellId === key;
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
                        className={`relative min-h-[64px] cursor-pointer bg-white hover:bg-zinc-50/40 focus:outline-none focus:ring-1 focus:ring-inset focus:ring-zinc-300 ${isExpanded ? "z-20" : "z-0"}`}
                      >
                        <div className={isExpanded ? "absolute left-0 right-0 top-0 z-20 min-h-[64px] rounded border border-zinc-200 bg-white shadow-[0_8px_24px_rgba(0,0,0,0.12)]" : "h-full min-h-[64px]"}>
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

      {detailCell && (
        <div
          data-detail-panel=""
          className="mt-3 overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm"
          role="dialog"
          aria-label="Cell detail"
        >
          <div className="flex items-center justify-between border-b border-zinc-200 bg-zinc-50 px-4 py-3">
            <div className="flex items-center gap-2 text-[12px] font-semibold text-zinc-900">
              <Eye className="h-3.5 w-3.5 text-zinc-500" aria-hidden />
              Cell detail
              <span className="font-normal text-zinc-500">
                — {detailCell.row.filename} · {detailCell.col.question.slice(0, 64)}
                {detailCell.col.question.length > 64 ? "…" : ""}
              </span>
            </div>
            <button
              onClick={() => setDetailKey(null)}
              className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-zinc-200 bg-white text-zinc-500 hover:bg-zinc-50 hover:text-zinc-700 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1"
              aria-label="Close detail panel"
              title="Close"
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
          </div>
          <div className="px-4 py-4">
            {!detailCell.state || !detailCell.state.cell ? (
              <p className="text-[13px] leading-5 text-zinc-500">
                {detailCell.state?.status === "error"
                  ? detailCell.state.error ?? "Query failed."
                  : detailCell.state?.status === "queued"
                    ? "Queued — waiting to run."
                    : detailCell.state?.status === "retrieving"
                      ? "Retrieving — hybrid search in progress."
                      : detailCell.state?.status === "generating"
                        ? "Generating — grounded answer in progress."
                        : "No data for this cell yet."}
              </p>
            ) : detailCell.state.cell.status === "blocked" ? (
              <div>
                <p className="text-[13px] italic leading-5 text-zinc-600">
                  {(detailCell.state.cell as NonNullable<typeof detailCell.state.cell>).parts[0]?.answer ?? "not enough information"}
                </p>
                <p className="mt-2 text-[11px] leading-4 text-zinc-500">
                  Blocked — no citing chunks. Faithfulness:{" "}
                  {(detailCell.state.cell as NonNullable<typeof detailCell.state.cell>).parts[0]?.faithfulness_score ?? "—"} · Confidence: blocked
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {(detailCell.state.cell as NonNullable<typeof detailCell.state.cell>).parts.map((part, idx) => (
                  <div key={idx} className={idx > 0 ? "border-t border-zinc-100 pt-4" : ""}>
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-[11px] font-semibold uppercase tracking-widest text-zinc-500">
                        {(detailCell.state!.cell as NonNullable<typeof detailCell.state.cell>).parts.length > 1 ? `Part ${idx + 1}` : "Answer"}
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
                            className="inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-1 text-[11px] font-medium text-zinc-700"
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
                          <div key={`${c.chunk_id}-snippet`} className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2">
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
                <p className="text-[11px] leading-4 text-zinc-500">
                  Detail panel — citation chips, faithfulness score, and full trace.
                </p>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

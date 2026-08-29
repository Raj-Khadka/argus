"use client";

import { Fragment } from "react";
import { CheckCircle2, Clock3, FileText, AlertCircle, X } from "lucide-react";
import type { CellUIState, ColumnDef, UploadedDoc } from "@/types/models";
import { GridCell } from "./Cell";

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
  if (rows.length === 0) {
    return (
      <div className="flex min-h-[280px] items-center justify-center rounded-xl border border-dashed border-zinc-300 bg-zinc-50/40 p-8 text-center shadow-sm">
        <div>
          <p className="text-[13px] font-medium text-zinc-800">No documents yet</p>
          <p className="mt-1 text-[12px] leading-5 text-zinc-500">Upload a PDF above to create rows. The sample doc can be reseeded with “Add sample doc”.</p>
        </div>
      </div>
    );
  }

  if (cols.length === 0) {
    return (
      <div className="overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm">
        <div className="max-h-[520px] overflow-auto overscroll-contain">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="bg-zinc-900 text-white">
                <th className="sticky left-0 top-0 z-20 w-[260px] bg-zinc-900 px-3 py-3 text-[11px] font-semibold uppercase tracking-widest shadow-[4px_0_12px_rgba(0,0,0,0.12)]">
                  Document
                </th>
                <th className="sticky top-0 z-10 px-3 py-3 text-left text-[11px] font-semibold uppercase tracking-widest text-zinc-300">
                  No questions yet
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-zinc-200">
                  <td
                    className="sticky left-0 z-10 w-[260px] border-r border-zinc-200 bg-white px-3 py-3 shadow-[4px_0_12px_rgba(0,0,0,0.06)]"
                    title={docTooltip(r)}
                  >
                    <div className="flex items-start gap-2">
                      <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[13px] font-medium leading-tight text-zinc-900">{r.filename}</div>
                        <div className="mt-1">
                          <DocStatus status={r.status} />
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="px-3 py-3 text-[12px] text-zinc-500">Add a question above to populate cells.</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  // Hebbia-style: fixed doc column (sticky left + solid bg + right border/shadow), independent horizontal scroll confined to grid container.
  // gap-px grid lines via bg-zinc-200. Dark header on light page: white on zinc-900 = 17.7:1.
  return (
    <div className="overflow-hidden rounded-xl border border-zinc-200 bg-zinc-200 shadow-sm">
      {/* constrained viewport — both axes scroll here, page itself never stretches */}
      <div className="max-h-[520px] overflow-auto overscroll-contain">
        <div
          className="min-w-max bg-zinc-200"
          style={{ display: "grid", gridTemplateColumns: `260px repeat(${cols.length}, minmax(300px, 1fr))`, gap: "1px" }}
        >
          {/* Header row */}
          <div className="sticky left-0 top-0 z-30 border-r border-zinc-800 bg-zinc-900 px-3 py-3 text-[11px] font-semibold uppercase tracking-widest text-white shadow-[4px_0_12px_rgba(0,0,0,0.18)]">
            Document
          </div>
          {cols.map((c) => (
            <div key={c.id} className="sticky top-0 z-20 bg-zinc-900 px-3 py-3">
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

          {/* Rows */}
          {rows.map((row) => (
            <Fragment key={`row-${row.id}`}>
              <div
                className="sticky left-0 z-10 border-r border-zinc-200 bg-white px-3 py-3 shadow-[4px_0_12px_rgba(0,0,0,0.06)]"
                title={docTooltip(row)}
              >
                <div className="flex items-start gap-2">
                  <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13px] font-medium leading-tight text-zinc-900">{row.filename}</div>
                    <div className="mt-1">
                      <DocStatus status={row.status} />
                    </div>
                  </div>
                </div>
              </div>
              {cols.map((col) => {
                const state = getCell(row.id, col.id);
                return (
                  <div key={`${row.id}::${col.id}`} className="min-h-[96px] bg-white">
                    <GridCell state={state} />
                  </div>
                );
              })}
            </Fragment>
          ))}
        </div>
      </div>
    </div>
  );
}

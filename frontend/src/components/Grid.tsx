"use client";

import { Fragment } from "react";
import type { CellUIState, ColumnDef, UploadedDoc } from "@/types/models";
import { GridCell } from "./Cell";

type Props = {
  rows: UploadedDoc[];
  cols: ColumnDef[];
  getCell: (rowId: string, colId: string) => CellUIState | undefined;
  onRemoveColumn: (colId: string) => void;
};

export function Grid({ rows, cols, getCell, onRemoveColumn }: Props) {
  if (rows.length === 0) {
    return (
      <div className="flex min-h-[280px] items-center justify-center border border-dashed border-zinc-300 bg-zinc-50/60 p-8 text-center">
        <div>
          <p className="text-[13px] font-medium text-zinc-700">No documents yet</p>
          <p className="mt-1 text-[12px] text-zinc-500">Upload a PDF above to create rows. The sample doc can be reseeded with “Add sample doc”.</p>
        </div>
      </div>
    );
  }

  if (cols.length === 0) {
    return (
      <div className="border border-zinc-200 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="bg-zinc-900 text-white">
                <th className="sticky left-0 z-10 w-[240px] bg-zinc-900 px-3 py-2 text-[11px] font-semibold uppercase tracking-widest">Document</th>
                <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-widest text-zinc-400">No questions yet</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-zinc-200">
                  <td className="sticky left-0 z-10 w-[240px] bg-white px-3 py-3">
                    <div className="text-[13px] font-medium leading-tight text-zinc-800">{r.filename}</div>
                    <div className="text-[11px] text-zinc-500">
                      {r.total_pages ? `${r.total_pages} pp` : ""} {r.chunk_count ? `· ${r.chunk_count} chunks` : ""}
                    </div>
                  </td>
                  <td className="px-3 py-3 text-[12px] text-zinc-400">Add a question above to populate cells.</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  // Spreadsheet: fixed first col, sticky header, gap-px grid lines via bg
  return (
    <div className="overflow-auto border border-zinc-200 bg-zinc-200">
      <div
        className="min-w-max bg-zinc-200"
        style={{ display: "grid", gridTemplateColumns: `240px repeat(${cols.length}, minmax(280px, 1fr))`, gap: "1px" }}
      >
        {/* Header row */}
        <div className="sticky left-0 top-0 z-20 bg-zinc-900 px-3 py-2.5 text-[11px] font-semibold uppercase tracking-widest text-white">
          Document
        </div>
        {cols.map((c) => (
          <div key={c.id} className="sticky top-0 z-10 bg-zinc-900 px-3 py-2.5">
            <div className="flex items-start justify-between gap-2">
              <span className="line-clamp-3 text-[12px] font-medium leading-4 text-white">{c.question}</span>
              <button
                onClick={() => onRemoveColumn(c.id)}
                className="shrink-0 rounded-sm px-1 py-0.5 text-[11px] text-zinc-400 hover:bg-zinc-800 hover:text-white"
                aria-label={`Remove question ${c.question}`}
                title="Remove column"
              >
                ×
              </button>
            </div>
          </div>
        ))}

        {/* Rows */}
        {rows.map((row) => (
          <Fragment key={`row-${row.id}`}>
            <div className="sticky left-0 z-10 bg-white px-3 py-3">
              <div className="text-[13px] font-medium leading-tight text-zinc-800">{row.filename}</div>
              <div className="mt-0.5 text-[11px] leading-tight text-zinc-500">
                <span className="font-mono text-[11px]">{row.id.slice(0, 8)}</span>
                {row.total_pages ? ` · ${row.total_pages} pp` : ""}
                {row.chunk_count ? ` · ${row.chunk_count} ch` : ""}
              </div>
            </div>
            {cols.map((col) => {
              const state = getCell(row.id, col.id);
              return (
                <div key={`${row.id}::${col.id}`} className="min-h-[88px] bg-white">
                  <GridCell state={state} />
                </div>
              );
            })}
          </Fragment>
        ))}
      </div>
    </div>
  );
}

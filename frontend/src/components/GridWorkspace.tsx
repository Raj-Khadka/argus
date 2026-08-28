"use client";

import { useState } from "react";
import { useArgusGrid } from "@/hooks/useArgusGrid";
import { Grid } from "./Grid";
import { UploadScreen } from "./UploadScreen";
import type { UploadedDoc } from "@/types/models";

const SAMPLE_DOC: UploadedDoc = {
  id: "43d3fb32-3396-4ccb-8669-2af26de4a257",
  filename: "HDFC Q1 FY2027 (sample)",
  status: "ready",
  total_pages: 4,
  chunk_count: 4,
};

export function GridWorkspace() {
  const { rows, cols, getCell, addColumn, appendRows, removeColumn, clearGrid } = useArgusGrid();
  const [questionDraft, setQuestionDraft] = useState("");
  const [sampleAdded, setSampleAdded] = useState(false);

  const handleAddColumn = () => {
    const q = questionDraft.trim();
    if (!q) return;
    if (rows.length === 0) {
      // still add column header; no fan-out needed, but give feedback
    }
    addColumn(q, rows);
    setQuestionDraft("");
  };

  const handleAddSample = () => {
    if (rows.find((r) => r.id === SAMPLE_DOC.id)) return;
    appendRows([SAMPLE_DOC], cols);
    setSampleAdded(true);
  };

  return (
    <div className="mx-auto w-full max-w-[1280px] px-4 py-6">
      {/* Top bar — analyst tool, not marketing */}
      <header className="mb-6 flex flex-col gap-3 border-b border-zinc-200 pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-baseline gap-3">
            <h1 className="text-[18px] font-semibold tracking-tight text-zinc-900">Argus</h1>
            <span className="rounded-sm bg-zinc-900 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-widest text-white">
              Grid Workspace
            </span>
            <span className="text-[11px] text-zinc-500">Phase 5 · rows = docs · cols = questions</span>
          </div>
          <p className="mt-1 max-w-xl text-[12px] leading-4 text-zinc-500">
            Spreadsheet-native analysis. Every cell is one <span className="font-mono text-zinc-700">POST /query</span> per row × column, citations pending detail panel (Phase 6).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-zinc-500">
            {rows.length} doc{rows.length !== 1 ? "s" : ""} · {cols.length} question{cols.length !== 1 ? "s" : ""}
          </span>
          <button
            onClick={clearGrid}
            className="rounded-sm border border-zinc-200 px-2.5 py-1 text-[12px] text-zinc-600 hover:bg-zinc-50"
          >
            Clear grid
          </button>
        </div>
      </header>

      {/* Upload + sample */}
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <div className="flex flex-col gap-3">
          <UploadScreen currentCols={cols} onAppendRows={appendRows} />
          <div className="rounded-sm border border-zinc-200 bg-white p-3">
            <div className="text-[12px] font-medium text-zinc-700">Sample doc</div>
            <p className="mt-1 text-[12px] leading-4 text-zinc-500">
              Reuses the already ingested <span className="font-mono text-zinc-700">{SAMPLE_DOC.id.slice(0, 8)}…</span> on Qdrant Cloud.
            </p>
            <button
              onClick={handleAddSample}
              disabled={rows.some((r) => r.id === SAMPLE_DOC.id)}
              className="mt-3 w-full rounded-sm bg-zinc-900 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-zinc-800 disabled:cursor-not-allowed disabled:bg-zinc-400"
            >
              {rows.some((r) => r.id === SAMPLE_DOC.id) ? "Sample added" : "Add sample doc — reuse without re-ingest"}
            </button>
            {!sampleAdded && rows.length === 0 && (
              <p className="mt-2 text-[11px] text-zinc-400">Tip: add the sample to verify the three required questions without uploading.</p>
            )}
          </div>
        </div>

        {/* Grid + add-column */}
        <div className="flex flex-col gap-3">
          <div className="rounded-sm border border-zinc-200 bg-white p-3">
            <label className="block text-[11px] font-semibold uppercase tracking-widest text-zinc-600">Add a question as a new column</label>
            <div className="mt-2 flex gap-2">
              <input
                value={questionDraft}
                onChange={(e) => setQuestionDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleAddColumn();
                  }
                }}
                placeholder='e.g. What was consolidated revenue growth YoY? or What is CAR and CEO favorite color?'
                className="flex-1 rounded-sm border border-zinc-300 bg-white px-3 py-2 text-[13px] text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
              <button
                onClick={handleAddColumn}
                disabled={!questionDraft.trim()}
                className="shrink-0 rounded-sm bg-zinc-900 px-4 py-2 text-[13px] font-medium text-white hover:bg-zinc-800 disabled:cursor-not-allowed disabled:bg-zinc-300"
              >
                Add column
              </button>
            </div>
            <p className="mt-1.5 text-[11px] text-zinc-500">
              Applies to all rows at once — one <span className="font-mono">POST /query</span> per row, concurrently (
              <span className="font-mono">Promise.allSettled</span> so one failure doesn’t block siblings). Try an unanswerable question to see <em>blocked</em> vs <em>error</em>.
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {[
                "What was HDFC Bank consolidated revenue growth YoY in Q1 FY2027?",
                "What is the capital adequacy ratio (CAR) in Q1 FY2027?",
                "What is the CEO favorite color?",
              ].map((q) => (
                <button
                  key={q}
                  onClick={() => setQuestionDraft(q)}
                  className="rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-1 text-[11px] text-zinc-700 hover:bg-white"
                >
                  {q.slice(0, 44)}…
                </button>
              ))}
            </div>
          </div>

          <Grid rows={rows} cols={cols} getCell={getCell} onRemoveColumn={removeColumn} />

          {/* Legend — accessible, not color alone */}
          <div className="rounded-sm border border-zinc-200 bg-zinc-50 px-3 py-2">
            <div className="text-[11px] font-semibold uppercase tracking-widest text-zinc-600">Legend</div>
            <div className="mt-1.5 flex flex-wrap gap-3 text-[11px]">
              <span>
                <span className="mr-1 text-emerald-600">● High</span>
                <span className="text-zinc-500">≥0.85 faithfulness & top_score≥0.03</span>
              </span>
              <span className="text-amber-700">● Med</span>
              <span className="text-orange-700">● Low</span>
              <span className="text-zinc-600">○ Blocked</span>
              <span className="text-red-700">⚠ Error</span>
            </div>
            <p className="mt-1 text-[11px] text-zinc-500">
              <em>Blocked</em> = “not enough information” guardrail (top_score&lt;0.02 or model fallback). <em>Error</em> = infra (e.g. Groq 429) — visibly distinct per spec, never conflated.
            </p>
            <p className="mt-1 text-[11px] text-zinc-400">
              Frontend simulates queued→retrieving→generating; API is synchronous per Phase 4 — true streaming is a Phase 8 gap.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

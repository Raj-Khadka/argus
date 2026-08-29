"use client";

import { useState } from "react";
import {
  Plus,
  Trash2,
  ShieldCheck,
  ShieldAlert,
  ShieldX,
  Ban,
  AlertTriangle,
  Sparkles,
} from "lucide-react";
import { useArgusGrid } from "@/hooks/useArgusGrid";
import { Grid } from "./Grid";
import { UploadScreen } from "./UploadScreen";
import type { UploadedDoc } from "@/types/models";

const QUICK_CHIPS: { label: string; question: string }[] = [
  { label: "Consolidated Revenue", question: "What was the consolidated revenue growth year-over-year?" },
  { label: "CAR", question: "What is the capital adequacy ratio (CAR)?" },
  { label: "Net Profit", question: "What was the net profit for the period?" },
  { label: "Risk Factors", question: "What are the primary risk factors disclosed?" },
];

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
      <header className="mb-6 flex flex-col gap-4 border-b border-zinc-200 pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-baseline gap-3">
            <h1 className="text-[23px] font-semibold tracking-tight text-zinc-900">Argus</h1>
            <span className="rounded-md bg-zinc-900 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-widest text-white">
              Grid Workspace
            </span>
          </div>
          <p className="mt-1.5 max-w-xl text-[13px] leading-5 text-zinc-600">
            Upload filings, ask questions, verify with citations.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-[12px] text-zinc-500">
            {rows.length} doc{rows.length !== 1 ? "s" : ""} · {cols.length} question{cols.length !== 1 ? "s" : ""}
          </span>
          <button
            onClick={clearGrid}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-[12px] font-medium text-zinc-600 shadow-sm hover:border-zinc-300 hover:bg-zinc-50 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden />
            Clear grid
          </button>
        </div>
      </header>

      {/* Upload + sample — left rail fixed width, right grid fills and constrains scroll internally (min-w-0 critical) */}
      <div className="grid gap-5 lg:grid-cols-[360px_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <UploadScreen currentCols={cols} onAppendRows={appendRows} />
          <div className="rounded-xl border border-zinc-200 bg-white p-4 shadow-sm">
            <div className="flex items-center gap-2 text-[12px] font-semibold text-zinc-900">
              <Sparkles className="h-3.5 w-3.5 text-zinc-500" aria-hidden />
              Sample doc
            </div>
            <p className="mt-1 text-[12px] leading-4 text-zinc-500">
              Reuses the already ingested <span className="font-mono text-zinc-600">{SAMPLE_DOC.id.slice(0, 8)}…</span> filing.
            </p>
            <button
              onClick={handleAddSample}
              disabled={rows.some((r) => r.id === SAMPLE_DOC.id)}
              className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-2 text-[13px] font-medium text-white shadow-sm hover:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1 disabled:cursor-not-allowed disabled:bg-zinc-400"
            >
              <Plus className="h-4 w-4" aria-hidden />
              {rows.some((r) => r.id === SAMPLE_DOC.id) ? "Sample added" : "Add sample doc"}
            </button>
            {!sampleAdded && rows.length === 0 && (
              <p className="mt-2 text-[11px] leading-4 text-zinc-500">Tip: try the sample to see the grid without uploading.</p>
            )}
          </div>
        </div>

        {/* Grid + add-column — min-w-0 ensures grid's horizontal scroll stays confined (page never stretches) */}
        <div className="flex min-w-0 flex-col gap-4">
          <div className="rounded-xl border border-zinc-200 bg-white p-4 shadow-sm">
            <label className="block text-[11px] font-semibold uppercase tracking-widest text-zinc-700">Add a question as a new column</label>
            <div className="mt-3 flex gap-2">
              <input
                value={questionDraft}
                onChange={(e) => setQuestionDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleAddColumn();
                  }
                }}
                placeholder="e.g. What was consolidated revenue growth YoY?"
                className="flex-1 rounded-lg border border-zinc-300 bg-white px-3 py-2.5 text-[13px] text-zinc-900 placeholder:text-zinc-500 shadow-sm focus:border-zinc-900 focus:outline-none focus:ring-2 focus:ring-zinc-900/10"
              />
              <button
                onClick={handleAddColumn}
                disabled={!questionDraft.trim()}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-zinc-900 px-5 py-2.5 text-[13px] font-medium text-white shadow-sm hover:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1 disabled:cursor-not-allowed disabled:bg-zinc-300"
              >
                <Plus className="h-4 w-4" aria-hidden />
                Add column
              </button>
            </div>
            <p className="mt-2 text-[11px] leading-4 text-zinc-500">
              One question creates a new column — answered for every document at once. Try an unanswerable question to see <em>Blocked</em> vs <em>Error</em>.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {QUICK_CHIPS.map(({ label, question }) => (
                <button
                  key={label}
                  onClick={() => setQuestionDraft(question)}
                  className="rounded-full border border-zinc-200 bg-zinc-50 px-3 py-1.5 text-[12px] font-medium text-zinc-700 shadow-sm hover:border-zinc-300 hover:bg-white focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1"
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="min-w-0">
            <Grid rows={rows} cols={cols} getCell={getCell} onRemoveColumn={removeColumn} />
          </div>

          {/* Legend — accessible: icon + label, never color alone */}
          <div className="rounded-xl border border-zinc-200 bg-white px-4 py-3 shadow-sm">
            <div className="text-[11px] font-semibold uppercase tracking-widest text-zinc-700">Legend</div>
            <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px]">
              <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden /> High
                <span className="font-normal text-zinc-500">≥0.85 faithfulness & top_score≥0.03</span>
              </span>
              <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                <ShieldAlert className="h-3.5 w-3.5" aria-hidden /> Med
              </span>
              <span className="inline-flex items-center gap-1 font-medium text-orange-800">
                <ShieldX className="h-3.5 w-3.5" aria-hidden /> Low
              </span>
              <span className="inline-flex items-center gap-1 font-medium text-zinc-600">
                <Ban className="h-3.5 w-3.5" aria-hidden /> Blocked
              </span>
              <span className="inline-flex items-center gap-1 font-medium text-red-700">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Error
              </span>
            </div>
            <p className="mt-2 text-[11px] leading-4 text-zinc-500">
              <em>Blocked</em> = “not enough information” guardrail (top_score&lt;0.02 or model fallback). <em>Error</em> = infra (e.g. Groq 429) — visibly distinct, never conflated.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

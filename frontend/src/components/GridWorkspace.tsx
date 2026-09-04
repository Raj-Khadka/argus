"use client";

import { useEffect, useRef, useState } from "react";
import {
  Plus,
  Trash2,
  ShieldCheck,
  ShieldAlert,
  ShieldX,
  Ban,
  AlertTriangle,
  FilePlus,
  TableProperties,
  CheckCircle2,
  Clock3,
  AlertCircle,
  X,
} from "lucide-react";
import { useArgusGrid } from "@/hooks/useArgusGrid";
import { Grid } from "./Grid";
import { Tooltip } from "./Tooltip";
import { validatePdfFiles, type ValidationError } from "@/lib/validators";
import { ingestPdf, type IngestResponse } from "@/lib/api";
import type { UploadedDoc } from "@/types/models";

const QUICK_CHIPS: { label: string; question: string }[] = [
  { label: "Consolidated Revenue", question: "What was the consolidated revenue growth year-over-year?" },
  { label: "CAR", question: "What is the capital adequacy ratio (CAR)?" },
  { label: "Net Profit", question: "What was the net profit for the period?" },
  { label: "Risk Factors", question: "What are the primary risk factors disclosed?" },
  { label: "Total Income", question: "What is the total income for the most recent and prior reporting periods?" },
  { label: "Quarterly Comparison", question: "Compare total revenue from operations and net profit between the current quarter and the same quarter last year." },
];

const CHIP_PALETTE: Record<string, string> = {
  "Consolidated Revenue": "bg-blue-50 text-blue-700 hover:bg-blue-100",
  CAR: "bg-violet-50 text-violet-700 hover:bg-violet-100",
  "Net Profit": "bg-amber-50 text-amber-800 hover:bg-amber-100",
  "Risk Factors": "bg-teal-50 text-teal-700 hover:bg-teal-100",
  "Total Income": "bg-emerald-50 text-emerald-700 hover:bg-emerald-100",
  "Quarterly Comparison": "bg-rose-50 text-rose-700 hover:bg-rose-100",
};

const SAMPLE_DOC: UploadedDoc = {
  id: "43d3fb32-3396-4ccb-8669-2af26de4a257",
  filename: "HDFC Q1 FY2027 (sample)",
  status: "ready",
  total_pages: 4,
  chunk_count: 4,
};

const PROJECT_NAME_KEY = "argus:projectName";

export function GridWorkspace() {
  const { rows, cols, getCell, addColumn, appendRows, removeColumn, removeRow, clearGrid } = useArgusGrid();
  const [questionDraft, setQuestionDraft] = useState("");
  const [sampleAdded, setSampleAdded] = useState(false);
  const [projectName, setProjectName] = useState("");
  const [projectHydrated, setProjectHydrated] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploadErrors, setUploadErrors] = useState<ValidationError[]>([]);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadStatuses, setUploadStatuses] = useState<{ fileName: string; status: "uploading" | "uploaded" | "failed"; detail?: string }[]>([]);
  const uploadTimersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());

  // Cleanup pending auto-dismiss timers on unmount (avoids set-state-after-unmount)
  useEffect(() => {
    const timers = uploadTimersRef.current;
    return () => {
      for (const t of timers.values()) clearTimeout(t);
      timers.clear();
    };
  }, []);

  // Hydrate project name from localStorage (Phase 2)
  useEffect(() => {
    try {
      const stored = localStorage.getItem(PROJECT_NAME_KEY);
      if (stored !== null) {
        setProjectName(stored.slice(0, 100));
      }
    } catch {
      // localStorage unavailable (private browsing) — fail silently to session-only
    }
    setProjectHydrated(true);
  }, []);

  const persistProjectName = (value: string) => {
    const trimmed = value.trim().slice(0, 100);
    setProjectName(trimmed);
    try {
      if (trimmed) {
        localStorage.setItem(PROJECT_NAME_KEY, trimmed);
      } else {
        localStorage.removeItem(PROJECT_NAME_KEY);
      }
    } catch {
      // silent
    }
  };

  const handleAddColumn = () => {
    const q = questionDraft.trim();
    if (!q) return;
    addColumn(q, rows);
    setQuestionDraft("");
  };

  const handleAddSample = () => {
    if (rows.find((r) => r.id === SAMPLE_DOC.id)) return;
    appendRows([SAMPLE_DOC], cols);
    setSampleAdded(true);
  };

  const dismissUploadStatus = (fileName: string) => {
    const t = uploadTimersRef.current.get(fileName);
    if (t) {
      clearTimeout(t);
      uploadTimersRef.current.delete(fileName);
    }
    setUploadStatuses((prev) => prev.filter((s) => s.fileName !== fileName));
  };

  const clearAllUploadStatuses = () => {
    for (const t of uploadTimersRef.current.values()) clearTimeout(t);
    uploadTimersRef.current.clear();
    setUploadStatuses([]);
  };

  const handleFiles = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    const { valid, errors } = validatePdfFiles(arr);
    setUploadErrors(errors);
    if (valid.length === 0) return;
    // Clear any pending auto-dismiss timers from previous batch
    for (const t of uploadTimersRef.current.values()) clearTimeout(t);
    uploadTimersRef.current.clear();
    // Per-file visible status — single synchronous request per file (honest label)
    // During the request we show indeterminate "Chunking…" since backend exposes chunk_count only on completion.
    setUploadStatuses(valid.map((f) => ({ fileName: f.name, status: "uploading" as const })));
    setIsUploading(true);
    try {
      const settled = await Promise.allSettled(
        valid.map(async (file) => {
          try {
            const res: IngestResponse = await ingestPdf(file);
            if (res.status === "error") {
              throw new Error(res.error_message ?? "Ingestion failed");
            }
            const doc: UploadedDoc = {
              id: res.id,
              filename: res.filename,
              status: "ready",
              file_size_bytes: res.file_size_bytes ?? file.size,
              total_pages: res.total_pages ?? null,
              chunk_count: res.chunk_count ?? null,
            };
            setUploadStatuses((prev) => prev.map((s) => (s.fileName === file.name ? { ...s, status: "uploaded" as const } : s)));
            // Auto-dismiss success after 4s; failed stays until manual dismiss.
            // Store per-file timer so manual dismiss can clear it and avoid double-clear.
            const existing = uploadTimersRef.current.get(file.name);
            if (existing) clearTimeout(existing);
            const timer = setTimeout(() => {
              uploadTimersRef.current.delete(file.name);
              setUploadStatuses((prev) => prev.filter((s) => s.fileName !== file.name));
            }, 4000);
            uploadTimersRef.current.set(file.name, timer);
            return doc;
          } catch (e: unknown) {
            const msg = e instanceof Error ? e.message : "Upload failed";
            setUploadErrors((prev) => [...prev, { fileName: file.name, message: msg }]);
            setUploadStatuses((prev) => prev.map((s) => (s.fileName === file.name ? { ...s, status: "failed" as const, detail: msg } : s)));
            return null;
          }
        })
      );
      const goodDocs: UploadedDoc[] = settled
        .map((s) => (s.status === "fulfilled" ? s.value : null))
        .filter((d): d is UploadedDoc => d !== null);
      if (goodDocs.length > 0) {
        appendRows(goodDocs, cols);
      }
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-[1280px] px-4 py-6">
      <header className="mb-4 flex flex-col gap-4 border-b border-zinc-200 pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-center gap-3">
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

      {/* Project name row + header actions — matches reference image second row */}
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-1 items-center gap-0">
          <TableProperties className="h-4 w-4 shrink-0 text-[#4f46e5]" aria-hidden />
          <input
            value={projectName}
            onChange={(e) => {
              // live edit, cap 100 chars, don't persist yet (persist on blur/Enter)
              const v = e.target.value.slice(0, 100);
              setProjectName(v);
            }}
            onBlur={(e) => persistProjectName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                (e.target as HTMLInputElement).blur();
              }
              if (e.key === "Escape") {
                // revert to stored value
                try {
                  const stored = localStorage.getItem(PROJECT_NAME_KEY) ?? "";
                  setProjectName(stored.slice(0, 100));
                } catch {
                  setProjectName("");
                }
                (e.target as HTMLInputElement).blur();
              }
            }}
            placeholder="Name your Project"
            aria-label="Project name"
            className={`w-full max-w-[320px] rounded-md border border-transparent bg-transparent px-2 py-1 text-[13px] font-medium placeholder:text-zinc-400 focus:border-zinc-300 focus:bg-white focus:outline-none focus:ring-2 focus:ring-zinc-900/10 ${
              projectHydrated && projectName ? "text-zinc-900" : "text-zinc-900 placeholder:text-zinc-400"
            }`}
          />
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Tooltip content="Reuses the already ingested 43d3fb32... filing." fixedWidth>
            <button
              onClick={handleAddSample}
              disabled={rows.some((r) => r.id === SAMPLE_DOC.id)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-[12px] font-medium text-zinc-700 shadow-sm hover:border-zinc-300 hover:bg-zinc-50 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1 disabled:cursor-not-allowed disabled:bg-zinc-100 disabled:text-zinc-400"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
              Add sample doc
            </button>
          </Tooltip>
          <Tooltip content="PDF only · 25 MB max · single or multi-file" fixedWidth>
            <button
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-[12px] font-medium text-zinc-700 shadow-sm hover:border-zinc-300 hover:bg-zinc-50 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1 disabled:cursor-not-allowed disabled:bg-zinc-100"
            >
              <FilePlus className="h-3.5 w-3.5" aria-hidden />
              {isUploading ? "Uploading…" : "Add Documents"}
            </button>
          </Tooltip>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files) handleFiles(e.target.files);
              e.target.value = "";
            }}
          />
        </div>
      </div>

      {uploadErrors.length > 0 && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
          <ul className="list-disc pl-4 text-[12px] leading-5 text-amber-800">
            {uploadErrors.map((err) => (
              <li key={err.fileName}>
                <span className="font-medium">{err.fileName}</span>: {err.message}
              </li>
            ))}
          </ul>
          <button
            onClick={() => setUploadErrors([])}
            className="mt-2 text-[11px] font-medium text-amber-800 underline hover:text-amber-900"
          >
            Dismiss
          </button>
        </div>
      )}

      {uploadStatuses.length > 0 && (
        <div className="mb-4 rounded-lg border border-zinc-200 bg-white px-3 py-2 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-widest text-zinc-600">Upload status</span>
            <span className="text-[11px] text-zinc-500">single request per file</span>
          </div>
          <ul className="mt-2 space-y-1.5">
            {uploadStatuses.map((s) => (
              <li key={s.fileName} className="flex items-center justify-between gap-3 rounded-md border border-zinc-100 bg-zinc-50/60 px-2.5 py-1.5">
                <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-zinc-800" title={s.fileName}>
                  {s.fileName}
                </span>
                <span className="inline-flex shrink-0 items-center gap-1.5">
                  {s.status === "uploading" && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700 ring-1 ring-amber-200">
                      <Clock3 className="h-3 w-3 shrink-0 animate-pulse" aria-hidden />
                      Chunking…
                    </span>
                  )}
                  {s.status === "uploaded" && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700 ring-1 ring-emerald-200">
                      <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden />
                      Uploaded ✓
                    </span>
                  )}
                  {s.status === "failed" && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-medium text-red-700 ring-1 ring-red-200" title={s.detail ?? "Upload failed"}>
                      <AlertCircle className="h-3 w-3 shrink-0" aria-hidden />
                      Failed ✗
                    </span>
                  )}
                  <button
                    onClick={() => dismissUploadStatus(s.fileName)}
                    className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-zinc-400 hover:bg-zinc-200 hover:text-zinc-600 focus:outline-none focus:ring-1 focus:ring-zinc-300"
                    aria-label={`Dismiss status for ${s.fileName}`}
                    title="Dismiss"
                  >
                    <X className="h-3 w-3" aria-hidden />
                  </button>
                </span>
              </li>
            ))}
          </ul>
          <button
            onClick={clearAllUploadStatuses}
            className="mt-2 text-[11px] font-medium text-zinc-600 underline hover:text-zinc-800"
          >
            Dismiss all
          </button>
        </div>
      )}

      {/* Single-column layout — left Upload card removed per Phase 1 */}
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
                className={`rounded-full px-3 py-1.5 text-[12px] font-medium shadow-sm focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1 ${CHIP_PALETTE[label] ?? "bg-zinc-50 text-zinc-700"}`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="min-w-0">
          <Grid rows={rows} cols={cols} getCell={getCell} onRemoveColumn={removeColumn} onRemoveRow={removeRow} />
        </div>

        {/* Legend — compact border-t bar, same content (Q4) */}
        <div className="border-t border-zinc-200 pt-3">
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
  );
}

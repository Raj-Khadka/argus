"use client";

/* eslint-disable react-hooks/set-state-in-effect -- hydration + mount choreography is intentional for this workspace component */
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
} from "@/components/animate/icons";
import { useArgusGrid } from "@/hooks/useArgusGrid";
import { Grid } from "./Grid";
import { Tooltip } from "./Tooltip";
import { UploadTray } from "./UploadTray";
import { DeleteConfirmModal } from "./DeleteConfirmModal";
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
  "Consolidated Revenue": "bg-[#ECEEFF] text-[#182FBA] hover:bg-[#DCE0FF] transition-colors",
  CAR: "bg-[#FFECE4] text-[#B64300] hover:bg-[#FFD8C4] transition-colors",
  "Net Profit": "bg-[#FAEDFF] text-[#7F4BAC] hover:bg-[#EED2FF] transition-colors",
  "Risk Factors": "bg-[#FFECEC] text-[#D50000] hover:bg-[#FFD2D2] transition-colors",
  "Total Income": "bg-[#EEFDFA] text-[#007A6F] hover:bg-[#D6F5EF] transition-colors",
  "Quarterly Comparison": "bg-[#E7F3FA] text-[#006FA0] hover:bg-[#CCE6F5] transition-colors",
};

const SAMPLE_DOC: UploadedDoc = {
  id: "43d3fb32-3396-4ccb-8669-2af26de4a257",
  filename: "HDFC Q1 FY2027 (sample)",
  status: "ready",
  total_pages: 4,
  chunk_count: 4,
};

const PROJECT_NAME_KEY = "argus:projectName";

const PLACEHOLDER_EXAMPLES = [
  "What was revenue growth YoY?",
  "What are the key risk factors?",
  "What changed in operating expenses?",
] as const;

const PLACEHOLDER_CAROUSEL_ITEMS = [...PLACEHOLDER_EXAMPLES, PLACEHOLDER_EXAMPLES[0]] as const;

export function GridWorkspace() {
  const { rows, cols, getCell, addColumn, appendRows, removeColumn, removeRow, clearGrid } = useArgusGrid();
  const [questionDraft, setQuestionDraft] = useState("");
  const [placeholderIdx, setPlaceholderIdx] = useState(0);
  const [isPlaceholderAnimating, setIsPlaceholderAnimating] = useState(false);
  const [isPlaceholderTransitionEnabled, setIsPlaceholderTransitionEnabled] = useState(true);
  const [questionFocused, setQuestionFocused] = useState(false);
  const [clearConfirmOpen, setClearConfirmOpen] = useState(false);
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- retained for parity with pre-task state; derived from rows elsewhere
  const [sampleAdded, setSampleAdded] = useState(false);
  const [projectName, setProjectName] = useState("");
  const [projectHydrated, setProjectHydrated] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const placeholderAnimTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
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
      if (placeholderAnimTimeoutRef.current) {
        clearTimeout(placeholderAnimTimeoutRef.current);
        placeholderAnimTimeoutRef.current = null;
      }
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

  // Placeholder carousel: 6s interval, vertical slide/fade (out up, in from below) ~260ms
  // Task 1 fix: hide is instant with transition disabled to avoid ghost overlap.
  useEffect(() => {
    if (questionDraft || questionFocused) {
      if (placeholderAnimTimeoutRef.current) {
        clearTimeout(placeholderAnimTimeoutRef.current);
        placeholderAnimTimeoutRef.current = null;
      }
      setIsPlaceholderAnimating(false);
      setIsPlaceholderTransitionEnabled(false);
      return;
    }
    // re-enable transition when becoming idle (next frame to avoid animating the re-appear)
    if (!isPlaceholderTransitionEnabled) {
      const raf = requestAnimationFrame(() => setIsPlaceholderTransitionEnabled(true));
      return () => cancelAnimationFrame(raf);
    }
    const id = setInterval(() => {
      setIsPlaceholderTransitionEnabled(true);
      setIsPlaceholderAnimating(true);
      setPlaceholderIdx((i) => i + 1);
      if (placeholderAnimTimeoutRef.current) clearTimeout(placeholderAnimTimeoutRef.current);
      placeholderAnimTimeoutRef.current = setTimeout(() => {
        setIsPlaceholderAnimating(false);
        placeholderAnimTimeoutRef.current = null;
      }, 260);
    }, 6000);
    return () => {
      clearInterval(id);
      if (placeholderAnimTimeoutRef.current) {
        clearTimeout(placeholderAnimTimeoutRef.current);
        placeholderAnimTimeoutRef.current = null;
      }
    };
  }, [questionDraft, questionFocused, isPlaceholderTransitionEnabled]);

  // Task 2 fix: seamless loop via duplicate item + snap without transition
  useEffect(() => {
    if (placeholderIdx === PLACEHOLDER_CAROUSEL_ITEMS.length - 1) {
      const t = setTimeout(() => {
        setIsPlaceholderTransitionEnabled(false);
        setPlaceholderIdx(0);
        requestAnimationFrame(() => {
          requestAnimationFrame(() => setIsPlaceholderTransitionEnabled(true));
        });
      }, 260);
      return () => clearTimeout(t);
    }
  }, [placeholderIdx]);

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
    <>
      <div className="mx-auto w-full max-w-[1280px] px-4 py-6">
        <header className="mb-4 flex flex-col gap-4 border-b border-[#ebebeb] pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <div
              className="inline-flex items-center justify-center rounded-[6px] border border-[#384FE3] bg-[#3E5DFF] px-[12px] py-[4px]"
              style={{ boxShadow: "inset 0 1px 0px #B3BEFF" }}
            >
              <span
                className="text-[18px] font-normal leading-none tracking-[-0.3px] text-white"
                style={{
                  fontFamily: "var(--font-dm-serif-text)",
                  textShadow: "0 0px 0px #B3BEFF",
                }}
              >
                Argus
              </span>
            </div>
            <span
              className="text-[12px] font-medium uppercase leading-4 tracking-[0em] text-[#171717]"
              style={{ fontFamily: "var(--font-geist-sans)" }}
            >
              Grid Workspace
            </span>
          </div>
          <p className="mt-1.5 max-w-xl text-[14px] font-normal leading-5 text-[#4d4d4d]">
            Upload filings, ask questions, verify with citations.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-[12px] font-normal leading-4 text-[#8f8f8f]">
            {rows.length} document{rows.length !== 1 ? "s" : ""} · {cols.length} question{cols.length !== 1 ? "s" : ""}
          </span>
          <button
            onClick={() => setClearConfirmOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-[6px] border border-[#ebebeb] bg-white px-3 py-1.5 text-[13px] font-medium leading-5 text-[#171717] hover:border-[#ebebeb] hover:bg-[#fafafa] focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1"
          >
            <Trash2 animateOnHover className="h-3.5 w-3.5" aria-hidden />
            Clear grid
          </button>
        </div>
      </header>

      {/* Project name row + header actions — matches reference image second row */}
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-1 items-center gap-0">
          <TableProperties animateOnHover className="h-4 w-4 shrink-0 text-[#3E5DFF]" aria-hidden />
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
            placeholder="Untitled workspace"
            aria-label="Project name"
            className={`w-full max-w-[320px] rounded-[6px] border border-transparent bg-transparent px-2 py-1 text-[14px] font-normal placeholder:text-[#a1a1a1] focus:border-[#ebebeb] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#0070f3]/10 ${
              projectHydrated && projectName ? "text-[#171717]" : "text-[#171717] placeholder:text-[#a1a1a1]"
            }`}
          />
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Tooltip content="Reuses the already ingested 43d3fb32... filing." fixedWidth>
            <button
              onClick={handleAddSample}
              disabled={rows.some((r) => r.id === SAMPLE_DOC.id)}
              className="inline-flex items-center gap-1.5 rounded-[6px] border border-[#ebebeb] bg-white px-3 py-1.5 text-[13px] font-medium leading-5 text-[#171717] hover:border-[#ebebeb] hover:bg-[#fafafa] focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1 disabled:cursor-not-allowed disabled:bg-[#f2f2f2] disabled:text-[#a1a1a1]"
            >
              <Plus animateOnHover className="h-3.5 w-3.5" aria-hidden />
              Try a sample filing
            </button>
          </Tooltip>
          <Tooltip content="PDF only · 25 MB max · single or multi-file" fixedWidth>
            <button
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploading}
              className="inline-flex items-center gap-1.5 rounded-[6px] border border-[#ebebeb] bg-white px-3 py-1.5 text-[13px] font-medium leading-5 text-[#171717] hover:border-[#ebebeb] hover:bg-[#fafafa] focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1 disabled:cursor-not-allowed disabled:bg-[#f2f2f2]"
            >
              <FilePlus animateOnHover className="h-3.5 w-3.5" aria-hidden />
              {isUploading ? "Uploading…" : "Upload documents"}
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
        <div className="mb-4 rounded-[12px] border border-amber-200 bg-amber-50 px-3 py-2">
          <ul className="list-disc pl-4 text-[12px] font-normal leading-5 text-amber-800">
            {uploadErrors.map((err) => (
              <li key={err.fileName}>
                <span className="font-medium">{err.fileName}</span>: {err.message}
              </li>
            ))}
          </ul>
          <button
            onClick={() => setUploadErrors([])}
            className="mt-2 text-[11px] font-medium leading-4 text-amber-800 underline hover:text-amber-900"
          >
            Dismiss
          </button>
        </div>
      )}



      {/* Single-column layout — left Upload card removed per Phase 1 */}
      <div className="flex min-w-0 flex-col gap-4">
        <div className="rounded-[12px] border border-[#ebebeb] bg-white p-4">
          <label className="block text-[12px] font-medium uppercase tracking-[-0.28px] leading-4 text-[#171717]">Add a question as a new column</label>
          <div className="mt-3 flex gap-2">
            <div className="relative flex-1">
              <input
                value={questionDraft}
                onChange={(e) => setQuestionDraft(e.target.value)}
                onFocus={() => setQuestionFocused(true)}
                onBlur={() => setQuestionFocused(false)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleAddColumn();
                  }
                }}
                placeholder={PLACEHOLDER_EXAMPLES[0]}
                className="w-full rounded-[6px] border border-[#ebebeb] bg-white px-3 py-2.5 text-[14px] font-normal leading-5 text-[#171717] placeholder:text-[#a1a1a1] focus:border-[#171717] focus:outline-none focus:ring-2 focus:ring-[#0070f3]/10"
              />
              {!questionDraft && !questionFocused && (
                <div className="pointer-events-none absolute inset-0 flex items-center overflow-hidden bg-transparent px-3 py-2.5">
                  <div className="relative h-5 w-full overflow-hidden">
                    <div
                      className={`flex flex-col ${isPlaceholderTransitionEnabled ? "transition-all duration-[260ms] ease-out" : "transition-none"}`}
                      style={{ transform: `translateY(-${placeholderIdx * 20}px)` }}
                    >
                      {PLACEHOLDER_CAROUSEL_ITEMS.map((txt, index) => (
                        <span
                          key={index}
                          className={`flex h-5 shrink-0 items-center text-[14px] font-normal leading-5 transition-opacity duration-[260ms] ${isPlaceholderAnimating ? "opacity-80" : "opacity-100"}`}
                        >
                          {txt}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
            <button
              onClick={handleAddColumn}
              disabled={!questionDraft.trim()}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-[6px] bg-[#171717] px-5 py-2.5 text-[14px] font-medium leading-5 text-white hover:bg-black focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1 disabled:cursor-not-allowed disabled:bg-[#f2f2f2] disabled:text-[#a1a1a1]"
            >
              <Plus animateOnHover className="h-4 w-4" aria-hidden />
              Add question
            </button>
          </div>
          <p className="mt-2 text-[12px] font-normal leading-4 text-[#8f8f8f]">
            One question creates a new column — answered for every document at once. Try an unanswerable question to see <em>Blocked</em> vs <em>Error</em>.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {QUICK_CHIPS.map(({ label, question }) => (
              <button
                key={label}
                onClick={() => setQuestionDraft(question)}
                className={`rounded-[64px] border border-transparent px-3 py-1.5 text-[12px] font-medium leading-4 focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1 ${CHIP_PALETTE[label] ?? "bg-[#f2f2f2] text-[#171717]"}`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="min-w-0">
          <Grid rows={rows} cols={cols} getCell={getCell} onRemoveColumn={removeColumn} onRemoveRow={removeRow} />
        </div>

        {/* Legend — answer confidence (plain language primary, technical detail in title) */}
        <div className="border-t border-[#ebebeb] pt-3">
          <div className="text-[12px] font-medium uppercase tracking-[-0.28px] leading-4 text-[#171717]">Answer Confidence</div>
          <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px]">
            <Tooltip content="≥0.85 faithfulness & top_score≥0.03">
              <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                <ShieldCheck animateOnHover className="h-3.5 w-3.5" aria-hidden /> High
                <span className="font-normal text-zinc-500">Strong evidence and answer confidence</span>
              </span>
            </Tooltip>
            <Tooltip content="Moderate faithfulness and retrieval score">
              <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                <ShieldAlert animateOnHover className="h-3.5 w-3.5" aria-hidden /> Medium
                <span className="font-normal text-zinc-500">Moderate supporting evidence</span>
              </span>
            </Tooltip>
            <Tooltip content="Low retrieval or faithfulness signal">
              <span className="inline-flex items-center gap-1 font-medium text-orange-800">
                <ShieldX animateOnHover className="h-3.5 w-3.5" aria-hidden /> Low
                <span className="font-normal text-zinc-500">Limited supporting evidence</span>
              </span>
            </Tooltip>
            <Tooltip content="Retrieval score below the minimum evidence threshold">
              <span className="inline-flex items-center gap-1 font-medium text-zinc-600">
                <Ban animateOnHover className="h-3.5 w-3.5" aria-hidden /> Blocked
                <span className="font-normal text-zinc-500">Not enough information</span>
              </span>
            </Tooltip>
            <Tooltip content="Generation service returned an error">
              <span className="inline-flex items-center gap-1 font-medium text-red-700">
                <AlertTriangle animateOnHover className="h-3.5 w-3.5" aria-hidden /> Error
                <span className="font-normal text-zinc-500">Couldn&apos;t generate an answer</span>
              </span>
            </Tooltip>
          </div>
        </div>
      </div>
    </div>
     {uploadStatuses.length > 0 && (
      <UploadTray items={uploadStatuses} onDismiss={dismissUploadStatus} onDismissAll={clearAllUploadStatuses} />
    )}
      <DeleteConfirmModal
        open={clearConfirmOpen}
        variant="clearGrid"
        onCancel={() => setClearConfirmOpen(false)}
        onConfirm={() => {
          clearGrid();
          setClearConfirmOpen(false);
        }}
      />
    </>
  );
}

"use client";

import { useRef, useState } from "react";
import { Upload, FileText, CheckCircle2, Clock3, AlertCircle, FolderOpen } from "lucide-react";
import { validatePdfFiles, type ValidationError } from "@/lib/validators";
import { ingestPdf, type IngestResponse } from "@/lib/api";
import type { UploadedDoc } from "@/types/models";

type Props = {
  currentCols: { id: string; question: string }[];
  onAppendRows: (docs: UploadedDoc[], cols: { id: string; question: string }[]) => void;
};

type RowState = {
  file: File;
  status: "pending" | "indexing" | "ready" | "error";
  doc?: UploadedDoc;
  error?: string;
};

export function UploadScreen({ currentCols, onAppendRows }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [rows, setRows] = useState<RowState[]>([]);
  const [dragOver, setDragOver] = useState(false);
  const [globalErrors, setGlobalErrors] = useState<ValidationError[]>([]);

  const handleFiles = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    const { valid, errors } = validatePdfFiles(arr);
    setGlobalErrors(errors);

    if (valid.length === 0) return;

    const newRows: RowState[] = valid.map((f) => ({ file: f, status: "indexing" as const }));
    setRows((prev) => [...prev, ...newRows]);

    // Upload each file concurrently; ingest is sync per file, so show per-doc indexing→done/error honestly.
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
          setRows((prev) =>
            prev.map((r) => (r.file === file ? { ...r, status: "ready", doc } : r)),
          );
          return doc;
        } catch (e: unknown) {
          const msg = e instanceof Error ? e.message : "Upload failed";
          setRows((prev) => prev.map((r) => (r.file === file ? { ...r, status: "error", error: msg } : r)));
          return null;
        }
      }),
    );

    const goodDocs: UploadedDoc[] = settled
      .map((s) => (s.status === "fulfilled" ? s.value : null))
      .filter((d): d is UploadedDoc => d !== null);

    if (goodDocs.length > 0) {
      onAppendRows(goodDocs, currentCols);
    }
  };

  return (
    <section className="overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm">
      <div className="border-b border-zinc-200 bg-zinc-50/50 px-4 py-3">
        <h2 className="text-[11px] font-semibold uppercase tracking-widest text-zinc-700">Upload</h2>
        <p className="mt-0.5 text-[12px] text-zinc-500">PDF only · 25 MB max · single or multi-file</p>
      </div>

      <div
        className={`mx-4 mt-4 flex flex-col items-center justify-center rounded-xl border border-dashed px-6 py-7 text-center transition-colors ${
          dragOver ? "border-zinc-900 bg-zinc-50" : "border-zinc-300 bg-zinc-50/40"
        }`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          handleFiles(e.dataTransfer.files);
        }}
      >
        <div className="flex h-9 w-9 items-center justify-center rounded-full bg-zinc-900 text-white">
          <Upload className="h-4 w-4" aria-hidden />
        </div>
        <p className="mt-3 text-[13px] font-medium text-zinc-900">Drop PDFs here or browse</p>
        <p className="mt-1 text-[12px] text-zinc-500">PDF only · 25 MB max</p>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="mt-4 inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-4 py-1.5 text-[13px] font-medium text-zinc-700 shadow-sm hover:border-zinc-300 hover:bg-zinc-50 focus:outline-none focus:ring-2 focus:ring-zinc-900 focus:ring-offset-1"
        >
          <FolderOpen className="h-3.5 w-3.5" aria-hidden />
          Browse files
        </button>
        <input
          ref={inputRef}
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

      {/* Validation errors */}
      {globalErrors.length > 0 && (
        <div className="mx-4 mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
          <ul className="list-disc pl-4 text-[12px] leading-5 text-amber-800">
            {globalErrors.map((err) => (
              <li key={err.fileName}>
                <span className="font-medium">{err.fileName}</span>: {err.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Per-document status */}
      {rows.length > 0 && (
        <div className="px-4 py-4">
          <div className="overflow-hidden rounded-lg border border-zinc-200">
            <table className="w-full text-left text-[12px]">
              <thead className="bg-zinc-50 text-zinc-600">
                <tr>
                  <th className="px-3 py-2.5 text-[11px] font-semibold uppercase tracking-widest">File</th>
                  <th className="px-3 py-2.5 text-[11px] font-semibold uppercase tracking-widest">Status</th>
                  <th className="px-3 py-2.5 text-[11px] font-semibold uppercase tracking-widest">Pages / Chunks</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {rows.map((r) => (
                  <tr key={r.file.name + r.file.size} className="bg-white">
                    <td className="flex items-center gap-1.5 px-3 py-2.5 font-medium text-zinc-800">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden />
                      <span className="truncate">{r.file.name}</span>
                    </td>
                    <td className="px-3 py-2.5">
                      {r.status === "indexing" && (
                        <span className="inline-flex items-center gap-1.5 text-amber-700">
                          <Clock3 className="h-3.5 w-3.5 animate-pulse" aria-hidden /> Indexing…
                        </span>
                      )}
                      {r.status === "ready" && (
                        <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> Ready
                        </span>
                      )}
                      {r.status === "error" && (
                        <span className="inline-flex items-center gap-1 font-medium text-red-700" title={r.error}>
                          <AlertCircle className="h-3.5 w-3.5" aria-hidden /> Error — {r.error ?? "failed"}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-zinc-600">
                      {r.status === "ready" ? `${r.doc?.total_pages ?? "—"} / ${r.doc?.chunk_count ?? "—"}` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}

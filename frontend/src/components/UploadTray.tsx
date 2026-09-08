"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CheckCircle2, ChevronDown, Clock3, FileText, X } from "lucide-react";

export type UploadTrayItem = {
  fileName: string;
  status: "uploading" | "uploaded" | "failed";
  detail?: string;
};

type Props = {
  items: UploadTrayItem[];
  onDismiss: (fileName: string) => void;
  onDismissAll: () => void;
};

function statusLabel(item: UploadTrayItem): string {
  if (item.status === "uploading") return "Chunking…";
  if (item.status === "uploaded") return "Indexed";
  // Preserve server detail when available; generic fallback matches spec wording.
  if (item.detail) return `Failed — ${item.detail}`;
  return "Failed — no extractable text";
}

export function UploadTray({ items, onDismiss, onDismissAll }: Props) {
  const [collapsed, setCollapsed] = useState(false);
  const prevLenRef = useRef(items.length);

  // Collapse/expand: default expanded whenever a new upload starts (growth-only).
  // Do not re-expand on auto-dismiss shrinkage — only when length grows.
  useEffect(() => {
    if (items.length > prevLenRef.current) {
      setCollapsed(false);
    }
    prevLenRef.current = items.length;
  }, [items.length]);

  if (items.length === 0 || typeof document === "undefined") return null;

  const inner = (
    <div
      role="status"
      aria-live="polite"
      aria-label="Uploads"
      className="fixed bottom-4 right-4 z-40 flex max-h-[min(420px,calc(100vh-32px))] w-[320px] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-[12px] border border-[#ebebeb] bg-white shadow-[0_2px_2px_rgba(0,0,0,0.04),0_8px_16px_-4px_rgba(0,0,0,0.08)]"
    >
      {/* Header — click toggles collapse */}
      <button
        type="button"
        onClick={() => setCollapsed((c) => !c)}
        aria-expanded={!collapsed}
        aria-controls="upload-tray-list"
        className="flex w-full items-center justify-between px-3 py-2.5 text-left hover:bg-[#fafafa]/60 focus:outline-none focus-visible:ring-1 focus-visible:ring-[#0070f3] focus-visible:ring-inset"
      >
        <span className="text-[11px] font-medium uppercase tracking-widest text-[#171717]">Uploads</span>
        <span className="inline-flex items-center gap-2">
          <span className="text-[11px] font-normal leading-4 text-[#8f8f8f]">
            {items.length} file{items.length !== 1 ? "s" : ""}
          </span>
          <ChevronDown
            className={`h-4 w-4 shrink-0 text-[#8f8f8f] transition-transform ${collapsed ? "-rotate-90" : "rotate-0"}`}
            aria-hidden
          />
        </span>
      </button>

      {/* Body — dense list, hairline dividers, no per-row card/border */}
      <ul
        id="upload-tray-list"
        className={`${collapsed ? "hidden" : "flex"} max-h-[260px] flex-1 flex-col overflow-auto overscroll-contain divide-y divide-[#ebebeb] border-t border-[#ebebeb]`}
      >
        {items.map((item) => (
          <li
            key={item.fileName}
            className="flex items-center gap-2.5 px-3 py-2.5"
          >
            <FileText className="h-4 w-4 shrink-0 text-[#8f8f8f]" aria-hidden />
            <div className="min-w-0 flex-1">
              <div className="truncate text-[12px] font-medium leading-4 text-[#171717]" title={item.fileName}>
                {item.fileName}
              </div>
              <div
                className={`truncate text-[11px] font-normal leading-4 ${
                  item.status === "uploading"
                    ? "text-amber-700"
                    : item.status === "uploaded"
                      ? "text-emerald-700"
                      : "text-red-700"
                }`}
                title={statusLabel(item)}
              >
                {statusLabel(item)}
              </div>
            </div>
            <span className="inline-flex shrink-0 items-center">
              {item.status === "uploading" && (
                <Clock3 className="h-3.5 w-3.5 shrink-0 animate-pulse text-amber-600" aria-label="Uploading" />
              )}
              {item.status === "uploaded" && (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" aria-label="Indexed" />
              )}
              {item.status === "failed" && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDismiss(item.fileName);
                  }}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-full text-[#8f8f8f] hover:bg-[#fafafa] hover:text-[#4d4d4d] focus:outline-none focus:ring-1 focus:ring-[#0070f3]"
                  aria-label={`Dismiss ${item.fileName}`}
                  title="Dismiss"
                >
                  <X className="h-3.5 w-3.5" aria-hidden />
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>

      {/* Footer — always visible when tray has entries, not hidden behind collapse */}
      <div className="flex shrink-0 justify-end border-t border-[#ebebeb] px-3 py-2">
        <button
          type="button"
          onClick={onDismissAll}
          className="text-[11px] font-medium leading-4 text-[#4d4d4d] underline hover:text-[#171717] focus:outline-none focus:ring-1 focus:ring-[#0070f3]"
        >
          Dismiss all
        </button>
      </div>
    </div>
  );

  return createPortal(inner, document.body);
}

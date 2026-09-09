"use client";

/* eslint-disable react-hooks/set-state-in-effect -- mount/visible choreography for 200ms fade is intentional */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, X } from "@/components/animate/icons";

type Props =
  | {
      open: boolean;
      variant: "document";
      filename: string;
      onCancel: () => void;
      onConfirm: () => void;
    }
  | {
      open: boolean;
      variant: "clearGrid";
      onCancel: () => void;
      onConfirm: () => void;
    };

export function DeleteConfirmModal(props: Props) {
  const { open, onCancel, onConfirm } = props;
  const isClearGrid = props.variant === "clearGrid";
  const filename = isClearGrid ? "" : (props as Extract<Props, { variant: "document" }>).filename;
  const panelRef = useRef<HTMLDivElement>(null);
  const prevActiveRef = useRef<HTMLElement | null>(null);
  const [mounted, setMounted] = useState(open);
  const [visible, setVisible] = useState(false);

  // Mount/unmount with fade transition so close animates before removal.
  // Fixed: cancel both RAFs (previously only outer) and clear timeout correctly
  // to prevent "worked once then never again" stuck state on rapid toggle.
  useEffect(() => {
    let rafOuter: number | null = null;
    let rafInner: number | null = null;
    let timeout: ReturnType<typeof setTimeout> | null = null;
    if (open) {
      setMounted(true);
      rafOuter = requestAnimationFrame(() => {
        rafInner = requestAnimationFrame(() => setVisible(true));
      });
    } else {
      setVisible(false);
      timeout = setTimeout(() => setMounted(false), 180);
    }
    return () => {
      if (rafOuter !== null) cancelAnimationFrame(rafOuter);
      if (rafInner !== null) cancelAnimationFrame(rafInner);
      if (timeout !== null) clearTimeout(timeout);
    };
  }, [open]);

  // Keep callbacks stable to avoid tearing down focus-trap/scroll-lock on every Grid re-render
  // (Grid re-renders on every cell status change; inline onCancel would thrash this effect)
  const onCancelRef = useRef(onCancel);
  const onConfirmRef = useRef(onConfirm);
  useEffect(() => {
    onCancelRef.current = onCancel;
  }, [onCancel]);
  useEffect(() => {
    onConfirmRef.current = onConfirm;
  }, [onConfirm]);

  // Focus trap, Esc, body scroll lock, restore focus.
  useEffect(() => {
    if (!mounted || !open) return;

    prevActiveRef.current = document.activeElement as HTMLElement | null;

    const focusTimer = setTimeout(() => {
      const cancelBtn = panelRef.current?.querySelector<HTMLElement>("[data-modal-cancel]");
      cancelBtn?.focus();
    }, 30);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onCancelRef.current();
        return;
      }
      if (e.key === "Tab" && panelRef.current) {
        const focusable = Array.from(
          panelRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        ).filter((el) => el.offsetParent !== null || el === document.activeElement);
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey) {
          if (document.activeElement === first) {
            e.preventDefault();
            last.focus();
          }
        } else {
          if (document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };

    document.addEventListener("keydown", onKeyDown);

    const prevOverflow = document.body.style.overflow;
    const prevPaddingRight = document.body.style.paddingRight;
    const scrollbarW = window.innerWidth - document.documentElement.clientWidth;
    if (scrollbarW > 0) document.body.style.paddingRight = `${scrollbarW}px`;
    document.body.style.overflow = "hidden";

    return () => {
      clearTimeout(focusTimer);
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = prevOverflow;
      document.body.style.paddingRight = prevPaddingRight;
      const restore = prevActiveRef.current;
      if (restore && document.contains(restore)) {
        setTimeout(() => restore.focus(), 0);
      }
    };
  }, [mounted, open]);

  if (!mounted || typeof document === "undefined") return null;

  const inner = (
    <div aria-hidden={!open} className="fixed inset-0 z-[60] flex items-center justify-center p-4">
      {/* Backdrop — full-viewport dim */}
      <div
        data-modal-backdrop=""
        className={`absolute inset-0 bg-[#171717]/40 backdrop-blur-[1px] transition-opacity duration-180 ${visible ? "opacity-100" : "opacity-0"}`}
        onClick={() => onCancelRef.current()}
        aria-hidden="true"
      />
      {/* Card — centered */}
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={isClearGrid ? "Clear grid" : `Delete document — ${filename}`}
        className={`relative w-full max-w-[420px] rounded-[16px] border border-[#ebebeb] bg-white p-5 shadow-[0_2px_2px_rgba(0,0,0,0.04),0_8px_16px_-4px_rgba(0,0,0,0.08)] transition-all duration-180 ${visible ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"}`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Close X top-right */}
        <button
          type="button"
          onClick={() => onCancelRef.current()}
          className="absolute right-3 top-3 inline-flex h-7 w-7 items-center justify-center rounded-full text-[#8f8f8f] hover:bg-[#fafafa] hover:text-[#4d4d4d] focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1"
          aria-label="Close dialog"
        >
          <X animateOnHover className="h-4 w-4" aria-hidden />
        </button>

        <div className="flex items-start gap-3 pr-6">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-red-50 ring-1 ring-red-200">
            <AlertTriangle animateOnHover className="h-4 w-4 text-red-600" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-[14px] font-semibold leading-5 tracking-[-0.28px] text-[#171717]">
              {isClearGrid ? "Clear grid?" : "Delete this document?"}
            </h2>
            {!isClearGrid && <p className="mt-1 break-all text-[13px] font-medium leading-5 text-[#171717]">{filename}</p>}
            <p className="mt-2 text-[12px] font-normal leading-5 text-[#8f8f8f]">
              {isClearGrid
                ? "This removes all questions and generated answers from this workspace. Documents stay uploaded."
                : "This will also remove its answers across all columns. This action cannot be undone."}
            </p>
          </div>
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            data-modal-cancel=""
            onClick={() => onCancelRef.current()}
            className="inline-flex items-center justify-center rounded-[6px] border border-[#ebebeb] bg-white px-4 py-2 text-[13px] font-medium leading-5 text-[#171717] hover:bg-[#fafafa] focus:outline-none focus:ring-2 focus:ring-[#0070f3] focus:ring-offset-1"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => onConfirmRef.current()}
            className="inline-flex items-center justify-center rounded-[6px] bg-red-600 px-4 py-2 text-[13px] font-medium leading-5 text-white hover:bg-red-700 focus:outline-none focus:ring-2 focus:ring-red-600 focus:ring-offset-1"
          >
            {isClearGrid ? "Clear grid" : "Delete"}
          </button>
        </div>
      </div>
    </div>
  );

  return createPortal(inner, document.body);
}

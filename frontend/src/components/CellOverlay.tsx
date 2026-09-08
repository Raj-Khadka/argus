"use client";

/* eslint-disable react-hooks/set-state-in-effect -- mount/position choreography is intentional for portal + rect math */
import { useEffect, useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";

type Props = {
  anchorRect: DOMRect;
  gridRect: DOMRect;
  onClose: () => void;
  children: React.ReactNode;
};

export function CellOverlay({ anchorRect, gridRect, onClose, children }: Props) {
  const [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  // Esc to close (overlay-level; Grid also handles but this ensures capture)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Compute clamped position — never overflow outside grid's own bounding box (Q2)
  const [style, setStyle] = useState<React.CSSProperties>({});

  useLayoutEffect(() => {
    const width = anchorRect.width;
    let left = anchorRect.left;
    const top = anchorRect.top;

    // Clamp strictly to grid container, not viewport
    const gridLeft = gridRect.left;
    const gridRight = gridRect.right;
    // Keep 4px inset from grid edge
    if (left < gridLeft + 2) left = gridLeft + 2;
    if (left + width > gridRight - 2) left = gridRight - width - 2;
    // Final safety
    if (left < gridLeft) left = gridLeft;

    const viewportH = window.innerHeight;
    const maxHeight = Math.min(420, viewportH - top - 12);
    const minVisible = 160;
    const effectiveMaxH = maxHeight < minVisible ? viewportH - 16 : maxHeight;

    setStyle({
      position: "fixed",
      left,
      top,
      width,
      maxHeight: effectiveMaxH,
      zIndex: 50,
    });
  }, [anchorRect, gridRect]);

  if (!mounted || typeof document === "undefined") return null;

  const inner = (
    <div
      data-cell-overlay=""
      style={style}
      className="overflow-auto overscroll-contain rounded-[12px] border border-[#ebebeb] bg-white shadow-[0_2px_2px_rgba(0,0,0,0.04),0_8px_16px_-4px_rgba(0,0,0,0.08)]"
      onClick={(e) => e.stopPropagation()}
      role="dialog"
      aria-modal="false"
    >
      {children}
    </div>
  );

  return createPortal(inner, document.body);
}

"use client";

/* eslint-disable @typescript-eslint/no-explicit-any -- animate-ui wrapper is intentionally generic over Lucide icon types */
import * as React from "react";
import { motion } from "framer-motion";
import {
  Plus as LucidePlus,
  Trash2 as LucideTrash2,
  ShieldCheck as LucideShieldCheck,
  ShieldAlert as LucideShieldAlert,
  ShieldX as LucideShieldX,
  Ban as LucideBan,
  AlertTriangle as LucideAlertTriangle,
  FilePlus as LucideFilePlus,
  TableProperties as LucideTableProperties,
  CheckCircle2 as LucideCheckCircle2,
  ChevronDown as LucideChevronDown,
  Clock3 as LucideClock3,
  FileText as LucideFileText,
  X as LucideX,
  AlertCircle as LucideAlertCircle,
  Search as LucideSearch,
  Copy as LucideCopy,
  Check as LucideCheck,
  Eye as LucideEye,
} from "lucide-react";

type AnimatedProps = React.ComponentProps<typeof LucidePlus> & {
  animateOnHover?: boolean;
  animate?: boolean;
  loop?: boolean;
};

function createAnimatedIcon(LucideIcon: React.ComponentType<any>, hoverAnimation: any = { scale: 1.08 }) {
  const Wrapped = React.forwardRef<SVGSVGElement, AnimatedProps>(
    ({ animateOnHover, animate, loop, className, style, ...rest }, ref) => {
      const lucideEl = React.createElement(LucideIcon as any, { ref, className, style, ...rest });

      if (animate && loop) {
        return (
          <motion.span
            aria-hidden
            style={{ display: "inline-flex", lineHeight: 0 }}
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 0.9, ease: "linear" } as any}
          >
            {lucideEl}
          </motion.span>
        );
      }

      if (animate && !loop) {
        return (
          <motion.span
            aria-hidden
            style={{ display: "inline-flex", lineHeight: 0 }}
            animate={hoverAnimation}
            transition={{ duration: 0.2 } as any}
          >
            {lucideEl}
          </motion.span>
        );
      }

      if (animateOnHover) {
        return (
          <motion.span
            aria-hidden
            style={{ display: "inline-flex", lineHeight: 0 }}
            whileHover={hoverAnimation}
            transition={{ type: "spring", stiffness: 400, damping: 17 } as any}
          >
            {lucideEl}
          </motion.span>
        );
      }

      return lucideEl;
    },
  );
  Wrapped.displayName = `Animated${(LucideIcon as unknown as { displayName?: string }).displayName ?? "Icon"}`;
  return Wrapped;
}

// Hover micro-animations: subtle scale for most, gentle wiggle for destructive/warning
export const Plus = createAnimatedIcon(LucidePlus, { scale: 1.1 });
export const Trash2 = createAnimatedIcon(LucideTrash2, { scale: 1.08, rotate: -4 });
export const ShieldCheck = createAnimatedIcon(LucideShieldCheck, { scale: 1.08 });
export const ShieldAlert = createAnimatedIcon(LucideShieldAlert, { scale: 1.08 });
export const ShieldX = createAnimatedIcon(LucideShieldX, { scale: 1.08 });
export const Ban = createAnimatedIcon(LucideBan, { scale: 1.07 });
export const AlertTriangle = createAnimatedIcon(LucideAlertTriangle, { scale: 1.07, rotate: 2 });
export const FilePlus = createAnimatedIcon(LucideFilePlus, { scale: 1.08 });
export const TableProperties = createAnimatedIcon(LucideTableProperties, { scale: 1.08 });
export const CheckCircle2 = createAnimatedIcon(LucideCheckCircle2, { scale: 1.08 });
export const ChevronDown = createAnimatedIcon(LucideChevronDown, { scale: 1.08 });
export const Clock3 = createAnimatedIcon(LucideClock3, { scale: 1.05 });
export const FileText = createAnimatedIcon(LucideFileText, { scale: 1.05 });
export const X = createAnimatedIcon(LucideX, { scale: 1.1, rotate: 90 });
export const AlertCircle = createAnimatedIcon(LucideAlertCircle, { scale: 1.07 });
export const Search = createAnimatedIcon(LucideSearch, { scale: 1.08 });
export const Copy = createAnimatedIcon(LucideCopy, { scale: 1.08, y: -0.5 });
export const Check = createAnimatedIcon(LucideCheck, { scale: 1.1 });
export const Eye = createAnimatedIcon(LucideEye, { scale: 1.08 });

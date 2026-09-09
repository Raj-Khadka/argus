"use client";

/* eslint-disable @typescript-eslint/no-unused-vars -- legacy IconProps loop/animate API parity; used selectively per icon */
import * as React from "react";
import { motion, type Variants, type Transition } from "framer-motion";

type IconProps = Omit<React.ComponentPropsWithoutRef<"svg">, "animate"> & {
  size?: number;
  animateOnHover?: boolean;
  animate?: boolean;
  loop?: boolean;
};

/*
  lucide-animated coverage — fetched 2026-09-09 from
  https://lucide-animated.com/r/<name>.json and https://raw.githubusercontent.com/pqoqubbw/icons/main/icons/<name>.tsx
  (350+ Motion-powered icons, MIT, built on Lucide names, shadcn registry pattern).
  19-icon scope: 10 direct hits (plus, shield-check, ban, chevron-down, file-text, x, search, copy, check, eye)
  + 2 close aliases (clock -> Clock3, circle-check -> CheckCircle2) = 12 via lucide-animated.
  7 missing (registry 404, not in 467 list): Trash2 (trash-2), ShieldAlert (shield-alert),
  ShieldX (shield-x), AlertTriangle (triangle-alert), FilePlus (file-plus),
  TableProperties (table-properties), AlertCircle (circle-alert) — distinct fallback animations, marked below.
  No new dependency beyond framer-motion/motion (already installed). All svgs preserve
  animateOnHover / animate / loop contract so consumers (GridWorkspace.tsx, Grid.tsx, Cell.tsx, CellDetailDrawer.tsx) need no changes.
*/

// ─────────────────────────────────────────────────────────────────────────────
// lucide-animated — 12 real (10 direct + 2 alias)
// ─────────────────────────────────────────────────────────────────────────────

export function Plus({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  const whileHover = animateOnHover ? "animate" : undefined;
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={whileHover}
      transition={{ type: "spring", stiffness: 100, damping: 15 }}
      variants={{ normal: { rotate: 0 }, animate: { rotate: 180 } }}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <path d="M5 12h14" />
      <path d="M12 5v14" />
    </motion.svg>
  );
}

const SHIELD_CHECK_PATH: Variants = {
  normal: { opacity: 1, pathLength: 1, scale: 1, transition: { duration: 0.3, opacity: { duration: 0.1 } } },
  animate: { opacity: [0, 1], pathLength: [0, 1], scale: [0.5, 1], transition: { duration: 0.4, opacity: { duration: 0.1 } } },
};

export function ShieldCheck({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
      <motion.path d="m9 12 2 2 4-4" variants={SHIELD_CHECK_PATH} initial="normal" />
    </motion.svg>
  );
}

const BAN_CIRCLE: Variants = {
  normal: { opacity: 1, pathLength: 1, transition: { duration: 0.3, opacity: { duration: 0.1 } } },
  animate: { opacity: [0, 1], pathLength: [0, 1], transition: { duration: 0.4, opacity: { duration: 0.1 } } },
};
const BAN_LINE: Variants = {
  normal: { opacity: 1, pathLength: 1, transition: { duration: 0.3, opacity: { duration: 0.1 } } },
  animate: { opacity: [0, 1], pathLength: [0, 1], transition: { duration: 0.4, opacity: { duration: 0.1 }, delay: 0.2 } },
};

export function Ban({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.circle cx="12" cy="12" r="10" variants={BAN_CIRCLE} initial="normal" />
      <motion.path d="m4.9 4.9 14.2 14.2" variants={BAN_LINE} initial="normal" />
    </motion.svg>
  );
}

const CHEVRON_TRANSITION: Transition = { times: [0, 0.4, 1], duration: 0.5 };

export function ChevronDown({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.path d="m6 9 6 6 6-6" transition={CHEVRON_TRANSITION} variants={{ normal: { y: 0 }, animate: { y: [0, 2, 0] } }} />
    </motion.svg>
  );
}

const CLOCK_HAND: Variants = { normal: { rotate: 0, originX: "0%", originY: "100%" }, animate: { rotate: 360, originX: "0%", originY: "100%" } };
const CLOCK_MINUTE: Variants = { normal: { rotate: 0, originX: "0%", originY: "100%" }, animate: { rotate: 45, originX: "0%", originY: "100%" } };

export function Clock3({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  // alias: lucide-animated has "clock" (not "clock-3") — same glyph family, 10h10 position
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <circle cx="12" cy="12" r="10" />
      <motion.line x1="12" x2="12" y1="12" y2="6" variants={CLOCK_HAND} initial="normal" transition={{ duration: 0.6, ease: [0.4, 0, 0.2, 1] }} />
      <motion.line x1="12" x2="16" y1="12" y2="12" variants={CLOCK_MINUTE} initial="normal" transition={{ duration: 0.5, ease: "easeInOut" }} />
    </motion.svg>
  );
}

export function FileText({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      variants={{ normal: { scale: 1 }, animate: { scale: 1.05, transition: { duration: 0.3, ease: "easeOut" } } }}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z" />
      <path d="M14 2v4a2 2 0 0 0 2 2h4" />
      <motion.path
        d="M10 9H8"
        variants={{
          normal: { pathLength: 1, x1: 8, x2: 10 },
          animate: { pathLength: [1, 0, 1], x1: [8, 10, 8], x2: [10, 10, 10], transition: { duration: 0.7, delay: 0.3 } },
        }}
      />
      <motion.path
        d="M16 13H8"
        variants={{
          normal: { pathLength: 1, x1: 8, x2: 16 },
          animate: { pathLength: [1, 0, 1], x1: [8, 16, 8], x2: [16, 16, 16], transition: { duration: 0.7, delay: 0.5 } },
        }}
      />
      <motion.path
        d="M16 17H8"
        variants={{
          normal: { pathLength: 1, x1: 8, x2: 16 },
          animate: { pathLength: [1, 0, 1], x1: [8, 16, 8], x2: [16, 16, 16], transition: { duration: 0.7, delay: 0.7 } },
        }}
      />
    </motion.svg>
  );
}

const X_PATH: Variants = { normal: { opacity: 1, pathLength: 1 }, animate: { opacity: [0, 1], pathLength: [0, 1] } };

export function X({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.path d="M18 6 6 18" variants={X_PATH} />
      <motion.path d="m6 6 12 12" variants={X_PATH} transition={{ delay: 0.2 } as unknown as Transition} />
    </motion.svg>
  );
}

export function Search({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  // lucide-animated real: x [0,0,-3,0] y [0,-4,0,0] lens travel (not generic rotate:360 spin)
  const motionState = animate ? "animate" : "normal";
  const isLoop = !!(animate && loop);
  const variants: Variants = {
    normal: { x: 0, y: 0 },
    animate: {
      x: [0, 0, -3, 0],
      y: [0, -4, 0, 0],
      transition: { duration: 1, bounce: 0.3, repeat: isLoop ? Infinity : 0, repeatDelay: isLoop ? 0.15 : 0 } as unknown as Transition,
    },
  };
  // For loop case we animate continuously from mount; whileHover else triggers hover
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={isLoop ? "animate" : motionState}
      whileHover={animateOnHover && !isLoop ? "animate" : undefined}
      variants={variants}
      transition={{ duration: 1, bounce: 0.3 } as unknown as Transition}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <circle cx="11" cy="11" r="8" />
      <path d="m21 21-4.3-4.3" />
    </motion.svg>
  );
}

const COPY_TRANSITION: Transition = { type: "spring", stiffness: 160, damping: 17, mass: 1 };

export function Copy({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.rect
        height="14"
        width="14"
        x="8"
        y="8"
        rx="2"
        ry="2"
        transition={COPY_TRANSITION}
        variants={{ normal: { translateY: 0, translateX: 0 }, animate: { translateY: -3, translateX: -3 } }}
      />
      <motion.path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" transition={COPY_TRANSITION} variants={{ normal: { x: 0, y: 0 }, animate: { x: 3, y: 3 } }} />
    </motion.svg>
  );
}

const CHECK_PATH: Variants = {
  normal: { opacity: 1, pathLength: 1, scale: 1, transition: { duration: 0.3, opacity: { duration: 0.1 } } },
  animate: { opacity: [0, 1], pathLength: [0, 1], scale: [0.5, 1], transition: { duration: 0.4, opacity: { duration: 0.1 } } },
};

export function Check({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.path d="M4 12 9 17L20 6" variants={CHECK_PATH} initial="normal" />
    </motion.svg>
  );
}

export function Eye({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.path
        d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"
        style={{ originY: "50%" } as unknown as React.CSSProperties}
        transition={{ duration: 0.4, ease: "easeInOut" } as unknown as Transition}
        variants={{ normal: { scaleY: 1, opacity: 1 }, animate: { scaleY: [1, 0.1, 1], opacity: [1, 0.3, 1] } }}
      />
      <motion.circle
        cx="12"
        cy="12"
        r="3"
        transition={{ duration: 0.4, ease: "easeInOut" } as unknown as Transition}
        variants={{ normal: { scale: 1, opacity: 1 }, animate: { scale: [1, 0.3, 1], opacity: [1, 0.3, 1] } }}
      />
    </motion.svg>
  );
}

// Alias — lucide-animated has "circle-check" (not "check-circle-2"/"circle-check-big"); glyph identical family
const CIRCLE_CHECK_PATH: Variants = {
  normal: { opacity: 1, pathLength: 1, transition: { duration: 0.3, opacity: { duration: 0.1 } } },
  animate: { opacity: [0, 1], pathLength: [0, 1], transition: { duration: 0.4, opacity: { duration: 0.1 } } },
};

export function CheckCircle2({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  // lucide-animated: circle-check — pathLength draw on check inside circle
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <circle cx="12" cy="12" r="10" />
      <motion.path d="m9 12 2 2 4-4" variants={CIRCLE_CHECK_PATH} initial="normal" />
    </motion.svg>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// FALLBACKS — not in lucide-animated registry (verified 404 + not in 467 list)
// Each has a distinct bespoke animation (not shared generic scale/fade).
// ─────────────────────────────────────────────────────────────────────────────

/**
 * FALLBACK — lucide-animated has no "trash-2"/"trash" (404, absent from 467).
 * Custom: lid lifts + bin y shift + content lines, not generic scale.
 */
export function Trash2({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  const whileHover = animateOnHover ? "animate" : undefined;
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={whileHover}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.g variants={{ normal: { y: 0 }, animate: { y: -1, transition: { duration: 0.25, ease: "easeInOut" } } }}>
        <path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2" />
        <path d="M3 6h18" />
      </motion.g>
      <motion.path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6" variants={{ normal: { y: 0 }, animate: { y: 1, transition: { duration: 0.25, ease: "easeInOut" } } }} />
      <motion.line x1={10} x2={10} y1={11} y2={17} variants={{ normal: { y: 0 }, animate: { y: 1, transition: { duration: 0.25, ease: "easeInOut" } } }} />
      <motion.line x1={14} x2={14} y1={11} y2={17} variants={{ normal: { y: 0 }, animate: { y: 1, transition: { duration: 0.25, ease: "easeInOut" } } }} />
    </motion.svg>
  );
}

/**
 * FALLBACK — no "shield-alert" (404). Bespoke: alert path scale + shield y nudge; distinct from shield-check's pathLength.
 */
export function ShieldAlert({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" variants={{ normal: { scale: 1 }, animate: { scale: [1, 1.03, 1], transition: { duration: 0.35 } } }} />
      <motion.path d="M12 8v4" variants={{ normal: { pathLength: 1 }, animate: { pathLength: [0, 1], transition: { duration: 0.35 } } }} />
      <motion.path d="M12 16h.01" variants={{ normal: { scale: 1 }, animate: { scale: [0, 1], transition: { duration: 0.25, delay: 0.2 } } }} />
    </motion.svg>
  );
}

/**
 * FALLBACK — no "shield-x" (404). Bespoke: X draws inside shield, shield subtle pulse distinct from ShieldAlert.
 */
export function ShieldX({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  const xVariants: Variants = { normal: { opacity: 1, pathLength: 1 }, animate: { opacity: [0, 1], pathLength: [0, 1], transition: { duration: 0.35 } } };
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
      <motion.path d="m9.5 9.5 5 5" variants={xVariants} initial="normal" />
      <motion.path d="m14.5 9.5-5 5" variants={xVariants} initial="normal" transition={{ delay: 0.12 } as unknown as Transition} />
    </motion.svg>
  );
}

/**
 * FALLBACK — no "triangle-alert" (lucide's AlertTriangle) — registry has only "badge-alert" (404). Distinct wobble.
 */
export function AlertTriangle({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      variants={{ normal: { rotate: 0, scale: 1 }, animate: { rotate: [0, -2, 2, -1, 0], scale: [1, 1.06, 1], transition: { duration: 0.5, ease: "easeInOut" } } }}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <path d="m21.73 18-8-14a2 2 0 0 0-3.46 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3" />
      <path d="M12 9v4" />
      <path d="M12 17h.01" />
    </motion.svg>
  );
}

/**
 * FALLBACK — no "file-plus" (404). Bespoke: plus inside file rotates in; distinct from pure Plus's 180.
 */
export function FilePlus({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z" />
      <path d="M14 2v4a2 2 0 0 0 2 2h4" />
      <motion.g variants={{ normal: { scale: 1, rotate: 0 }, animate: { scale: [0.5, 1], rotate: [0, 90], transition: { duration: 0.4, ease: "easeInOut" } } }}>
        <path d="M9 15h6" />
        <path d="M12 12v6" />
      </motion.g>
    </motion.svg>
  );
}

/**
 * FALLBACK — no "table-properties" and no "table" (404, absent from 467). Distinct grid draw + handle slide.
 */
export function TableProperties({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <path d="M15 3v18a1 1 0 0 0 1 1h2a1 1 0 0 0 1-1V4a1 1 0 0 0-1-1h-2a1 1 0 0 0-1 1z" opacity={0.25} />
      <motion.rect x="3" y="3" width="18" height="18" rx="2" variants={{ normal: { pathLength: 1 }, animate: { pathLength: [0, 1], transition: { duration: 0.35 } } }} />
      <motion.path d="M3 9h18" variants={{ normal: { pathLength: 1 }, animate: { pathLength: [0, 1], transition: { duration: 0.3, delay: 0.1 } } }} />
      <motion.path d="M3 15h18" variants={{ normal: { pathLength: 1 }, animate: { pathLength: [0, 1], transition: { duration: 0.3, delay: 0.18 } } }} />
      <motion.path d="M9 3v18" variants={{ normal: { pathLength: 1 }, animate: { pathLength: [0, 1], transition: { duration: 0.3, delay: 0.25 } } }} />
    </motion.svg>
  );
}

/**
 * FALLBACK — no "circle-alert" / "alert-circle" (404). Distinct exclamation draw + circle pulse.
 */
export function AlertCircle({ animateOnHover, animate, loop, className, style, ...rest }: IconProps) {
  const motionState = animate ? "animate" : "normal";
  return (
    <motion.svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style as React.CSSProperties}
      initial="normal"
      animate={motionState}
      whileHover={animateOnHover ? "animate" : undefined}
      {...(rest as unknown as Record<string, unknown>)}
    >
      <motion.circle cx="12" cy="12" r="10" variants={{ normal: { scale: 1 }, animate: { scale: [1, 1.04, 1], transition: { duration: 0.45 } } }} />
      <motion.path d="M12 8v4" variants={{ normal: { pathLength: 1 }, animate: { pathLength: [0, 1], transition: { duration: 0.3 } } }} />
      <motion.path d="M12 16h.01" variants={{ normal: { scale: 0, opacity: 0 }, animate: { scale: [0, 1], opacity: [0, 1], transition: { duration: 0.2, delay: 0.2 } } }} />
    </motion.svg>
  );
}

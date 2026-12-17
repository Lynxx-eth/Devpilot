"use client";

import { AnimatePresence, animate, motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { cx } from "@/lib/format";

/* ---------------------------------------------------------------- Number pop-in
   Counts up from the previous value and gives a small pop when the number changes. */
export function NumberPop({ value, format = (n) => Math.round(n).toLocaleString(), className }: {
  value: number;
  format?: (n: number) => string;
  className?: string;
}) {
  const reduce = useReducedMotion();
  const [display, setDisplay] = useState(reduce ? value : 0);
  const prev = useRef(reduce ? value : 0);
  const [bump, setBump] = useState(0);
  useEffect(() => {
    if (reduce) {
      setDisplay(value);
      return;
    }
    const controls = animate(prev.current, value, {
      duration: 0.9,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: setDisplay,
    });
    if (prev.current !== value) setBump((b) => b + 1);
    prev.current = value;
    return () => controls.stop();
  }, [value, reduce]);
  return (
    <motion.span
      key={bump}
      initial={reduce ? false : { scale: 0.86, opacity: 0.4, y: 6 }}
      animate={{ scale: 1, opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 500, damping: 22 }}
      className={cx("tnum inline-block", className)}
    >
      {format(display)}
    </motion.span>
  );
}

/* ---------------------------------------------------------------- Text state swap
   Swaps text vertically, e.g. "Approve & send" → "Sending" → "Sent". */
export function SwapText({ text, className }: { text: string; className?: string }) {
  return (
    <span className={cx("relative inline-grid overflow-hidden", className)}>
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span
          key={text}
          initial={{ y: "100%", opacity: 0, filter: "blur(3px)" }}
          animate={{ y: 0, opacity: 1, filter: "blur(0px)" }}
          exit={{ y: "-100%", opacity: 0, filter: "blur(3px)" }}
          transition={{ type: "spring", stiffness: 500, damping: 34 }}
          className="whitespace-nowrap"
        >
          {text}
        </motion.span>
      </AnimatePresence>
    </span>
  );
}

/* ---------------------------------------------------------------- Icon swap */
export function IconSwap({ show, a, b }: { show: "a" | "b"; a: React.ReactNode; b: React.ReactNode }) {
  return (
    <span className="relative inline-grid place-items-center">
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span
          key={show}
          initial={{ scale: 0.3, rotate: -90, opacity: 0 }}
          animate={{ scale: 1, rotate: 0, opacity: 1 }}
          exit={{ scale: 0.3, rotate: 90, opacity: 0 }}
          transition={{ type: "spring", stiffness: 520, damping: 26 }}
          className="inline-grid place-items-center"
        >
          {show === "a" ? a : b}
        </motion.span>
      </AnimatePresence>
    </span>
  );
}

/* ---------------------------------------------------------------- Success check (draws itself) */
export function SuccessCheck({ size = 18, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-hidden>
      <motion.circle
        cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2"
        initial={{ pathLength: 0, opacity: 0 }}
        animate={{ pathLength: 1, opacity: 1 }}
        transition={{ duration: 0.35, ease: "easeOut" }}
      />
      <motion.path
        d="M7.5 12.5l3 3 6-6.5" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: 0.3, delay: 0.25, ease: "easeOut" }}
      />
    </svg>
  );
}

/* ---------------------------------------------------------------- Checkbox: the check draws itself */
export function CheckBox({ checked, onChange, label, className }: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label?: React.ReactNode;
  className?: string;
}) {
  return (
    <label className={cx("group inline-flex cursor-pointer select-none items-center gap-2.5", className)}>
      <input type="checkbox" className="peer sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <motion.span
        animate={{ scale: checked ? [1, 0.82, 1.06, 1] : 1 }}
        transition={{ duration: 0.32 }}
        className={cx(
          "grid size-[18px] shrink-0 place-items-center rounded-[6px] border transition-colors peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-signal",
          checked ? "border-go bg-go text-night" : "border-faint bg-transparent group-hover:border-muted",
        )}
      >
        <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden>
          <motion.path
            d="M2.2 6.3l2.4 2.4 5-5.4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
            initial={false}
            animate={{ pathLength: checked ? 1 : 0, opacity: checked ? 1 : 0 }}
            transition={{ duration: 0.25, ease: "easeOut" }}
          />
        </svg>
      </motion.span>
      {label && (
        <span className={cx("text-sm transition-colors", checked ? "text-muted line-through decoration-faint" : "text-ink")}>{label}</span>
      )}
    </label>
  );
}

/* ---------------------------------------------------------------- Shimmer text: DevPilot is working */
export function Shimmer({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cx("shimmer-text font-medium", className)}>{children}</span>;
}

/* ---------------------------------------------------------------- Skeleton loader & reveal */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} />;
}

export function Reveal({ ready, skeleton, children }: { ready: boolean; skeleton: React.ReactNode; children: React.ReactNode }) {
  return (
    <AnimatePresence mode="wait" initial={false}>
      {ready ? (
        <motion.div key="content" initial={{ opacity: 0, filter: "blur(6px)" }} animate={{ opacity: 1, filter: "blur(0px)" }}
          transition={{ duration: 0.35 }}>
          {children}
        </motion.div>
      ) : (
        <motion.div key="skeleton" exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
          {skeleton}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/* ---------------------------------------------------------------- Text reveal (AI drafts arrive word by word) */
export function TextReveal({ text, className }: { text: string; className?: string }) {
  const reduce = useReducedMotion();
  if (reduce) return <span className={className}>{text}</span>;
  const words = text.split(/(\s+)/);
  return (
    <span className={className}>
      {words.map((w, i) => (
        <motion.span key={i} initial={{ opacity: 0, filter: "blur(4px)" }} animate={{ opacity: 1, filter: "blur(0px)" }}
          transition={{ delay: Math.min(i * 0.012, 1.2), duration: 0.25 }}>
          {w}
        </motion.span>
      ))}
    </span>
  );
}

/* ---------------------------------------------------------------- Error shake */
export function useShake<T extends HTMLElement = HTMLDivElement>() {
  const ref = useRef<T>(null);
  const shake = () => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    ref.current?.animate(
      [
        { transform: "translateX(0)" },
        { transform: "translateX(-7px)" },
        { transform: "translateX(6px)" },
        { transform: "translateX(-4px)" },
        { transform: "translateX(2px)" },
        { transform: "translateX(0)" },
      ],
      { duration: 420, easing: "cubic-bezier(.22,1,.36,1)" },
    );
  };
  return { ref, shake };
}

/* ---------------------------------------------------------------- 3D tilt */
export function Tilt({ children, className, max = 6 }: { children: React.ReactNode; className?: string; max?: number }) {
  const reduce = useReducedMotion();
  const x = useMotionValue(0.5);
  const y = useMotionValue(0.5);
  const rx = useSpring(useTransform(y, [0, 1], [max, -max]), { stiffness: 200, damping: 20 });
  const ry = useSpring(useTransform(x, [0, 1], [-max, max]), { stiffness: 200, damping: 20 });
  return (
    <motion.div
      className={className}
      style={reduce ? undefined : { rotateX: rx, rotateY: ry, transformPerspective: 900 }}
      onPointerMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        x.set((e.clientX - r.left) / r.width);
        y.set((e.clientY - r.top) / r.height);
      }}
      onPointerLeave={() => {
        x.set(0.5);
        y.set(0.5);
      }}
    >
      {children}
    </motion.div>
  );
}

/* ---------------------------------------------------------------- Dust delete
   The row disintegrates into particles that drift away. Wrap a row, then call `run()` before removing it. */
export function useDust<T extends HTMLElement = HTMLDivElement>() {
  const ref = useRef<T>(null);
  const run = () =>
    new Promise<void>((resolve) => {
      const el = ref.current;
      if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return resolve();
      const r = el.getBoundingClientRect();
      const layer = document.createElement("div");
      layer.style.cssText = `position:fixed;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;pointer-events:none;z-index:90`;
      document.body.appendChild(layer);
      const count = Math.min(140, Math.round((r.width * r.height) / 260));
      for (let i = 0; i < count; i++) {
        const p = document.createElement("span");
        const sx = Math.random() * r.width;
        const sy = Math.random() * r.height;
        const size = 1.5 + Math.random() * 2.5;
        p.style.cssText = `position:absolute;left:${sx}px;top:${sy}px;width:${size}px;height:${size}px;border-radius:2px;background:${Math.random() > 0.7 ? "#8591ad" : "#b7c1d6"}`;
        layer.appendChild(p);
        p.animate(
          [
            { transform: "translate(0,0)", opacity: 0.9 },
            { transform: `translate(${30 + Math.random() * 90}px, ${-20 - Math.random() * 60}px)`, opacity: 0 },
          ],
          { duration: 650 + Math.random() * 500, delay: (sx / r.width) * 260, easing: "cubic-bezier(.2,.7,.3,1)", fill: "forwards" },
        );
      }
      el.animate(
        [
          { opacity: 1, filter: "blur(0px)", clipPath: "inset(0 0 0 0)" },
          { opacity: 0, filter: "blur(3px)", clipPath: "inset(0 0 0 100%)" },
        ],
        { duration: 520, easing: "ease-in", fill: "forwards" },
      );
      setTimeout(() => {
        layer.remove();
        resolve();
      }, 900);
    });
  return { ref, run };
}

/* ---------------------------------------------------------------- Confetti burst (only for a won deal or accepted quote) */
export async function confettiBurst(origin?: { x: number; y: number }) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const confetti = (await import("canvas-confetti")).default;
  const colors = ["#4c7dff", "#3dd6e6", "#3ccb8f", "#f2b544", "#e8edf7"];
  confetti({ particleCount: 90, spread: 75, startVelocity: 38, origin: origin ?? { x: 0.5, y: 0.6 }, colors, scalar: 0.9, ticks: 180 });
}

"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, Loader2, Plus, Search, X } from "lucide-react";
import { cx } from "@/lib/format";
import { SuccessCheck, SwapText, useShake } from "./effects";
import { useToast } from "./toast";

/* ---------------------------------------------------------------- Action button with text state swaps
   idle → working → done (check draws) or error (button shakes, toast explains). */
type Variant = "primary" | "secondary" | "ghost" | "danger" | "go";

const variants: Record<Variant, string> = {
  primary: "bg-signal text-white hover:bg-signal-2 shadow-[inset_0_1px_0_rgb(255_255_255/0.15)]",
  go: "bg-go/90 text-night hover:bg-go",
  secondary: "border border-line bg-raised text-ink hover:border-faint",
  ghost: "text-ink-2 hover:bg-raised hover:text-ink",
  danger: "border border-stop/30 text-stop hover:bg-stop/10",
};

export function Button({ variant = "secondary", size = "md", className, ...rest }:
  React.ComponentProps<"button"> & { variant?: Variant; size?: "sm" | "md" }) {
  return (
    <button
      {...rest}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-[var(--radius-control)] font-medium transition-[background,border,color,transform] active:scale-[0.97] disabled:pointer-events-none disabled:opacity-50",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-10 px-4 text-sm",
        variants[variant],
        className,
      )}
    />
  );
}

export function ActionButton({ onAction, label, working, done, variant = "primary", size = "md", icon, className,
  disabled, errorToast = true }: {
  onAction: () => Promise<unknown>;
  label: string;
  working: string;
  done: string;
  variant?: Variant;
  size?: "sm" | "md";
  icon?: React.ReactNode;
  className?: string;
  disabled?: boolean;
  errorToast?: boolean;
}) {
  const [state, setState] = useState<"idle" | "working" | "done">("idle");
  const { ref, shake } = useShake<HTMLButtonElement>();
  const toast = useToast();
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const run = async () => {
    if (state !== "idle") return;
    setState("working");
    try {
      await onAction();
      setState("done");
      timer.current = setTimeout(() => setState("idle"), 1600);
    } catch (e) {
      setState("idle");
      shake();
      if (errorToast) toast(e instanceof Error ? e.message : "That didn't work", "error");
    }
  };
  return (
    <Button ref={ref} variant={variant} size={size} onClick={run} disabled={disabled} aria-busy={state === "working"} className={className}>
      <span className="grid size-4 place-items-center empty:hidden">
        {state === "working" ? <Loader2 size={15} className="animate-spin" /> : state === "done" ? <SuccessCheck size={16} /> : icon}
      </span>
      <SwapText text={state === "working" ? working : state === "done" ? done : label} />
    </Button>
  );
}

/* ---------------------------------------------------------------- Dropdown menu morph
   The trigger's box morphs into the menu panel (shared layout), rather than a menu popping out of nowhere. */
export function MorphSelect<T extends string>({ value, options, onChange, label, className }: {
  value: T;
  options: { value: T; label: string; hint?: string }[];
  onChange: (v: T) => void;
  label: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const current = options.find((o) => o.value === value);
  return (
    <div ref={box} className={cx("relative", className)}>
      <motion.button
        layout
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={label}
        onClick={() => setOpen((o) => !o)}
        className="flex h-10 w-full items-center justify-between gap-3 rounded-[var(--radius-control)] border border-line bg-panel px-3 text-left text-sm hover:border-faint"
      >
        <span>{current?.label ?? "Choose"}</span>
        <motion.span animate={{ rotate: open ? 180 : 0 }}><ChevronDown size={16} className="text-muted" /></motion.span>
      </motion.button>
      <AnimatePresence>
        {open && (
          <motion.ul
            role="listbox"
            initial={{ opacity: 0, scaleY: 0.6, scaleX: 0.96, y: -6, filter: "blur(4px)" }}
            animate={{ opacity: 1, scaleY: 1, scaleX: 1, y: 0, filter: "blur(0px)" }}
            exit={{ opacity: 0, scaleY: 0.7, scaleX: 0.97, y: -4, filter: "blur(3px)", transition: { duration: 0.14 } }}
            transition={{ type: "spring", stiffness: 520, damping: 34 }}
            style={{ transformOrigin: "top center" }}
            className="absolute left-0 right-0 top-[calc(100%+6px)] z-30 overflow-hidden rounded-xl border border-line bg-raised p-1 shadow-[0_18px_50px_-20px_rgb(0_0_0/0.8)]"
          >
            {options.map((o, i) => (
              <motion.li
                key={o.value}
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0, transition: { delay: 0.03 * i } }}
              >
                <button
                  type="button"
                  role="option"
                  aria-selected={o.value === value}
                  onClick={() => {
                    onChange(o.value);
                    setOpen(false);
                  }}
                  className={cx(
                    "flex w-full flex-col rounded-lg px-3 py-2 text-left text-sm hover:bg-line/60",
                    o.value === value && "bg-signal/15",
                  )}
                >
                  <span className="text-ink">{o.label}</span>
                  {o.hint && <span className="text-xs text-muted">{o.hint}</span>}
                </button>
              </motion.li>
            ))}
          </motion.ul>
        )}
      </AnimatePresence>
    </div>
  );
}

/* ---------------------------------------------------------------- Search input with clear-and-dissolve */
export function SearchInput({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  const [ghost, setGhost] = useState<string | null>(null);
  return (
    <div className="relative">
      <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" />
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={ghost ? "" : placeholder}
        aria-label={placeholder}
        className="h-10 w-full rounded-[var(--radius-control)] border border-line bg-panel pl-9 pr-9 text-sm placeholder:text-faint focus:border-signal focus:outline-none"
      />
      <AnimatePresence>
        {ghost && (
          <motion.span
            className="pointer-events-none absolute left-9 top-1/2 flex -translate-y-1/2 text-sm text-ink"
            onAnimationComplete={() => setGhost(null)}
          >
            {ghost.split("").map((ch, i) => (
              <motion.span
                key={i}
                initial={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                animate={{ opacity: 0, y: -8 - Math.random() * 6, x: Math.random() * 10 - 5, filter: "blur(4px)" }}
                transition={{ duration: 0.4, delay: i * 0.015 }}
              >
                {ch === " " ? " " : ch}
              </motion.span>
            ))}
          </motion.span>
        )}
      </AnimatePresence>
      {value && (
        <button
          type="button"
          aria-label="Clear search"
          onClick={() => {
            setGhost(value);
            onChange("");
          }}
          className="absolute right-2 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded-md text-muted hover:bg-line hover:text-ink"
        >
          <X size={14} />
        </button>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- Gooey "New" menu
   The plus button splits into actions with a liquid join. */
export function GooeyMenu({ actions }: { actions: { label: string; icon: React.ReactNode; onClick: () => void }[] }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <div className="goo pointer-events-none absolute right-0 top-0 h-10 w-10">
        {actions.map((_, i) => (
          <motion.span
            key={i}
            className="absolute right-0 top-0 size-10 rounded-full bg-signal"
            animate={{ y: open ? (i + 1) * 48 : 0, scale: open ? 0.95 : 0.7 }}
            transition={{ type: "spring", stiffness: 380, damping: 22, delay: open ? i * 0.04 : 0 }}
          />
        ))}
        <span className="absolute right-0 top-0 size-10 rounded-full bg-signal" />
      </div>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label={open ? "Close menu" : "Create something new"}
        className="relative z-10 grid size-10 place-items-center rounded-full text-white"
      >
        <motion.span animate={{ rotate: open ? 45 : 0 }} transition={{ type: "spring", stiffness: 400, damping: 20 }}>
          <Plus size={20} />
        </motion.span>
      </button>
      {actions.map((a, i) => (
        <motion.button
          key={a.label}
          onClick={() => {
            setOpen(false);
            a.onClick();
          }}
          tabIndex={open ? 0 : -1}
          aria-hidden={!open}
          initial={false}
          style={{ pointerEvents: open ? "auto" : "none" }}
          animate={{ y: open ? (i + 1) * 48 : 0, opacity: open ? 1 : 0 }}
          transition={{ type: "spring", stiffness: 380, damping: 24, delay: open ? i * 0.04 : 0 }}
          className="absolute right-0 top-0 z-10 flex h-10 items-center gap-2 whitespace-nowrap"
        >
          <span className="rounded-md bg-raised px-2 py-1 text-xs text-ink shadow">{a.label}</span>
          <span className="grid size-10 place-items-center text-white">{a.icon}</span>
        </motion.button>
      ))}
    </div>
  );
}

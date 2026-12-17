"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect } from "react";
import { X } from "lucide-react";
import { cx } from "@/lib/format";

export function Card({ className, children, ...rest }: React.ComponentProps<"section">) {
  return (
    <section {...rest} className={cx("rounded-[var(--radius-card)] border border-line-soft bg-panel", className)}>
      {children}
    </section>
  );
}

/** Card heading with a plain-language line saying what the card shows. */
export function CardHead({ title, explain, action }: { title: string; explain?: string; action?: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 px-5 pb-3 pt-4">
      <div className="min-w-0">
        <h2 className="text-[15px] font-semibold text-ink">{title}</h2>
        {explain && <p className="mt-0.5 text-[13px] leading-snug text-muted">{explain}</p>}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({ title, explain, actions }: { title: string; explain: string; actions?: React.ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <h1 className="title-cut text-[28px] font-semibold leading-tight text-ink">{title}</h1>
        <p className="mt-1 text-[15px] text-muted">{explain}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

const tones = {
  signal: "bg-signal/15 text-[#8fb0ff]",
  pilot: "bg-pilot/12 text-pilot",
  amber: "bg-amber/15 text-amber",
  go: "bg-go/15 text-go",
  sent: "bg-sent/15 text-sent",
  stop: "bg-stop/15 text-stop",
  muted: "bg-line/70 text-ink-2",
};
export type Tone = keyof typeof tones;

export function Badge({ tone = "muted", children, className }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  return (
    <span className={cx("inline-flex h-6 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-xs font-medium", tones[tone], className)}>
      {children}
    </span>
  );
}

export const LEAD_STATUS: Record<string, { label: string; tone: Tone; explain: string }> = {
  new: { label: "New", tone: "muted", explain: "Added, not researched yet" },
  researched: { label: "Researched", tone: "signal", explain: "Website checked; score below 50" },
  qualified: { label: "Qualified", tone: "go", explain: "Score 50+: worth contacting" },
  contacted: { label: "Contacted", tone: "sent", explain: "First email sent" },
  replied: { label: "Replied", tone: "pilot", explain: "They wrote back" },
  won: { label: "Won", tone: "go", explain: "Became a client" },
  lost: { label: "Lost", tone: "muted", explain: "Declined or went quiet" },
  opted_out: { label: "Opted out", tone: "stop", explain: "Asked not to be contacted" },
};

export const MESSAGE_STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "muted" },
  needs_review: { label: "Needs you", tone: "amber" },
  approved: { label: "Approved, not sent", tone: "signal" },
  scheduled: { label: "Scheduled", tone: "signal" },
  sent: { label: "Sent", tone: "sent" },
  failed: { label: "Failed", tone: "stop" },
  received: { label: "Received", tone: "pilot" },
  cancelled: { label: "Discarded", tone: "muted" },
};

export function Field({ label, hint, children, className }: { label: string; hint?: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={cx("block", className)}>
      <span className="mb-1.5 block text-[13px] font-medium text-ink-2">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-faint">{hint}</span>}
    </label>
  );
}

const control =
  "w-full rounded-[var(--radius-control)] border border-line bg-night/60 px-3 text-sm text-ink placeholder:text-faint focus:border-signal focus:outline-none disabled:opacity-60";

export function Input(props: React.ComponentProps<"input">) {
  return <input {...props} className={cx(control, "h-10", props.className)} />;
}

export function Textarea(props: React.ComponentProps<"textarea">) {
  return <textarea {...props} className={cx(control, "min-h-24 py-2.5 leading-relaxed", props.className)} />;
}

export function Select(props: React.ComponentProps<"select">) {
  return <select {...props} className={cx(control, "h-10 appearance-none bg-[length:16px] pr-8", props.className)} />;
}

export function Toggle({ checked, onChange, label, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="flex cursor-pointer items-start justify-between gap-6">
      <span>
        <span className="block text-sm text-ink">{label}</span>
        {hint && <span className="mt-0.5 block text-xs text-muted">{hint}</span>}
      </span>
      <input type="checkbox" className="peer sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span
        className={cx(
          "relative mt-0.5 h-6 w-10 shrink-0 rounded-full transition-colors peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-signal",
          checked ? "bg-signal" : "bg-line",
        )}
      >
        <motion.span layout transition={{ type: "spring", stiffness: 600, damping: 32 }}
          className={cx("absolute top-1 size-4 rounded-full bg-white", checked ? "right-1" : "left-1")} />
      </span>
    </label>
  );
}

/** Side sheet for details and forms. */
export function Sheet({ open, onClose, title, children, wide }: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50">
          <motion.div className="absolute inset-0 bg-night/70 backdrop-blur-[2px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }}
            exit={{ opacity: 0 }} onClick={onClose} />
          <motion.aside
            role="dialog"
            aria-modal
            aria-label={title}
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%", transition: { duration: 0.2 } }}
            transition={{ type: "spring", stiffness: 380, damping: 38 }}
            className={cx("absolute right-0 top-0 flex h-full w-full flex-col border-l border-line bg-panel shadow-2xl", wide ? "max-w-3xl" : "max-w-xl")}
          >
            <div className="flex items-center justify-between border-b border-line-soft px-6 py-4">
              <h2 className="title-cut text-lg font-semibold">{title}</h2>
              <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-muted hover:bg-raised hover:text-ink">
                <X size={18} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>
          </motion.aside>
        </div>
      )}
    </AnimatePresence>
  );
}

export function Empty({ icon, title, body, action }: { icon: React.ReactNode; title: string; body: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-4 grid size-12 place-items-center rounded-2xl border border-line bg-raised text-muted">{icon}</div>
      <h3 className="text-base font-semibold text-ink">{title}</h3>
      <p className="mt-1 max-w-sm text-sm text-muted">{body}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ScoreMeter({ score }: { score: number }) {
  const tone = score >= 50 ? "bg-go" : score >= 30 ? "bg-amber" : "bg-faint";
  return (
    <span className="inline-flex items-center gap-2" title={`Score ${score} of 100`}>
      <span className="h-1.5 w-14 overflow-hidden rounded-full bg-line">
        <motion.span className={cx("block h-full rounded-full", tone)} initial={{ width: 0 }} animate={{ width: `${score}%` }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }} />
      </span>
      <span className="tnum w-6 text-right text-[13px] text-ink-2">{score}</span>
    </span>
  );
}

/** Marks anything DevPilot wrote, so it's never mistaken for your own words. */
export function AiMark({ provider }: { provider?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-pilot">
      <span className="size-1.5 rounded-full bg-pilot" />
      Written by DevPilot{provider ? ` with ${provider === "openai" ? "OpenAI" : provider === "gemini" ? "Gemini" : provider}` : ""}
    </span>
  );
}

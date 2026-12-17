"use client";

import { motion } from "motion/react";
import { Check, ShieldAlert, ShieldCheck, X } from "lucide-react";
import type { Message } from "@/lib/types";
import { cx } from "@/lib/format";

/** Shows why a reply was (or wasn't) allowed to go out automatically. */
export function SafetyChecks({ policy }: { policy: Message["policy"] }) {
  if (!policy?.checks?.length) return null;
  const ok = policy.allowed;
  return (
    <div className={cx("rounded-xl border p-4", ok ? "border-go/25 bg-go/5" : "border-amber/25 bg-amber/5")}>
      <p className={cx("flex items-center gap-2 text-sm font-medium", ok ? "text-go" : "text-amber")}>
        {ok ? <ShieldCheck size={16} /> : <ShieldAlert size={16} />}
        {policy.reason}
      </p>
      <ul className="mt-3 grid gap-1.5 sm:grid-cols-2">
        {policy.checks.map((c, i) => (
          <motion.li key={c.name} initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.03 }}
            className="flex items-start gap-2 text-[13px]" title={c.detail}>
            <span className={cx("mt-0.5 grid size-4 shrink-0 place-items-center rounded-full", c.passed ? "bg-go/20 text-go" : "bg-amber/20 text-amber")}>
              {c.passed ? <Check size={11} strokeWidth={3} /> : <X size={11} strokeWidth={3} />}
            </span>
            <span>
              <span className="text-ink-2">{c.name}</span>
              {!c.passed && <span className="block text-xs text-muted">{c.detail}</span>}
            </span>
          </motion.li>
        ))}
      </ul>
    </div>
  );
}

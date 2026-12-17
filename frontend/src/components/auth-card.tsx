"use client";

import { motion } from "motion/react";
import { Logo } from "./logo";
import { Tilt } from "./motion/effects";

export function AuthCard({ title, explain, children }: { title: string; explain: string; children: React.ReactNode }) {
  return (
    <div className="relative grid min-h-screen place-items-center overflow-hidden px-5">
      {/* The dial: concentric rings and a heading line, drawn once on load. */}
      <svg aria-hidden className="pointer-events-none absolute left-1/2 top-1/2 -z-0 h-[1100px] w-[1100px] -translate-x-1/2 -translate-y-1/2 opacity-60" viewBox="0 0 1100 1100">
        {[180, 300, 420, 540].map((r, i) => (
          <motion.circle key={r} cx="550" cy="550" r={r} fill="none" stroke="#172038" strokeWidth="1"
            initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.6, delay: i * 0.12, ease: [0.22, 1, 0.36, 1] }} />
        ))}
        <motion.line x1="160" y1="860" x2="940" y2="240" stroke="url(#heading)" strokeWidth="1.5"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.4, delay: 0.5 }} />
        <defs>
          <linearGradient id="heading" x1="0" x2="1">
            <stop offset="0" stopColor="#4c7dff" stopOpacity="0" />
            <stop offset="0.6" stopColor="#4c7dff" stopOpacity="0.6" />
            <stop offset="1" stopColor="#3dd6e6" />
          </linearGradient>
        </defs>
      </svg>
      <Tilt className="relative z-10 w-full max-w-[400px]" max={4}>
        <motion.div
          initial={{ opacity: 0, y: 16, scale: 0.98 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ type: "spring", stiffness: 260, damping: 26, delay: 0.15 }}
          className="rounded-2xl border border-line bg-panel/90 p-7 shadow-[0_30px_80px_-30px_rgb(0_0_0/0.8)] backdrop-blur"
        >
          <Logo size={40} />
          <h1 className="title-cut mt-5 text-2xl font-semibold">{title}</h1>
          <p className="mt-1 text-sm text-muted">{explain}</p>
          <div className="mt-6">{children}</div>
        </motion.div>
      </Tilt>
    </div>
  );
}

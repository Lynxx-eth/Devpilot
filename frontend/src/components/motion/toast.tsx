"use client";

import { AnimatePresence, motion } from "motion/react";
import { createContext, useCallback, useContext, useRef, useState } from "react";
import { AlertTriangle, Check, Info, X } from "lucide-react";

type Tone = "success" | "error" | "info";
interface Toast {
  id: number;
  tone: Tone;
  text: string;
}

const Ctx = createContext<(text: string, tone?: Tone) => void>(() => {});

export function useToast() {
  return useContext(Ctx);
}

/** Toast open/close: springs up from the bottom, collapses into itself on exit. */
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const n = useRef(0);
  const push = useCallback((text: string, tone: Tone = "success") => {
    const id = ++n.current;
    setToasts((t) => [...t.slice(-3), { id, tone, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "error" ? 6500 : 3800);
  }, []);
  const icon = { success: Check, error: AlertTriangle, info: Info };
  const color = { success: "text-go", error: "text-stop", info: "text-pilot" };
  return (
    <Ctx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-5 left-1/2 z-[100] flex -translate-x-1/2 flex-col items-center gap-2" role="status" aria-live="polite">
        <AnimatePresence initial={false}>
          {toasts.map((t) => {
            const Icon = icon[t.tone];
            return (
              <motion.div
                key={t.id}
                layout
                initial={{ opacity: 0, y: 24, scale: 0.9, filter: "blur(4px)" }}
                animate={{ opacity: 1, y: 0, scale: 1, filter: "blur(0px)" }}
                exit={{ opacity: 0, scale: 0.6, y: 8, filter: "blur(6px)", transition: { duration: 0.22 } }}
                transition={{ type: "spring", stiffness: 420, damping: 30 }}
                className="pointer-events-auto flex max-w-[min(92vw,520px)] items-center gap-3 rounded-full border border-line bg-raised/95 py-2 pl-3 pr-2 text-sm shadow-[0_12px_40px_-12px_rgb(0_0_0/0.6)] backdrop-blur"
              >
                <Icon size={16} className={color[t.tone]} />
                <span className="text-ink">{t.text}</span>
                <button
                  onClick={() => setToasts((all) => all.filter((x) => x.id !== t.id))}
                  className="rounded-full p-1 text-muted hover:bg-line hover:text-ink"
                  aria-label="Dismiss"
                >
                  <X size={14} />
                </button>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </div>
    </Ctx.Provider>
  );
}

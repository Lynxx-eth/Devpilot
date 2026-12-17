"use client";

import { AnimatePresence, motion } from "motion/react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { AuthCard } from "@/components/auth-card";
import { Button } from "@/components/motion/controls";
import { SwapText, useShake } from "@/components/motion/effects";
import { Field, Input } from "@/components/ui";
import { ApiError, get, post } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { ref, shake } = useShake<HTMLFormElement>();

  useEffect(() => {
    get<{ needs_setup: boolean; signed_in: boolean; totp: boolean }>("/auth/status").then((s) => {
      if (s.needs_setup) router.replace("/setup");
      else if (s.signed_in) router.replace("/");
      setNeedsCode(s.totp);
    }).catch(() => setError("The DevPilot server isn't answering. Start the backend, then reload."));
  }, [router]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await post("/auth/login", { password, code });
      router.replace("/");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Couldn't sign in";
      if (msg.includes("6-digit")) setNeedsCode(true);
      setError(msg);
      shake();
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Welcome back" explain="Sign in to your DevPilot workspace.">
      <form ref={ref} onSubmit={submit} className="space-y-4">
        <Field label="Password">
          <Input type="password" autoComplete="current-password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <AnimatePresence>
          {needsCode && (
            <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
              <Field label="Code from your authenticator app">
                <Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                  className="tnum tracking-[0.3em]" />
              </Field>
            </motion.div>
          )}
        </AnimatePresence>
        <AnimatePresence>
          {error && (
            <motion.p role="alert" initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="text-sm text-stop">
              {error}
            </motion.p>
          )}
        </AnimatePresence>
        <Button type="submit" variant="primary" className="w-full" disabled={busy || !password}>
          {busy && <Loader2 size={16} className="animate-spin" />}
          <SwapText text={busy ? "Signing in" : "Sign in"} />
        </Button>
      </form>
    </AuthCard>
  );
}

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
  const [mode, setMode] = useState<"login" | "reset">("login");
  const [resetCode, setResetCode] = useState("");
  const [newPw, setNewPw] = useState("");
  const [notice, setNotice] = useState("");
  const { ref, shake } = useShake<HTMLFormElement>();

  useEffect(() => {
    get<{ needs_setup: boolean; signed_in: boolean; totp: boolean; reset_available?: boolean }>("/auth/status").then((s) => {
      if (s.needs_setup) router.replace("/setup");
      else if (s.signed_in) router.replace("/");
      setNeedsCode(s.totp);
    }).catch(() => setError("The DevPilot server isn't answering. Start the backend, then reload."));
  }, [router]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (mode === "reset") {
        await post("/auth/reset-password", { reset_code: resetCode, new: newPw, code });
        await post("/auth/login", { password: newPw, code });
        router.replace("/");
        return;
      }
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
    <AuthCard title={mode === "reset" ? "Reset your password" : "Welcome back"}
      explain={mode === "reset" ? "Prove you own this server with your reset code, then choose a new password." : "Sign in to your DevPilot workspace."}>
      <form ref={ref} onSubmit={submit} className="space-y-4">
        {mode === "login" ? (
          <Field label="Password">
            <Input type="password" autoComplete="current-password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} required />
          </Field>
        ) : (
          <>
            <Field label="Reset code" hint="Your DEVPILOT_SETUP_CODE. Find it in Render: your DevPilot service > Environment.">
              <Input type="password" autoComplete="off" autoFocus value={resetCode} onChange={(e) => setResetCode(e.target.value)} required />
            </Field>
            <Field label="New password" hint="At least 10 characters.">
              <Input type="password" autoComplete="new-password" minLength={10} value={newPw} onChange={(e) => setNewPw(e.target.value)} required />
            </Field>
          </>
        )}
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
        {notice && <p className="text-sm text-ink-2">{notice}</p>}
        <Button type="submit" variant="primary" className="w-full"
          disabled={busy || (mode === "login" ? !password : !resetCode || newPw.length < 10)}>
          {busy && <Loader2 size={16} className="animate-spin" />}
          <SwapText text={mode === "reset" ? (busy ? "Resetting" : "Set new password") : (busy ? "Signing in" : "Sign in")} />
        </Button>
        <button type="button" className="block w-full text-center text-sm text-muted underline-offset-4 hover:text-ink hover:underline"
          onClick={() => { setMode(mode === "login" ? "reset" : "login"); setError(""); }}>
          {mode === "login" ? "Forgot your password?" : "Back to sign in"}
        </button>
      </form>
    </AuthCard>
  );
}

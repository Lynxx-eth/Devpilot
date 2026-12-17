"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { AuthCard } from "@/components/auth-card";
import { Button } from "@/components/motion/controls";
import { SwapText, useShake } from "@/components/motion/effects";
import { Field, Input } from "@/components/ui";
import { ApiError, get, post } from "@/lib/api";

export default function SetupPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [code, setCode] = useState("");
  const [codeRequired, setCodeRequired] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { ref, shake } = useShake<HTMLFormElement>();

  useEffect(() => {
    get<{ needs_setup: boolean; setup_code_required?: boolean }>("/auth/status")
      .then((s) => (s.needs_setup ? setCodeRequired(!!s.setup_code_required) : router.replace("/login")))
      .catch(() => {});
  }, [router]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pw.length < 10) return (setError("Use at least 10 characters for your password."), shake());
    if (pw !== pw2) return (setError("The two passwords don't match."), shake());
    setBusy(true);
    setError("");
    try {
      await post("/auth/setup", { name, email, password: pw, setup_code: code });
      router.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Setup failed");
      shake();
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Set up DevPilot" explain="This is a one-person workspace. You'll be the only account, so choose a strong password.">
      <form ref={ref} onSubmit={submit} className="space-y-4">
        {codeRequired && (
          <Field label="Setup code" hint="The DEVPILOT_SETUP_CODE value you set on your server. It proves this is your deployment.">
            <Input value={code} onChange={(e) => setCode(e.target.value)} required autoComplete="off" />
          </Field>
        )}
        <Field label="Your name"><Input value={name} onChange={(e) => setName(e.target.value)} required autoFocus /></Field>
        <Field label="Email" hint="Used as your sender name in emails. Optional for now.">
          <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" hint="At least 10 characters.">
          <Input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required />
        </Field>
        <Field label="Repeat password">
          <Input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required />
        </Field>
        {error && <p role="alert" className="text-sm text-stop">{error}</p>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy}>
          {busy && <Loader2 size={16} className="animate-spin" />}
          <SwapText text={busy ? "Creating your workspace" : "Create workspace"} />
        </Button>
      </form>
    </AuthCard>
  );
}

"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { ClipboardPaste, MessagesSquare, RefreshCw, Send, X } from "lucide-react";
import { ActionButton, Button } from "@/components/motion/controls";
import { Reveal, Skeleton, TextReveal } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { SafetyChecks } from "@/components/safety-checks";
import { AiMark, Badge, Card, Empty, Field, PageHeader, Select, Sheet, Textarea, type Tone } from "@/components/ui";
import { patch, post } from "@/lib/api";
import { ago, cx } from "@/lib/format";
import type { Conversation, Lead, Message } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";
import { useQueryParam } from "@/lib/use-query";

const STATUS: Record<Conversation["status"], { label: string; tone: Tone }> = {
  needs_you: { label: "Needs you", tone: "amber" },
  waiting: { label: "Waiting on them", tone: "sent" },
  open: { label: "Open", tone: "signal" },
  closed: { label: "Closed", tone: "muted" },
};

function Bubble({ m }: { m: Message }) {
  const out = m.direction === "out";
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className={cx("flex", out ? "justify-end" : "justify-start")}>
      <div className={cx("max-w-[85%] rounded-2xl border px-4 py-3",
        out ? "rounded-br-md border-signal/25 bg-signal/10" : "rounded-bl-md border-line bg-raised")}>
        <p className="mb-1 flex items-center gap-2 text-[11px] text-muted">
          <span className={out ? "text-[#8fb0ff]" : "text-pilot"}>{out ? (m.policy?.auto_sent ? "DevPilot, automatically" : "You") : "Client"}</span>
          <span>{ago(m.sent_at ?? m.created_at)}</span>
          {!out && m.intent && <Badge tone="pilot" className="h-5 text-[11px]">{m.intent.replace(/_/g, " ")}</Badge>}
        </p>
        <p className="whitespace-pre-wrap text-sm leading-relaxed text-ink">{m.body}</p>
      </div>
    </motion.div>
  );
}

function PendingDraft({ m, onDone }: { m: Message; onDone: () => void }) {
  const [body, setBody] = useState(m.body);
  const toast = useToast();
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="space-y-3 rounded-2xl border border-pilot/25 bg-pilot/[0.04] p-4">
      <div className="flex items-center justify-between">
        {m.ai_generated ? <AiMark provider={m.ai_provider} /> : <span className="text-xs text-pilot">Suggested reply from your template</span>}
        <Badge tone="amber">Waiting for you</Badge>
      </div>
      <SafetyChecks policy={m.policy} />
      <Textarea value={body} onChange={(e) => setBody(e.target.value)} aria-label="Reply" className="min-h-36 bg-night/70" />
      <div className="flex flex-wrap gap-2">
        <ActionButton label="Approve & send" working="Sending" done="Sent" icon={<Send size={15} />}
          onAction={async () => {
            const r = await post<{ status: string; error: string }>(`/messages/${m.id}/approve`, { body });
            if (r.status === "failed") throw new Error(r.error);
            if (r.status === "approved") toast(r.error || "Approved", "info");
            onDone();
          }} />
        <ActionButton variant="ghost" label="Discard suggestion" working="Discarding" done="Discarded" icon={<X size={15} />}
          onAction={async () => { await post(`/messages/${m.id}/reject`); onDone(); }} />
      </div>
    </motion.div>
  );
}

function Thread({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { data: c, setData, loading, reload } = useData<Conversation>(`/conversations/${id}`);
  const [mode, setMode] = useState<"reply" | "log" | null>(null);
  const [text, setText] = useState("");
  const toast = useToast();
  const refresh = async () => { await reload(); onChanged(); announceChange(); };

  if (loading || !c) return <div className="space-y-3 p-5"><Skeleton className="h-16" /><Skeleton className="ml-auto h-24 w-3/4" /><Skeleton className="h-16 w-2/3" /></div>;
  const visible = (c.messages ?? []).filter((m) => ["sent", "received"].includes(m.status));
  const pending = (c.messages ?? []).filter((m) => m.kind === "reply" && m.status === "needs_review");
  const approvedUnsent = (c.messages ?? []).filter((m) => m.status === "approved");

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-3 border-b border-line-soft px-5 py-3.5">
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-semibold text-ink">{c.company}</h2>
          <p className="truncate text-xs text-muted">{c.subject}, with {c.counterpart_email}</p>
        </div>
        <Badge tone={STATUS[c.status].tone}>{STATUS[c.status].label}</Badge>
        {c.status !== "closed" ? (
          <Button size="sm" variant="ghost" onClick={async () => { setData({ ...c, ...(await patch<Conversation>(`/conversations/${id}`, { status: "closed" })) }); onChanged(); }}>Close</Button>
        ) : (
          <Button size="sm" variant="ghost" onClick={async () => { setData({ ...c, ...(await patch<Conversation>(`/conversations/${id}`, { status: "open" })) }); onChanged(); }}>Reopen</Button>
        )}
      </div>
      <div className="flex-1 space-y-3 overflow-y-auto px-5 py-5">
        {visible.map((m) => <Bubble key={m.id} m={m} />)}
        {approvedUnsent.map((m) => (
          <p key={m.id} className="text-right text-xs text-amber">Approved reply not sent yet: {m.error || "waiting to send"}</p>
        ))}
        {pending.map((m) => <PendingDraft key={m.id} m={m} onDone={refresh} />)}
      </div>
      <div className="border-t border-line-soft p-4">
        <AnimatePresence mode="wait" initial={false}>
          {mode ? (
            <motion.div key={mode} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 6 }} className="space-y-2">
              <p className="text-xs text-muted">{mode === "reply" ? "Write your own reply. It's sent as you wrote it." : "Paste a reply the client sent you. DevPilot will sort it and suggest an answer."}</p>
              <Textarea autoFocus value={text} onChange={(e) => setText(e.target.value)} className="min-h-28" aria-label={mode === "reply" ? "Your reply" : "Client's reply"} />
              <div className="flex gap-2">
                <ActionButton label={mode === "reply" ? "Send reply" : "Add their reply"} working={mode === "reply" ? "Sending" : "Reading"} done="Done"
                  icon={mode === "reply" ? <Send size={15} /> : <ClipboardPaste size={15} />} disabled={!text.trim()}
                  onAction={async () => {
                    if (mode === "reply") {
                      const r = await post<{ status: string; error: string }>(`/conversations/${id}/reply`, { body: text });
                      if (r.status === "failed") throw new Error(r.error);
                      if (r.status === "approved") toast(r.error, "info");
                    } else {
                      await post(`/conversations/${id}/inbound`, { body: text });
                    }
                    setText("");
                    setMode(null);
                    await refresh();
                  }} />
                <Button variant="ghost" onClick={() => { setMode(null); setText(""); }}>Cancel</Button>
              </div>
            </motion.div>
          ) : (
            <motion.div key="buttons" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => setMode("reply")}><Send size={15} />Write a reply</Button>
              <Button onClick={() => setMode("log")}><ClipboardPaste size={15} />Paste a reply you received</Button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

function LogInbound({ onDone }: { onDone: (id: number) => void }) {
  const { data } = useData<{ leads: Lead[] }>("/leads?status=&q=");
  const [leadId, setLeadId] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">For when a lead emails you first. Pick the lead, paste their email, and DevPilot will sort it like any other reply.</p>
      <Field label="Lead">
        <Select value={leadId} onChange={(e) => setLeadId(e.target.value)}>
          <option value="">Choose a lead</option>
          {data?.leads.filter((l) => l.email).map((l) => <option key={l.id} value={l.id}>{l.company} ({l.email})</option>)}
        </Select>
      </Field>
      <Field label="Subject"><input className="h-10 w-full rounded-[var(--radius-control)] border border-line bg-night/60 px-3 text-sm focus:border-signal focus:outline-none" value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>
      <Field label="Their email"><Textarea value={body} onChange={(e) => setBody(e.target.value)} className="min-h-40" /></Field>
      <ActionButton label="Add conversation" working="Reading" done="Added" disabled={!leadId || !subject || !body}
        onAction={async () => { const c = await post<Conversation>("/conversations", { lead_id: Number(leadId), subject, body }); onDone(c.id); }} />
    </div>
  );
}

export default function ConversationsPage() {
  const { data, loading, reload } = useData<Conversation[]>("/conversations", { listen: true });
  const [active, setActive] = useState<number | null>(null);
  const [logOpen, setLogOpen] = useState(false);
  const toast = useToast();
  const param = useQueryParam("c");
  useEffect(() => { if (param) setActive(Number(param)); }, [param]);
  useEffect(() => { if (active === null && data?.length) setActive(data[0].id); }, [data, active]);

  return (
    <div>
      <PageHeader title="Conversations" explain="Email threads with leads. Routine replies can go out automatically; anything about price, scope, dates or contracts waits for you."
        actions={<>
          <Button onClick={() => setLogOpen(true)}><ClipboardPaste size={15} />Log an email</Button>
          <ActionButton variant="secondary" label="Check Gmail now" working="Checking" done="Checked" icon={<RefreshCw size={15} />}
            onAction={async () => { const r = await post<{ new_replies: number }>("/sync"); toast(r.new_replies ? `${r.new_replies} new repl${r.new_replies === 1 ? "y" : "ies"}` : "No new replies", "info"); reload(); announceChange(); }} />
        </>} />

      <Reveal ready={!loading} skeleton={<Skeleton className="h-[560px] rounded-2xl" />}>
        {!data?.length ? (
          <Card><Empty icon={<MessagesSquare size={22} />} title="No conversations yet"
            body="A conversation starts when you send a first email to a lead, or when you log an email a lead sent you." /></Card>
        ) : (
          <Card className="grid min-h-[600px] overflow-hidden lg:grid-cols-[340px_1fr]">
            <ul className="max-h-[70vh] overflow-y-auto border-b border-line-soft lg:max-h-none lg:border-b-0 lg:border-r">
              {data.map((c) => (
                <li key={c.id}>
                  <button onClick={() => setActive(c.id)} aria-current={active === c.id}
                    className={cx("relative w-full border-b border-line-soft px-4 py-3.5 text-left", active === c.id ? "bg-raised" : "hover:bg-raised/50")}>
                    {active === c.id && <motion.span layoutId="conv-active" className="absolute inset-y-0 left-0 w-0.5 bg-signal" />}
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium text-ink">{c.company}</span>
                      <span className="shrink-0 text-[11px] text-faint">{ago(c.last_message_at)}</span>
                    </span>
                    <span className="mt-0.5 block truncate text-xs text-muted">{c.last_snippet}</span>
                    <Badge tone={STATUS[c.status].tone} className="mt-2 h-5 text-[11px]">{c.status === "needs_you" ? <TextReveal text="Needs you" /> : STATUS[c.status].label}</Badge>
                  </button>
                </li>
              ))}
            </ul>
            <div className="min-h-[520px]">
              {active !== null && <Thread key={active} id={active} onChanged={reload} />}
            </div>
          </Card>
        )}
      </Reveal>
      <Sheet open={logOpen} onClose={() => setLogOpen(false)} title="Log an email from a lead">
        <LogInbound onDone={(id) => { setLogOpen(false); reload(); setActive(id); announceChange(); }} />
      </Sheet>
    </div>
  );
}

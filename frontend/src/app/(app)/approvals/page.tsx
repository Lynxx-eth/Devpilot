"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Calculator, CheckCircle2, Copy, Inbox, Send, Trash2 } from "lucide-react";
import { ActionButton, Button } from "@/components/motion/controls";
import { IconSwap, Reveal, Skeleton, TextReveal } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { SafetyChecks } from "@/components/safety-checks";
import { AiMark, Badge, Card, Empty, Input, PageHeader, Textarea } from "@/components/ui";
import { post } from "@/lib/api";
import { ago, money } from "@/lib/format";
import type { Approval, Message } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";

const INTENT_LABEL: Record<string, string> = {
  acknowledge: "Acknowledgement", thanks: "Thank-you", portfolio_request: "Asked for examples", schedule_call: "Wants a call",
  general_question: "General question", pricing: "Asked about price", scope: "Described the work", deadline: "Asked about timing",
  contract: "Contract or legal", payment: "Payment", not_interested: "Not interested", other: "Something else",
};

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button variant="ghost" size="sm" onClick={async () => {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }}>
      <IconSwap show={copied ? "b" : "a"} a={<Copy size={14} />} b={<CheckCircle2 size={14} className="text-go" />} />
      {copied ? "Copied" : "Copy"}
    </Button>
  );
}

function MessageItem({ a, onDone }: { a: Approval; onDone: (id: number) => void }) {
  const m = a.message as Message;
  const [subject, setSubject] = useState(m.subject);
  const [body, setBody] = useState(m.body);
  const toast = useToast();
  const isReply = m.kind === "reply";
  const edited = subject !== m.subject || body !== m.body;

  const approve = async () => {
    const r = await post<{ status: string; error: string }>(`/messages/${m.id}/approve`, { subject, body });
    if (r.status === "sent") toast(isReply ? "Reply sent" : `Sent to ${m.to_email}`);
    else if (r.status === "approved") toast(r.error || "Approved. It will send shortly", "info");
    else if (r.status === "failed") throw new Error(r.error || "Sending failed");
    setTimeout(() => onDone(a.id), 700);
    announceChange();
  };
  const discard = async () => {
    await post(`/messages/${m.id}/reject`);
    toast("Draft discarded", "info");
    onDone(a.id);
    announceChange();
  };

  return (
    <div className="grid gap-5 p-5 lg:grid-cols-[1fr_1.35fr]">
      <div className="space-y-4">
        {isReply && a.inbound ? (
          <div>
            <p className="mb-2 flex items-center gap-2 text-xs text-muted">
              Their message <Badge tone="pilot">{INTENT_LABEL[m.intent] ?? m.intent}</Badge>
              <span className="tnum">{Math.round(m.confidence * 100)}% sure</span>
            </p>
            <div className="max-h-64 overflow-y-auto whitespace-pre-wrap rounded-xl border border-line-soft bg-night/50 p-4 text-sm leading-relaxed text-ink-2">
              {a.inbound.body}
            </div>
            {m.policy?.summary && <p className="mt-2 text-[13px] text-muted">In short: {m.policy.summary}</p>}
          </div>
        ) : (
          <div className="rounded-xl border border-line-soft bg-night/40 p-4 text-sm">
            <p className="text-muted">To</p>
            <p className="text-ink">{m.to_email}</p>
            <p className="mt-3 text-muted">Why it needs you</p>
            <p className="text-ink-2">{a.reason}</p>
            {m.follow_up_step > 0 && <p className="mt-3 text-[13px] text-muted">Follow-up {m.follow_up_step}: they haven&apos;t replied to your last email.</p>}
          </div>
        )}
        {isReply && <SafetyChecks policy={m.policy} />}
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between gap-3">
          {m.ai_generated ? <AiMark provider={m.ai_provider} /> : <span className="text-xs text-muted">From your template</span>}
          {edited && <Badge tone="signal">Edited by you</Badge>}
        </div>
        <Input value={subject} onChange={(e) => setSubject(e.target.value)} aria-label="Subject" className="mb-2 font-medium" />
        <div className="relative">
          <Textarea value={body} onChange={(e) => setBody(e.target.value)} aria-label="Email body" className="min-h-64 text-[14px]" />
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <ActionButton onAction={approve} label={isReply ? "Approve & send reply" : "Approve & send"} working="Sending" done="Sent"
            icon={<Send size={15} />} />
          <ActionButton onAction={discard} label="Discard" working="Discarding" done="Discarded" variant="ghost" icon={<Trash2 size={15} />} />
          <span className="ml-auto"><CopyButton text={`Subject: ${subject}\n\n${body}`} /></span>
        </div>
      </div>
    </div>
  );
}

function QuoteItem({ a }: { a: Approval }) {
  const e = a.estimate;
  if (!e) return null;
  const t = e.breakdown.tiers;
  return (
    <div className="flex flex-wrap items-center gap-6 p-5">
      <div className="flex-1">
        <p className="text-sm text-muted">{e.company ? `For ${e.company}. ` : ""}{e.breakdown.adjusted_hours} hours including buffer, about {e.breakdown.weeks} weeks of work.</p>
        <div className="mt-3 flex flex-wrap gap-6 tnum">
          {(["competitive", "recommended", "premium"] as const).map((k) => (
            <div key={k}>
              <p className="text-xs capitalize text-muted">{k}</p>
              <p className={k === "recommended" ? "text-xl font-semibold text-ink" : "text-xl text-ink-2"}>{money(t[k].price)}</p>
            </div>
          ))}
        </div>
      </div>
      <Link href={`/pricing?e=${e.id}`}><Button variant="primary" className="nudge-link">Decide the price <ArrowRight size={15} /></Button></Link>
    </div>
  );
}

export default function ApprovalsPage() {
  const { data, setData, loading, reload } = useData<Approval[]>("/approvals", { listen: true });
  const [gone, setGone] = useState<number[]>([]);
  const toast = useToast();
  const items = (data ?? []).filter((a) => !gone.includes(a.id));
  const firstEmails = items.filter((a) => a.kind === "message" && a.message?.kind === "outreach" && a.message.status === "needs_review");

  return (
    <div>
      <PageHeader title="Needs you" explain="Drafts and decisions waiting for your approval. Nothing here goes out until you say so."
        actions={firstEmails.length > 1 ? (
          <ActionButton label={`Approve all ${firstEmails.length} first emails`} working="Approving" done="Approved" icon={<CheckCircle2 size={15} />}
            onAction={async () => {
              if (!confirm(`Approve and send ${firstEmails.length} first emails? Skim them first. Replies to clients still need you one by one.`)) return;
              const r = await post<{ sent: number; queued: number; skipped: number }>("/approvals/approve-all", { ids: firstEmails.map((a) => a.message!.id) });
              toast(r.sent ? `${r.sent} sent${r.queued ? `, ${r.queued} waiting (daily limit or Gmail not connected)` : ""}` :
                `${r.queued} approved. Connect Gmail to send them, or copy them from Outreach`);
              reload();
              announceChange();
            }} />
        ) : undefined} />
      <Reveal ready={!loading} skeleton={<div className="space-y-4">{[0, 1].map((i) => <Skeleton key={i} className="h-72 rounded-2xl" />)}</div>}>
        {items.length === 0 ? (
          <Card>
            <Empty icon={<Inbox size={22} />} title="Nothing waiting on you"
              body="When DevPilot drafts an email, a reply needs judgement, or a quote needs a price, it shows up here."
              action={<Link href="/leads"><Button variant="primary">Go to leads</Button></Link>} />
          </Card>
        ) : (
          <motion.ul layout className="space-y-4">
            <AnimatePresence initial={false}>
              {items.map((a) => (
                <motion.li key={a.id} layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, x: 60, height: 0, marginTop: 0, transition: { duration: 0.35 } }}>
                  <Card className="overflow-hidden">
                    <div className="flex flex-wrap items-center gap-3 border-b border-line-soft px-5 py-3">
                      <span className="grid size-7 place-items-center rounded-full bg-amber/15 text-amber">
                        {a.kind === "quote" ? <Calculator size={14} /> : <Send size={14} />}
                      </span>
                      <h2 className="font-medium text-ink"><TextReveal text={a.title} /></h2>
                      <span className="ml-auto text-xs text-faint">{ago(a.created_at)}</span>
                    </div>
                    {a.kind === "message" && a.message ? (
                      <MessageItem a={a} onDone={(id) => { setGone((g) => [...g, id]); setTimeout(() => setData((d) => d?.filter((x) => x.id !== id) ?? null), 400); }} />
                    ) : (
                      <QuoteItem a={a} />
                    )}
                  </Card>
                </motion.li>
              ))}
            </AnimatePresence>
          </motion.ul>
        )}
      </Reveal>
    </div>
  );
}

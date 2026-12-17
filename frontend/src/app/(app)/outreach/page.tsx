"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, ArrowRight, MailCheck, Send } from "lucide-react";
import { ActionButton, Button } from "@/components/motion/controls";
import { Reveal, Skeleton } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { AiMark, Badge, Card, Empty, MESSAGE_STATUS, PageHeader } from "@/components/ui";
import { post } from "@/lib/api";
import { ago, cx } from "@/lib/format";
import type { Message } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";

interface OutreachData { messages: Message[]; sent_today: number; gmail_connected: boolean }

const TABS = [
  { key: "needs_review", label: "Waiting for you", explain: "Drafts you haven't approved yet." },
  { key: "approved", label: "Approved, not sent", explain: "Approved, but held back by the daily limit or because Gmail isn't connected." },
  { key: "sent", label: "Sent", explain: "Delivered through Gmail or marked as sent by you." },
  { key: "other", label: "Failed or discarded", explain: "Emails that bounced at Gmail or that you threw away." },
] as const;

export default function OutreachPage() {
  const { data, loading, reload } = useData<OutreachData>("/outreach", { listen: true });
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("needs_review");
  const [open, setOpen] = useState<number | null>(null);
  const toast = useToast();
  const list = (data?.messages ?? []).filter((m) =>
    tab === "other" ? ["failed", "cancelled"].includes(m.status) : m.status === tab);
  const count = (k: string) => (data?.messages ?? []).filter((m) => (k === "other" ? ["failed", "cancelled"].includes(m.status) : m.status === k)).length;

  return (
    <div>
      <PageHeader title="Outreach" explain="Every first email and follow-up DevPilot has drafted, and where each one is."
        actions={data && <p className="text-sm text-muted"><span className="tnum text-ink">{data.sent_today}</span> sent today</p>} />

      {data && !data.gmail_connected && (
        <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }}
          className="mb-5 flex flex-wrap items-center gap-3 rounded-xl border border-amber/25 bg-amber/5 px-4 py-3 text-sm">
          <AlertTriangle size={16} className="text-amber" />
          <span className="flex-1 text-ink-2">Gmail isn&apos;t connected, so approved emails wait here. Copy them into your mail app and mark them as sent, or connect Gmail.</span>
          <Link href="/settings#gmail" className="nudge-link flex items-center gap-1 text-[#8fb0ff]">Connect Gmail <ArrowRight size={14} /></Link>
        </motion.div>
      )}

      <div className="mb-4 flex flex-wrap gap-1" role="tablist">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={cx("relative h-9 rounded-lg px-3 text-sm", tab === t.key ? "text-ink" : "text-muted hover:text-ink")}>
            {tab === t.key && <motion.span layoutId="outreach-tab" className="absolute inset-0 rounded-lg bg-raised ring-1 ring-line" />}
            <span className="relative">{t.label} <span className="tnum text-faint">{count(t.key)}</span></span>
          </button>
        ))}
      </div>
      <p className="mb-4 text-[13px] text-muted">{TABS.find((t) => t.key === tab)!.explain}</p>

      <Card className="overflow-hidden">
        <Reveal ready={!loading} skeleton={<div className="space-y-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div>}>
          {list.length === 0 ? (
            <Empty icon={<MailCheck size={22} />} title="Nothing in this list"
              body={tab === "needs_review" ? "Open a lead and choose Draft first email to start." : "Emails move here as they progress."}
              action={tab === "needs_review" ? <Link href="/leads"><Button variant="primary">Open leads</Button></Link> : undefined} />
          ) : (
            <ul>
              {list.map((m) => (
                <li key={m.id} className="border-b border-line-soft last:border-0">
                  <button onClick={() => setOpen(open === m.id ? null : m.id)} aria-expanded={open === m.id}
                    className="flex w-full items-center gap-4 px-5 py-3.5 text-left hover:bg-raised/50">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium text-ink">{m.subject}</span>
                      <span className="block truncate text-xs text-muted">
                        {m.company || m.to_email}{m.follow_up_step ? `, follow-up ${m.follow_up_step}` : ""}
                      </span>
                    </span>
                    {m.error && m.status !== "sent" && <span className="hidden max-w-xs truncate text-xs text-amber md:block">{m.error}</span>}
                    <Badge tone={MESSAGE_STATUS[m.status].tone}>{MESSAGE_STATUS[m.status].label}</Badge>
                    <span className="w-20 text-right text-xs text-faint">{ago(m.sent_at ?? m.created_at)}</span>
                  </button>
                  <AnimatePresence initial={false}>
                    {open === m.id && (
                      <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
                        <div className="space-y-3 px-5 pb-5">
                          {m.ai_generated && <AiMark provider={m.ai_provider} />}
                          <pre className="whitespace-pre-wrap rounded-xl border border-line-soft bg-night/50 p-4 font-sans text-sm leading-relaxed text-ink-2">{m.body}</pre>
                          <div className="flex flex-wrap gap-2">
                            {m.status === "needs_review" && <Link href="/approvals"><Button variant="primary" size="sm">Review in Needs you</Button></Link>}
                            {m.status === "approved" && (
                              <>
                                <Button size="sm" onClick={async () => { await navigator.clipboard.writeText(`To: ${m.to_email}\nSubject: ${m.subject}\n\n${m.body}`); toast("Copied. Paste it into your mail app"); }}>Copy email</Button>
                                <ActionButton size="sm" label="Mark as sent" working="Saving" done="Marked" icon={<Send size={14} />}
                                  onAction={async () => { await post(`/messages/${m.id}/mark-sent`); reload(); announceChange(); }} />
                              </>
                            )}
                            {m.status === "failed" && (
                              <ActionButton size="sm" label="Try again" working="Sending" done="Sent" icon={<Send size={14} />}
                                onAction={async () => { const r = await post<{ status: string; error: string }>(`/messages/${m.id}/approve`, {}); if (r.status === "failed") throw new Error(r.error); reload(); }} />
                            )}
                          </div>
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </li>
              ))}
            </ul>
          )}
        </Reveal>
      </Card>
    </div>
  );
}

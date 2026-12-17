"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowRight, Bot, Briefcase, Calculator, CheckCircle2, Circle, Inbox, Mail, UserPlus, UserRound } from "lucide-react";
import { BarList, LineChart } from "@/components/charts";
import { GooeyMenu } from "@/components/motion/controls";
import { NumberPop, Reveal, Skeleton } from "@/components/motion/effects";
import { Card, CardHead, LEAD_STATUS } from "@/components/ui";
import { ago, cx, describeAudit, money, shortDate } from "@/lib/format";
import type { Approval, AuditEntry } from "@/lib/types";
import { useData } from "@/lib/use-data";

interface Dashboard {
  owner: string;
  metrics: { qualified_leads: number; needs_you: number; active_projects: number; revenue_month: number; currency: string };
  activity: { week: string; leads: number; sent: number; replies: number }[];
  pipeline: Record<string, number>;
  approvals: Approval[];
  recent: AuditEntry[];
  checklist: { key: string; label: string; hint: string; done: boolean; href: string }[];
  system: {
    gmail: boolean;
    gmail_address: string;
    last_sync: string | null;
    ai: { provider: string; today: number; month: number; monthly_budget: number };
    conversations_need_you: number;
  };
}

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function summary(d: Dashboard) {
  const parts: string[] = [];
  if (d.metrics.needs_you) parts.push(`${d.metrics.needs_you} ${d.metrics.needs_you === 1 ? "thing needs" : "things need"} your decision`);
  if (d.metrics.qualified_leads) parts.push(`${d.metrics.qualified_leads} qualified ${d.metrics.qualified_leads === 1 ? "lead is" : "leads are"} ready to contact`);
  if (d.metrics.active_projects) parts.push(`${d.metrics.active_projects} ${d.metrics.active_projects === 1 ? "project is" : "projects are"} in progress`);
  if (!parts.length) return "Nothing is waiting on you. A good time to add leads or tidy your portfolio.";
  return parts.join(", ").replace(/, ([^,]*)$/, " and $1") + ".";
}

const METRICS = [
  { key: "needs_you", label: "Waiting on you", explain: "Emails and quotes DevPilot won't send without your OK", href: "/approvals", tone: "text-amber" },
  { key: "qualified_leads", label: "Qualified leads", explain: "Scored 50 or more and not contacted yet", href: "/leads?status=qualified", tone: "text-go" },
  { key: "active_projects", label: "Active projects", explain: "Planning, in progress or in final review", href: "/projects", tone: "text-[#8fb0ff]" },
  { key: "revenue_month", label: "Paid this month", explain: "Invoices marked paid since the 1st", href: "/money", tone: "text-go" },
] as const;

/** Pending approvals as a stack of cards. Hovering fans them out so you can see what's underneath. */
function ApprovalStack({ items, total }: { items: Approval[]; total: number }) {
  const [fan, setFan] = useState(false);
  if (!items.length) {
    return (
      <div className="flex h-full min-h-48 flex-col items-center justify-center px-6 pb-8 text-center">
        <CheckCircle2 className="mb-3 text-go" size={28} />
        <p className="font-medium text-ink">You&apos;re all caught up</p>
        <p className="mt-1 max-w-xs text-sm text-muted">New drafts, escalated replies and quotes will stack up here.</p>
      </div>
    );
  }
  const shown = items.slice(0, 3);
  const CARD = 100;
  return (
    <Link href="/approvals" className="group relative block px-5 pb-6 pt-1" aria-label={`Review ${total} waiting items`}
      onPointerEnter={() => setFan(true)} onPointerLeave={() => setFan(false)} onFocus={() => setFan(true)} onBlur={() => setFan(false)}>
      <motion.div className="relative" animate={{ height: CARD + (shown.length - 1) * (fan ? 66 : 12) }}
        transition={{ type: "spring", stiffness: 300, damping: 28 }}>
        {shown.map((a, i) => {
          const isQuote = a.kind === "quote";
          return (
            <motion.div
              key={a.id}
              className="absolute inset-x-0 top-0 rounded-xl border border-line bg-raised p-4 shadow-[0_10px_30px_-12px_rgb(0_0_0/0.7)]"
              style={{ zIndex: 10 - i, transformOrigin: "top center" }}
              initial={{ y: 30, opacity: 0 }}
              animate={fan ? { y: i * 66, scale: 1, opacity: 1 } : { y: i * 12, scale: 1 - i * 0.04, opacity: 1 - i * 0.25 }}
              transition={{ type: "spring", stiffness: 300, damping: 26 }}
            >
              <div className="flex items-center gap-2 text-xs">
                <span className="pulse-dot relative size-1.5 rounded-full bg-amber text-amber" />
                <span className="text-amber">{isQuote ? "Price to decide" : a.message?.kind === "reply" ? "Reply to approve" : "Email to approve"}</span>
                <span className="ml-auto text-faint">{ago(a.created_at)}</span>
              </div>
              <p className="mt-2 truncate font-medium text-ink">{a.title}</p>
              <p className="mt-0.5 line-clamp-1 text-[13px] text-muted">{a.reason}</p>
            </motion.div>
          );
        })}
      </motion.div>
      <p className="mt-3 flex items-center gap-1.5 text-sm text-[#8fb0ff] nudge-link">
        Review {total === 1 ? "it" : `all ${total}`} <ArrowRight size={15} />
      </p>
    </Link>
  );
}

export default function Overview() {
  const router = useRouter();
  const { data, loading } = useData<Dashboard>("/dashboard", { listen: true });
  const d = data;
  const pendingSetup = d?.checklist.filter((c) => !c.done) ?? [];

  return (
    <div>
      <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <h1 className="title-cut text-[30px] font-semibold leading-tight">
            {greeting()}{d?.owner ? `, ${d.owner.split(" ")[0]}` : ""}.
          </h1>
          <p className="mt-1.5 text-[15px] text-ink-2">{d ? summary(d) : <span className="inline-block h-4 w-80 skeleton align-middle" />}</p>
        </div>
        <GooeyMenu actions={[
          { label: "Add a lead", icon: <UserPlus size={17} />, onClick: () => router.push("/leads?new=1") },
          { label: "Price a project", icon: <Calculator size={17} />, onClick: () => router.push("/pricing?new=1") },
          { label: "Start a project", icon: <Briefcase size={17} />, onClick: () => router.push("/projects?new=1") },
        ]} />
      </header>

      <div className="grid gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHead title="Needs you" explain="Nothing here is sent or promised until you approve it." />
          <Reveal ready={!loading && !!d} skeleton={<div className="px-5 pb-6"><Skeleton className="h-36" /></div>}>
            {d && <ApprovalStack items={d.approvals} total={d.metrics.needs_you} />}
          </Reveal>
        </Card>

        <div className="grid grid-cols-2 gap-5 lg:col-span-7">
          {METRICS.map((m) => (
            <Link key={m.key} href={m.href} className="group rounded-[var(--radius-card)] border border-line-soft bg-panel p-5 transition-colors hover:border-line">
              <p className="text-sm font-medium text-ink-2">{m.label}</p>
              <p className={cx("title-cut mt-2 text-[34px] font-semibold leading-none", m.tone)}>
                {d ? (
                  <NumberPop value={d.metrics[m.key]} format={m.key === "revenue_month" ? (n) => money(n, d.metrics.currency, true) : undefined} />
                ) : (
                  <span className="inline-block h-8 w-16 skeleton" />
                )}
              </p>
              <p className="mt-3 text-[13px] leading-snug text-muted">{m.explain}</p>
            </Link>
          ))}
        </div>

        <Card className="lg:col-span-8">
          <CardHead title="Weekly activity" explain="Leads you added, emails sent and replies received, over the last 8 weeks." />
          <div className="px-5 pb-5">
            {d ? (
              <LineChart data={d.activity} x="week" xLabel={(w) => shortDate(w)}
                series={[{ key: "leads", label: "Leads added" }, { key: "sent", label: "Emails sent" }, { key: "replies", label: "Replies received" }]} />
            ) : <Skeleton className="h-56" />}
          </div>
        </Card>

        <Card className="lg:col-span-4">
          <CardHead title="Lead pipeline" explain="Where every lead stands right now."
            action={<Link href="/leads" className="nudge-link flex items-center gap-1 text-[13px] text-[#8fb0ff]">Open <ArrowRight size={14} /></Link>} />
          <div className="px-5 pb-5">
            {d ? (
              <BarList rows={["new", "researched", "qualified", "contacted", "replied", "won"].map((s) => ({
                label: LEAD_STATUS[s].label, value: d.pipeline[s] ?? 0, hint: LEAD_STATUS[s].explain,
              }))} />
            ) : <Skeleton className="h-56" />}
          </div>
        </Card>

        <Card className="lg:col-span-7">
          <CardHead title="Recent activity" explain="What you and DevPilot did, newest first." />
          <ul className="px-5 pb-4">
            {d && d.recent.length === 0 && <li className="py-6 text-sm text-muted">Your actions will be listed here.</li>}
            {d?.recent.map((a) => (
              <li key={a.id} className="flex items-center gap-3 border-t border-line-soft py-2.5 first:border-t-0">
                <span className={cx("grid size-7 shrink-0 place-items-center rounded-full",
                  a.actor === "ai" ? "bg-pilot/12 text-pilot" : a.actor === "owner" ? "bg-signal/15 text-[#8fb0ff]" : "bg-line text-muted")}>
                  {a.actor === "ai" ? <Bot size={14} /> : a.actor === "owner" ? <UserRound size={14} /> : <Mail size={14} />}
                </span>
                <span className="flex-1 truncate text-sm text-ink">{describeAudit(a)}</span>
                <span className="shrink-0 text-xs text-faint">{ago(a.created_at)}</span>
              </li>
            ))}
            {!d && [0, 1, 2, 3].map((i) => <Skeleton key={i} className="my-2 h-8" />)}
          </ul>
        </Card>

        <Card className="lg:col-span-5">
          {pendingSetup.length > 0 ? (
            <>
              <CardHead title="Get set up" explain={`${d!.checklist.length - pendingSetup.length} of ${d!.checklist.length} done. Each step unlocks part of the workflow.`} />
              <ul className="px-3 pb-3">
                {d!.checklist.map((c) => (
                  <li key={c.key}>
                    <Link href={c.href} className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-raised">
                      {c.done ? <CheckCircle2 size={18} className="text-go" /> : <Circle size={18} className="text-faint" />}
                      <span className="flex-1">
                        <span className={cx("block text-sm", c.done ? "text-muted line-through decoration-faint" : "text-ink")}>{c.label}</span>
                        {!c.done && <span className="block text-xs text-muted">{c.hint}</span>}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <>
              <CardHead title="Connections" explain="The services DevPilot uses on your behalf." />
              {d && (
                <dl className="space-y-3 px-5 pb-5 text-sm">
                  <div className="flex justify-between gap-4"><dt className="text-muted">Gmail</dt>
                    <dd className="text-right text-ink">{d.system.gmail ? `${d.system.gmail_address}, checked ${ago(d.system.last_sync)}` : "Not connected"}</dd></div>
                  <div className="flex justify-between gap-4"><dt className="text-muted">AI provider</dt>
                    <dd className="text-ink">{d.system.ai.provider === "none" ? "Off (templates only)" : d.system.ai.provider === "openai" ? "OpenAI" : "Gemini"}</dd></div>
                  <div className="flex justify-between gap-4"><dt className="text-muted">AI spend this month</dt>
                    <dd className="tnum text-ink">${d.system.ai.month.toFixed(2)} of ${d.system.ai.monthly_budget.toFixed(2)}</dd></div>
                </dl>
              )}
            </>
          )}
        </Card>
      </div>
      {!d && !loading && <p className="mt-6 text-sm text-stop"><Inbox className="mr-2 inline" size={16} />Couldn&apos;t load the dashboard. Is the backend running?</p>}
    </div>
  );
}

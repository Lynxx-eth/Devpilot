"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, Calculator, Copy, Plus, Sparkles, Trash2 } from "lucide-react";
import { ActionButton, Button } from "@/components/motion/controls";
import { NumberPop, Reveal, Shimmer, Skeleton, confettiBurst } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { Badge, Card, Empty, Field, Input, PageHeader, Select, Sheet, Textarea, Toggle, type Tone } from "@/components/ui";
import { del, patch, post } from "@/lib/api";
import { ago, cx, money } from "@/lib/format";
import type { Estimate, EstimateItem, Lead } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";
import { clearQuery, useQueryParam } from "@/lib/use-query";

const EST_STATUS: Record<Estimate["status"], { label: string; tone: Tone }> = {
  draft: { label: "Needs your price", tone: "amber" },
  approved: { label: "Price approved", tone: "signal" },
  sent: { label: "Sent to client", tone: "sent" },
  accepted: { label: "Accepted", tone: "go" },
  declined: { label: "Declined", tone: "muted" },
};
const TIERS = [
  { key: "competitive", label: "Competitive" },
  { key: "recommended", label: "Recommended" },
  { key: "premium", label: "Premium" },
] as const;

function NewEstimate({ leadId, onCreated }: { leadId: string | null; onCreated: (e: Estimate) => void }) {
  const { data } = useData<{ leads: Lead[] }>("/leads?status=&q=");
  const [title, setTitle] = useState("");
  const [lead, setLead] = useState(leadId ?? "");
  const [brief, setBrief] = useState("");
  const [useAi, setUseAi] = useState(true);
  const [busy, setBusy] = useState(false);
  return (
    <div className="space-y-4">
      <Field label="Project name"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Client portal for Northstar" autoFocus /></Field>
      <Field label="For which lead?" hint="Optional. Linking it marks the lead as won if the quote is accepted.">
        <Select value={lead} onChange={(e) => setLead(e.target.value)}>
          <option value="">No lead</option>
          {data?.leads.map((l) => <option key={l.id} value={l.id}>{l.company}</option>)}
        </Select>
      </Field>
      <Field label="What does the client want?" hint="Paste their email or describe it. DevPilot turns this into line items with hours.">
        <Textarea value={brief} onChange={(e) => setBrief(e.target.value)} className="min-h-40" placeholder="We need a portal where customers log in, upload documents and pay invoices with Stripe…" />
      </Field>
      <Toggle checked={useAi} onChange={setUseAi} label="Let AI draft the line items" hint="Uses your AI provider if one is set up. Otherwise DevPilot matches keywords. Either way, you set the price." />
      {busy && <p className="text-sm"><Shimmer>Breaking the brief into tasks…</Shimmer></p>}
      <ActionButton label="Create estimate" working="Estimating" done="Created" icon={<Calculator size={15} />} disabled={!title.trim()}
        onAction={async () => {
          setBusy(true);
          try {
            const e = await post<Estimate>("/estimates", { title, lead_id: lead ? Number(lead) : null, brief, use_ai: useAi });
            onCreated(e);
          } finally { setBusy(false); }
        }} />
    </div>
  );
}

function EstimateView({ initial, onChanged }: { initial: Estimate; onChanged: (e: Estimate | null) => void }) {
  const [e, setE] = useState(initial);
  const [items, setItems] = useState<EstimateItem[]>(initial.items);
  const [chosen, setChosen] = useState<"competitive" | "recommended" | "premium" | "custom">("recommended");
  const [custom, setCustom] = useState("");
  const [weeks, setWeeks] = useState(String(initial.breakdown.weeks));
  const toast = useToast();
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const locked = e.status !== "draft";

  const save = (changes: Partial<Estimate>) => {
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try {
        const next = await patch<Estimate>(`/estimates/${e.id}`, changes);
        setE(next);
        setWeeks(String(next.breakdown.weeks));
        onChanged(next);
      } catch (err) { toast(err instanceof Error ? err.message : "Couldn't save", "error"); }
    }, 450);
  };
  const setItem = (i: number, k: keyof EstimateItem, v: string) => {
    const next = items.map((it, j) => (j === i ? { ...it, [k]: k === "hours" ? Math.max(0, Number(v) || 0) : v } : it));
    setItems(next);
    save({ items: next });
  };
  const price = chosen === "custom" ? Number(custom) || 0 : e.breakdown.tiers[chosen].price;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="title-cut text-xl font-semibold">{e.title}</h2>
          <p className="text-sm text-muted">{e.company ? `For ${e.company}, ` : ""}created {ago(e.created_at)}</p>
        </div>
        <Badge tone={EST_STATUS[e.status].tone}>{EST_STATUS[e.status].label}</Badge>
      </div>
      {e.rationale && <p className="rounded-xl border border-line-soft bg-night/40 px-4 py-3 text-[13px] text-ink-2"><Sparkles size={13} className="mr-1.5 inline text-pilot" />{e.rationale}</p>}

      <section>
        <h3 className="mb-2 font-semibold">Work breakdown</h3>
        <div className="overflow-hidden rounded-xl border border-line-soft">
          <table className="w-full text-sm">
            <thead className="bg-raised/50 text-xs text-muted">
              <tr><th className="px-3 py-2 text-left font-medium">Task</th><th className="w-24 px-3 py-2 text-right font-medium">Hours</th><th className="w-10" /></tr>
            </thead>
            <tbody>
              <AnimatePresence initial={false}>
                {items.map((it, i) => (
                  <motion.tr key={i} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="border-t border-line-soft">
                    <td className="px-2 py-1.5">
                      <input disabled={locked} value={it.name} onChange={(ev) => setItem(i, "name", ev.target.value)} aria-label="Task name"
                        className="w-full rounded-md bg-transparent px-1.5 py-1 text-ink focus:bg-night focus:outline-none" />
                      {it.note && <p className="px-1.5 text-xs text-faint">{it.note}</p>}
                    </td>
                    <td className="px-2 py-1.5">
                      <input disabled={locked} type="number" min={0} step={0.5} value={it.hours} onChange={(ev) => setItem(i, "hours", ev.target.value)} aria-label="Hours"
                        className="tnum w-full rounded-md bg-transparent px-1.5 py-1 text-right text-ink focus:bg-night focus:outline-none" />
                    </td>
                    <td className="pr-2">
                      {!locked && <button aria-label="Remove line" onClick={() => { const next = items.filter((_, j) => j !== i); setItems(next); save({ items: next }); }}
                        className="rounded p-1 text-faint hover:text-stop"><Trash2 size={14} /></button>}
                    </td>
                  </motion.tr>
                ))}
              </AnimatePresence>
            </tbody>
            <tfoot className="border-t border-line text-sm">
              <tr><td className="px-3 py-2 text-muted">Total before buffer</td><td className="tnum px-3 py-2 text-right text-ink">{e.breakdown.base_hours}</td><td /></tr>
            </tfoot>
          </table>
        </div>
        {!locked && <Button size="sm" variant="ghost" className="mt-2" onClick={() => setItems([...items, { name: "New task", hours: 2, note: "" }])}><Plus size={14} />Add a line</Button>}
      </section>

      <section className="grid gap-4 sm:grid-cols-4">
        <Field label="Your hourly rate"><Input disabled={locked} type="number" defaultValue={e.hourly_rate} onChange={(ev) => save({ hourly_rate: Number(ev.target.value) })} /></Field>
        <Field label="Risk" hint="Unknowns raise hours.">
          <Select disabled={locked} defaultValue={e.risk} onChange={(ev) => save({ risk: ev.target.value as Estimate["risk"] })}>
            <option value="low">Low (×1.0)</option><option value="medium">Medium (×1.15)</option><option value="high">High (×1.35)</option>
          </Select>
        </Field>
        <Field label="Contingency %"><Input disabled={locked} type="number" defaultValue={e.contingency_pct} onChange={(ev) => save({ contingency_pct: Number(ev.target.value) })} /></Field>
        <Field label="Expenses" hint="Hosting, licences…"><Input disabled={locked} type="number" defaultValue={e.expenses} onChange={(ev) => save({ expenses: Number(ev.target.value) })} /></Field>
      </section>

      <section>
        <h3 className="font-semibold">Price options</h3>
        <p className="mb-3 text-[13px] text-muted">{e.breakdown.adjusted_hours} hours after risk and contingency, about {e.breakdown.weeks} week{e.breakdown.weeks === 1 ? "" : "s"} at your weekly capacity.</p>
        <div className="grid gap-3 md:grid-cols-3">
          {TIERS.map((t) => {
            const tier = e.breakdown.tiers[t.key];
            const active = chosen === t.key && !locked;
            return (
              <button key={t.key} disabled={locked} onClick={() => setChosen(t.key)} aria-pressed={active}
                className={cx("relative rounded-xl border p-4 text-left transition-colors", active ? "border-signal bg-signal/10" : "border-line-soft bg-night/40 hover:border-line")}>
                <p className="text-sm text-ink-2">{t.label}</p>
                <p className="title-cut mt-1 text-2xl font-semibold text-ink"><NumberPop value={tier.price} format={(n) => money(n)} /></p>
                <p className="mt-2 text-xs leading-snug text-muted">{tier.explain}</p>
              </button>
            );
          })}
        </div>
      </section>

      {e.status === "draft" ? (
        <section className="rounded-xl border border-amber/25 bg-amber/5 p-4">
          <h3 className="font-semibold">Your decision</h3>
          <p className="mb-3 text-[13px] text-muted">DevPilot never sends or agrees a price for you. Pick one of the options or type your own.</p>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Price" className="w-40">
              <Input type="number" value={chosen === "custom" ? custom : price} onChange={(ev) => { setChosen("custom"); setCustom(ev.target.value); }} />
            </Field>
            <Field label="Weeks" className="w-24"><Input type="number" min={1} value={weeks} onChange={(ev) => setWeeks(ev.target.value)} /></Field>
            <ActionButton label="Approve this price" working="Saving" done="Approved" disabled={!price}
              onAction={async () => {
                const next = await post<Estimate>(`/estimates/${e.id}/approve`, { price, weeks: Math.max(1, Number(weeks) || 1) });
                setE(next); onChanged(next); announceChange(); toast(`Approved at ${money(price)}`);
              }} />
          </div>
        </section>
      ) : (
        <section className="rounded-xl border border-line-soft bg-night/40 p-4">
          <p className="text-sm text-ink-2">You approved <span className="font-semibold text-ink">{money(e.approved_price ?? 0)}</span> over {e.approved_weeks} week{e.approved_weeks === 1 ? "" : "s"}.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {e.status === "approved" && <ActionButton size="sm" variant="secondary" label="I sent it to the client" working="Saving" done="Marked"
              onAction={async () => { const r = await post<{ estimate: Estimate }>(`/estimates/${e.id}/status`, { status: "sent" }); setE(r.estimate); onChanged(r.estimate); }} />}
            {["approved", "sent"].includes(e.status) && <>
              <ActionButton size="sm" variant="go" label="Client accepted" working="Creating project" done="Accepted"
                onAction={async () => {
                  const r = await post<{ estimate: Estimate; project_id: number }>(`/estimates/${e.id}/status`, { status: "accepted" });
                  setE(r.estimate); onChanged(r.estimate); confettiBurst(); toast("Project workspace created"); announceChange();
                }} />
              <ActionButton size="sm" variant="ghost" label="Client declined" working="Saving" done="Marked"
                onAction={async () => { const r = await post<{ estimate: Estimate }>(`/estimates/${e.id}/status`, { status: "declined" }); setE(r.estimate); onChanged(r.estimate); }} />
            </>}
            {e.status === "accepted" && <Link href="/projects"><Button size="sm" variant="primary" className="nudge-link">Open project <ArrowRight size={14} /></Button></Link>}
          </div>
        </section>
      )}

      <div className="flex gap-2 border-t border-line-soft pt-4">
        <Button size="sm" variant="ghost" onClick={async () => { const c = await post<Estimate>(`/estimates/${e.id}/duplicate`); onChanged(c); toast("Copy created"); }}><Copy size={14} />Duplicate</Button>
        <Button size="sm" variant="danger" onClick={async () => { if (!confirm("Delete this estimate?")) return; await del(`/estimates/${e.id}`); onChanged(null); announceChange(); }}><Trash2 size={14} />Delete</Button>
      </div>
    </div>
  );
}

export default function PricingPage() {
  const { data, setData, loading, reload } = useData<Estimate[]>("/estimates");
  const [active, setActive] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const newParam = useQueryParam("new");
  const leadParam = useQueryParam("lead");
  const eParam = useQueryParam("e");
  useEffect(() => { if (newParam) { setCreating(true); clearQuery(); } }, [newParam]);
  useEffect(() => { if (eParam) setActive(Number(eParam)); }, [eParam]);
  useEffect(() => { if (active === null && data?.length) setActive(data[0].id); }, [data, active]);
  const current = data?.find((x) => x.id === active);

  return (
    <div>
      <PageHeader title="Pricing" explain="Turn a client's request into hours and a price. DevPilot suggests; you decide every number."
        actions={<Button variant="primary" onClick={() => setCreating(true)}><Plus size={15} />New estimate</Button>} />
      <Reveal ready={!loading} skeleton={<Skeleton className="h-[520px] rounded-2xl" />}>
        {!data?.length ? (
          <Card><Empty icon={<Calculator size={22} />} title="No estimates yet" body="Paste a client's request and DevPilot breaks it into tasks with hours and three price options."
            action={<Button variant="primary" onClick={() => setCreating(true)}>New estimate</Button>} /></Card>
        ) : (
          <div className="grid gap-5 lg:grid-cols-[300px_1fr]">
            <Card className="h-fit overflow-hidden">
              <ul>
                {data.map((x) => (
                  <li key={x.id}>
                    <button onClick={() => setActive(x.id)} className={cx("relative w-full border-b border-line-soft px-4 py-3 text-left last:border-0", active === x.id ? "bg-raised" : "hover:bg-raised/50")}>
                      {active === x.id && <motion.span layoutId="est-active" className="absolute inset-y-0 left-0 w-0.5 bg-signal" />}
                      <span className="block truncate font-medium text-ink">{x.title}</span>
                      <span className="mt-1 flex items-center justify-between gap-2">
                        <Badge tone={EST_STATUS[x.status].tone} className="h-5 text-[11px]">{EST_STATUS[x.status].label}</Badge>
                        <span className="tnum text-xs text-muted">{money(x.approved_price ?? x.breakdown.tiers.recommended.price)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
            <Card className="p-6">
              {current && <EstimateView key={current.id} initial={current} onChanged={(next) => {
                if (!next) { setActive(null); reload(); return; }
                setData((d) => d ? (d.some((x) => x.id === next.id) ? d.map((x) => (x.id === next.id ? next : x)) : [next, ...d]) : [next]);
                setActive(next.id);
              }} />}
            </Card>
          </div>
        )}
      </Reveal>
      <Sheet open={creating} onClose={() => setCreating(false)} title="New estimate">
        <NewEstimate leadId={leadParam} onCreated={(e) => { setCreating(false); setData((d) => [e, ...(d ?? [])]); setActive(e.id); announceChange(); }} />
      </Sheet>
    </div>
  );
}

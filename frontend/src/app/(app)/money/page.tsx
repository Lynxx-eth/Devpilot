"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { Plus, Receipt, Trash2, Wallet } from "lucide-react";
import { ActionButton } from "@/components/motion/controls";
import { NumberPop, Reveal, Skeleton, useDust } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { Badge, Card, CardHead, Empty, Field, Input, PageHeader, Select } from "@/components/ui";
import { del, post, put } from "@/lib/api";
import { longDate, money } from "@/lib/format";
import type { Expense, Invoice, Project } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";

function ExpenseRow({ x, onDeleted }: { x: Expense; onDeleted: () => void }) {
  const dust = useDust<HTMLLIElement>();
  return (
    <motion.li ref={dust.ref} layout className="group flex items-center gap-3 border-t border-line-soft px-5 py-2.5 text-sm first:border-0">
      <span className="w-24 text-muted">{longDate(x.spent_on)}</span>
      <span className="flex-1 truncate text-ink-2">{x.note || x.category}</span>
      <Badge>{x.category}</Badge>
      <span className="tnum w-24 text-right text-ink">{money(x.amount)}</span>
      <button aria-label="Delete expense" onClick={async () => { await dust.run(); await del(`/expenses/${x.id}`); onDeleted(); }}
        className="text-faint opacity-0 hover:text-stop focus:opacity-100 group-hover:opacity-100"><Trash2 size={14} /></button>
    </motion.li>
  );
}

export default function MoneyPage() {
  const inv = useData<Invoice[]>("/invoices");
  const exp = useData<Expense[]>("/expenses");
  const { data: projects } = useData<Project[]>("/projects");
  const toast = useToast();
  const [ni, setNi] = useState({ amount: "", project_id: "", note: "" });
  const [ne, setNe] = useState({ amount: "", category: "software", note: "", spent_on: new Date().toISOString().slice(0, 10) });

  const monthStart = new Date().toISOString().slice(0, 8) + "01";
  const invoices = inv.data ?? [];
  const expenses = exp.data ?? [];
  const paidMonth = invoices.filter((i) => i.status === "paid" && (i.paid_on ?? "") >= monthStart).reduce((s, i) => s + i.amount, 0);
  const outstanding = invoices.filter((i) => i.status === "sent").reduce((s, i) => s + i.amount, 0);
  const spentMonth = expenses.filter((e) => e.spent_on >= monthStart).reduce((s, e) => s + e.amount, 0);

  const setStatus = async (i: Invoice, status: Invoice["status"]) => {
    const next = await put<Invoice>(`/invoices/${i.id}`, { ...i, status, paid_on: status === "paid" ? i.paid_on : null });
    inv.setData((d) => d?.map((x) => (x.id === i.id ? { ...x, ...next } : x)) ?? null);
    if (status === "paid") toast(`${i.number} marked as paid`);
    announceChange();
  };

  const stats = [
    { label: "Paid this month", value: paidMonth, explain: "Invoices marked paid since the 1st", tone: "text-go" },
    { label: "Waiting to be paid", value: outstanding, explain: "Invoices you've sent that aren't paid yet", tone: "text-amber" },
    { label: "Spent this month", value: spentMonth, explain: "Business expenses since the 1st", tone: "text-ink" },
    { label: "Kept this month", value: paidMonth - spentMonth, explain: "Paid minus spent", tone: paidMonth - spentMonth >= 0 ? "text-go" : "text-stop" },
  ];

  return (
    <div>
      <PageHeader title="Money" explain="What you've invoiced, what's been paid and what the business has spent. DevPilot only records it; it never moves money." />
      <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        {stats.map((s) => (
          <Card key={s.label} className="p-5">
            <p className="text-sm text-ink-2">{s.label}</p>
            <p className={`title-cut mt-2 text-[28px] font-semibold ${s.tone}`}>{inv.data && exp.data ? <NumberPop value={s.value} format={(n) => money(n)} /> : <Skeleton className="h-8 w-24" />}</p>
            <p className="mt-2 text-xs text-muted">{s.explain}</p>
          </Card>
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title="Invoices" explain="Move each one along as it happens: draft, sent, paid." />
          <Reveal ready={!inv.loading} skeleton={<div className="p-5"><Skeleton className="h-32" /></div>}>
            {invoices.length === 0 ? (
              <Empty icon={<Receipt size={22} />} title="No invoices yet" body="Record an invoice below, or from a project." />
            ) : (
              <ul>
                <AnimatePresence initial={false}>
                  {invoices.map((i) => (
                    <motion.li key={i.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex items-center gap-3 border-t border-line-soft px-5 py-2.5 text-sm first:border-0">
                      <span className="min-w-0 flex-1">
                        <span className="block text-ink">{i.number}</span>
                        <span className="block truncate text-xs text-muted">{i.project || i.note || "No project"}{i.paid_on ? `, paid ${longDate(i.paid_on)}` : ""}</span>
                      </span>
                      <span className="tnum text-ink">{money(i.amount)}</span>
                      <Select aria-label={`Status of ${i.number}`} value={i.status} onChange={(e) => setStatus(i, e.target.value as Invoice["status"])} className="h-8 w-24 text-xs">
                        <option value="draft">Draft</option><option value="sent">Sent</option><option value="paid">Paid</option>
                      </Select>
                    </motion.li>
                  ))}
                </AnimatePresence>
              </ul>
            )}
          </Reveal>
          <div className="flex flex-wrap items-end gap-2 border-t border-line-soft p-5">
            <Field label="Amount" className="w-28"><Input type="number" value={ni.amount} onChange={(e) => setNi({ ...ni, amount: e.target.value })} /></Field>
            <Field label="Project" className="w-40">
              <Select value={ni.project_id} onChange={(e) => setNi({ ...ni, project_id: e.target.value })}>
                <option value="">None</option>{projects?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Note" className="min-w-32 flex-1"><Input value={ni.note} onChange={(e) => setNi({ ...ni, note: e.target.value })} /></Field>
            <ActionButton label="Add" working="Adding" done="Added" icon={<Plus size={15} />} disabled={!Number(ni.amount)}
              onAction={async () => {
                await post("/invoices", { amount: Number(ni.amount), project_id: ni.project_id ? Number(ni.project_id) : null, note: ni.note });
                setNi({ amount: "", project_id: "", note: "" });
                inv.reload();
              }} />
          </div>
        </Card>

        <Card>
          <CardHead title="Expenses" explain="Software, hosting, AI usage and anything else the business pays for." />
          <Reveal ready={!exp.loading} skeleton={<div className="p-5"><Skeleton className="h-32" /></div>}>
            {expenses.length === 0 ? (
              <Empty icon={<Wallet size={22} />} title="No expenses recorded" body="Add costs below so profit figures stay honest." />
            ) : (
              <ul><AnimatePresence>{expenses.map((x) => <ExpenseRow key={x.id} x={x} onDeleted={() => exp.setData((d) => d?.filter((y) => y.id !== x.id) ?? null)} />)}</AnimatePresence></ul>
            )}
          </Reveal>
          <div className="flex flex-wrap items-end gap-2 border-t border-line-soft p-5">
            <Field label="Date" className="w-36"><Input type="date" value={ne.spent_on} onChange={(e) => setNe({ ...ne, spent_on: e.target.value })} /></Field>
            <Field label="Amount" className="w-24"><Input type="number" value={ne.amount} onChange={(e) => setNe({ ...ne, amount: e.target.value })} /></Field>
            <Field label="Category" className="w-32">
              <Select value={ne.category} onChange={(e) => setNe({ ...ne, category: e.target.value })}>
                {["software", "hosting", "ai", "hardware", "marketing", "education", "other"].map((c) => <option key={c}>{c}</option>)}
              </Select>
            </Field>
            <Field label="Note" className="min-w-28 flex-1"><Input value={ne.note} onChange={(e) => setNe({ ...ne, note: e.target.value })} /></Field>
            <ActionButton label="Add" working="Adding" done="Added" icon={<Plus size={15} />} disabled={!Number(ne.amount)}
              onAction={async () => {
                await post("/expenses", { ...ne, amount: Number(ne.amount) });
                setNe({ ...ne, amount: "", note: "" });
                exp.reload();
              }} />
          </div>
        </Card>
      </div>
    </div>
  );
}

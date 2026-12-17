"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { Briefcase, Check, Plus, Receipt, Trash2, X } from "lucide-react";
import { ActionButton, Button, MorphSelect } from "@/components/motion/controls";
import { CheckBox, NumberPop, Reveal, Skeleton, confettiBurst, useDust } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { Badge, Card, Empty, Field, Input, PageHeader, Select, Sheet, type Tone } from "@/components/ui";
import { del, patch, post } from "@/lib/api";
import { cx, longDate, money } from "@/lib/format";
import type { ChangeRequest, Lead, Project, Task } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";
import { clearQuery, useQueryParam } from "@/lib/use-query";

const P_STATUS: Record<Project["status"], { label: string; tone: Tone; hint: string }> = {
  planning: { label: "Planning", tone: "muted", hint: "Scope being confirmed" },
  active: { label: "In progress", tone: "signal", hint: "Building" },
  review: { label: "In review", tone: "amber", hint: "Client testing or final checks" },
  done: { label: "Delivered", tone: "go", hint: "Handed over" },
  paused: { label: "Paused", tone: "muted", hint: "On hold" },
};
const PHASES = [
  { key: "requirements", label: "Requirements", explain: "Agree exactly what's being built.", dot: "bg-[#338ced]" },
  { key: "build", label: "Build plan", explain: "The work itself.", dot: "bg-[#e76624]" },
  { key: "quality", label: "Quality and launch", explain: "Checks before handover.", dot: "bg-[#00a888]" },
] as const;

function TaskRow({ t, onChange, onDelete }: { t: Task; onChange: (t: Task) => void; onDelete: () => void }) {
  const dust = useDust<HTMLLIElement>();
  return (
    <motion.li layout ref={dust.ref} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}
      className="group flex items-start gap-2 rounded-lg border border-line-soft bg-raised/60 px-3 py-2.5">
      <CheckBox checked={t.done} label={t.title} className="flex-1 items-start"
        onChange={async (v) => onChange(await patch<Task>(`/tasks/${t.id}`, { done: v }))} />
      <button aria-label={`Delete ${t.title}`} onClick={async () => { await dust.run(); await del(`/tasks/${t.id}`); onDelete(); }}
        className="rounded p-0.5 text-faint opacity-0 transition-opacity hover:text-stop focus:opacity-100 group-hover:opacity-100"><Trash2 size={13} /></button>
    </motion.li>
  );
}

const CR_STATUS: Record<ChangeRequest["status"], { label: string; tone: Tone }> = {
  proposed: { label: "Needs your decision", tone: "amber" },
  approved: { label: "Approved", tone: "go" },
  rejected: { label: "Declined", tone: "muted" },
};

function ChangeRow({ c, onDecided }: { c: ChangeRequest; onDecided: () => void }) {
  const [price, setPrice] = useState(String(c.price));
  const [days, setDays] = useState(String(c.extra_days));
  const decide = (decision: "approve" | "reject") =>
    post(`/changes/${c.id}/decide`, decision === "approve"
      ? { decision, price: Number(price) || 0, extra_days: Number(days) || 0 } : { decision }).then(onDecided);
  return (
    <li className="rounded-lg border border-line-soft bg-raised/60 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-ink">{c.title}</span>
        <Badge tone={CR_STATUS[c.status].tone}>{CR_STATUS[c.status].label}</Badge>
      </div>
      {c.description && <p className="mt-1 text-sm text-muted">{c.description}</p>}
      {c.status === "proposed" ? (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <Field label={`Price (suggested from ${c.hours} h)`} className="w-44">
            <Input type="number" value={price} onChange={(e) => setPrice(e.target.value)} />
          </Field>
          <Field label="Extra days" className="w-28"><Input type="number" value={days} onChange={(e) => setDays(e.target.value)} /></Field>
          <ActionButton label="Approve" working="Approving" done="Approved" icon={<Check size={15} />} onAction={() => decide("approve")} />
          <Button size="sm" variant="ghost" onClick={() => decide("reject")}><X size={14} />Decline</Button>
        </div>
      ) : (
        <p className="tnum mt-1 text-xs text-muted">
          {c.status === "approved" ? `${money(c.price)} added to the budget${c.extra_days ? `, deadline moved ${c.extra_days} days` : ""}.` : "No change to budget or deadline."}
        </p>
      )}
    </li>
  );
}

function ChangeRequests({ p, reload }: { p: Project; reload: () => void }) {
  const [f, setF] = useState({ title: "", description: "", hours: "" });
  const changes = p.changes ?? [];
  return (
    <Card className="p-5">
      <h3 className="font-semibold">Change requests</h3>
      <p className="mt-1 text-sm text-muted">
        Extra work the client asks for after the project starts. DevPilot suggests hours and a price from your rate;
        nothing changes the budget, deadline or tasks until you approve it.
      </p>
      <ul className="mt-3 space-y-2">
        {changes.length === 0 && <li className="text-sm text-muted">No change requests.</li>}
        {changes.map((c) => <ChangeRow key={c.id} c={c} onDecided={reload} />)}
      </ul>
      <div className="mt-4 grid gap-2 sm:grid-cols-[1fr_1fr_7rem_auto] sm:items-end">
        <Field label="What they asked for"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Add Stripe payments" /></Field>
        <Field label="Details (optional)"><Input value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Field label="Hours"><Input type="number" value={f.hours} onChange={(e) => setF({ ...f, hours: e.target.value })} placeholder="Auto" /></Field>
        <ActionButton label="Log request" working="Logging" done="Logged" icon={<Plus size={15} />} disabled={!f.title.trim()}
          onAction={async () => {
            await post(`/projects/${p.id}/changes`, { title: f.title, description: f.description, hours: f.hours ? Number(f.hours) : null });
            setF({ title: "", description: "", hours: "" });
            reload();
          }} />
      </div>
    </Card>
  );
}

function ProjectView({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { data: p, setData, loading, reload } = useData<Project>(`/projects/${id}`);
  const [adding, setAdding] = useState<string | null>(null);
  const [newTask, setNewTask] = useState("");
  const [invAmount, setInvAmount] = useState("");
  const toast = useToast();
  if (loading || !p) return <div className="grid gap-4 md:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-64" />)}</div>;
  const tasks = p.tasks ?? [];
  const done = tasks.filter((t) => t.done).length;
  const progress = tasks.length ? done / tasks.length : 0;
  const update = (t: Task) => {
    const next = { ...p, tasks: tasks.map((x) => (x.id === t.id ? t : x)) };
    setData(next);
    if (next.tasks!.every((x) => x.done) && next.tasks!.length) { confettiBurst(); toast("Every task is done. Time for handover"); }
    onChanged();
  };
  const paid = (p.invoices ?? []).filter((i) => i.status === "paid").reduce((s, i) => s + i.amount, 0);

  return (
    <div className="space-y-6">
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="title-cut text-xl font-semibold">{p.name}</h2>
            <p className="text-sm text-muted">{p.company ? `For ${p.company}. ` : ""}{p.start_date ? `${longDate(p.start_date)} to ${longDate(p.due_date)}` : "No dates set"}</p>
          </div>
          <div className="w-44">
            <MorphSelect label="Project status" value={p.status}
              onChange={async (v) => { setData({ ...p, ...(await patch<Project>(`/projects/${id}`, { status: v })) }); onChanged(); }}
              options={Object.entries(P_STATUS).map(([k, s]) => ({ value: k as Project["status"], label: s.label, hint: s.hint }))} />
          </div>
        </div>
        <div className="mt-5 grid gap-4 sm:grid-cols-3">
          <div>
            <p className="text-xs text-muted">Progress</p>
            <p className="tnum text-lg font-semibold">{done} of {tasks.length} tasks</p>
            <div className="mt-2 h-1.5 rounded-full bg-line"><motion.div className="h-full rounded-full bg-go" animate={{ width: `${progress * 100}%` }} transition={{ type: "spring", stiffness: 120, damping: 20 }} /></div>
          </div>
          <div><p className="text-xs text-muted">Agreed budget</p><p className="tnum text-lg font-semibold"><NumberPop value={p.budget} format={(n) => money(n)} /></p></div>
          <div><p className="text-xs text-muted">Paid so far</p><p className="tnum text-lg font-semibold text-go"><NumberPop value={paid} format={(n) => money(n)} /></p></div>
        </div>
      </Card>

      <div className="grid gap-4 md:grid-cols-3">
        {PHASES.map((ph) => {
          const list = tasks.filter((t) => t.phase === ph.key);
          return (
            <Card key={ph.key} className="p-4">
              <div className="mb-3 flex items-center gap-2">
                <span className={cx("size-2 rounded-full", ph.dot)} />
                <h3 className="font-semibold">{ph.label}</h3>
                <span className="tnum ml-auto text-xs text-muted">{list.filter((t) => t.done).length}/{list.length}</span>
              </div>
              <p className="mb-3 text-xs text-muted">{ph.explain}</p>
              <ul className="space-y-2">
                <AnimatePresence initial={false}>
                  {list.map((t) => (
                    <TaskRow key={t.id} t={t} onChange={update} onDelete={() => setData({ ...p, tasks: tasks.filter((x) => x.id !== t.id) })} />
                  ))}
                </AnimatePresence>
              </ul>
              {adding === ph.key ? (
                <form className="mt-2 flex gap-2" onSubmit={async (e) => {
                  e.preventDefault();
                  if (!newTask.trim()) return;
                  const t = await post<Task>(`/projects/${id}/tasks`, { title: newTask, phase: ph.key });
                  setData({ ...p, tasks: [...tasks, t] });
                  setNewTask("");
                }}>
                  <Input autoFocus value={newTask} onChange={(e) => setNewTask(e.target.value)} placeholder="Task" className="h-9"
                    onBlur={() => !newTask && setAdding(null)} />
                </form>
              ) : (
                <Button size="sm" variant="ghost" className="mt-2" onClick={() => { setAdding(ph.key); setNewTask(""); }}><Plus size={14} />Add task</Button>
              )}
            </Card>
          );
        })}
      </div>

      <ChangeRequests p={p} reload={() => { reload(); onChanged(); }} />

      <Card className="p-5">
        <h3 className="font-semibold">Invoices for this project</h3>
        <ul className="mt-3 space-y-1.5 text-sm">
          {(p.invoices ?? []).length === 0 && <li className="text-muted">None yet.</li>}
          {p.invoices?.map((i) => (
            <li key={i.id} className="flex items-center justify-between gap-3">
              <span className="text-ink-2">{i.number}</span>
              <span className="tnum text-ink">{money(i.amount)}</span>
              <Badge tone={i.status === "paid" ? "go" : i.status === "sent" ? "sent" : "muted"}>{i.status}</Badge>
            </li>
          ))}
        </ul>
        <div className="mt-4 flex items-end gap-2">
          <Field label="Amount" className="w-40"><Input type="number" value={invAmount} onChange={(e) => setInvAmount(e.target.value)} /></Field>
          <ActionButton label="Create invoice" working="Creating" done="Created" icon={<Receipt size={15} />} disabled={!Number(invAmount)}
            onAction={async () => {
              const inv = await post<NonNullable<Project["invoices"]>[number]>("/invoices", { project_id: id, amount: Number(invAmount), status: "draft" });
              setData({ ...p, invoices: [...(p.invoices ?? []), inv] });
              setInvAmount("");
            }} />
        </div>
        <p className="mt-2 text-xs text-faint">Track it on the Money page. DevPilot records invoices; it doesn&apos;t send them or take payment.</p>
      </Card>

      <Button size="sm" variant="danger" onClick={async () => { if (!confirm(`Delete ${p.name} and its tasks?`)) return; await del(`/projects/${id}`); onChanged(); }}>
        <Trash2 size={14} />Delete project
      </Button>
    </div>
  );
}

function NewProject({ onCreated }: { onCreated: (p: Project) => void }) {
  const { data } = useData<{ leads: Lead[] }>("/leads?status=&q=");
  const [f, setF] = useState({ name: "", lead_id: "", budget: "", start_date: "", due_date: "" });
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">Projects normally start when a client accepts a quote in Pricing. Use this for work agreed some other way.</p>
      <Field label="Project name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} autoFocus /></Field>
      <Field label="Client">
        <Select value={f.lead_id} onChange={(e) => setF({ ...f, lead_id: e.target.value })}>
          <option value="">None</option>
          {data?.leads.map((l) => <option key={l.id} value={l.id}>{l.company}</option>)}
        </Select>
      </Field>
      <div className="grid grid-cols-3 gap-3">
        <Field label="Budget"><Input type="number" value={f.budget} onChange={(e) => setF({ ...f, budget: e.target.value })} /></Field>
        <Field label="Start"><Input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <Field label="Due"><Input type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></Field>
      </div>
      <ActionButton label="Create project" working="Creating" done="Created" disabled={!f.name.trim()}
        onAction={async () => onCreated(await post<Project>("/projects", {
          name: f.name, lead_id: f.lead_id ? Number(f.lead_id) : null, budget: Number(f.budget) || 0,
          start_date: f.start_date || null, due_date: f.due_date || null,
        }))} />
    </div>
  );
}

export default function ProjectsPage() {
  const { data, loading, reload } = useData<Project[]>("/projects", { listen: true });
  const [active, setActive] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const newParam = useQueryParam("new");
  const pParam = useQueryParam("p");
  useEffect(() => { if (newParam) { setCreating(true); clearQuery(); } }, [newParam]);
  useEffect(() => { if (pParam) setActive(Number(pParam)); }, [pParam]);
  useEffect(() => {
    if (data && (active === null || !data.some((p) => p.id === active))) setActive(data[0]?.id ?? null);
  }, [data, active]);

  return (
    <div>
      <PageHeader title="Projects" explain="Delivery for work you've won: what to confirm, what to build and what to check before launch."
        actions={<Button variant="primary" onClick={() => setCreating(true)}><Plus size={15} />New project</Button>} />
      <Reveal ready={!loading} skeleton={<Skeleton className="h-96 rounded-2xl" />}>
        {!data?.length ? (
          <Card><Empty icon={<Briefcase size={22} />} title="No projects yet"
            body="When a client accepts a quote, DevPilot creates the project with tasks from the estimate." action={<Button onClick={() => setCreating(true)}>Start one manually</Button>} /></Card>
        ) : (
          <>
            <div className="mb-5 flex gap-2 overflow-x-auto pb-1">
              {data.map((p) => (
                <button key={p.id} onClick={() => setActive(p.id)}
                  className={cx("relative min-w-52 rounded-xl border px-4 py-3 text-left", active === p.id ? "border-signal/50 bg-signal/10" : "border-line-soft bg-panel hover:border-line")}>
                  <span className="block truncate font-medium text-ink">{p.name}</span>
                  <span className="mt-1 flex items-center justify-between gap-2 text-xs">
                    <Badge tone={P_STATUS[p.status].tone} className="h-5 text-[11px]">{P_STATUS[p.status].label}</Badge>
                    <span className="tnum text-muted">{p.tasks_done}/{p.tasks_total}</span>
                  </span>
                </button>
              ))}
            </div>
            {active !== null && <ProjectView key={active} id={active} onChanged={() => { reload(); announceChange(); }} />}
          </>
        )}
      </Reveal>
      <Sheet open={creating} onClose={() => setCreating(false)} title="New project">
        <NewProject onCreated={(p) => { setCreating(false); reload(); setActive(p.id); announceChange(); }} />
      </Sheet>
    </div>
  );
}

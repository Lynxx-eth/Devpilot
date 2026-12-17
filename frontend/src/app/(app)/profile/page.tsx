"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { BadgeCheck, ExternalLink, FolderKanban, Pencil, Plus, Trash2 } from "lucide-react";
import { ActionButton, Button } from "@/components/motion/controls";
import { CheckBox, Skeleton, useDust } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { Badge, Card, CardHead, Empty, Field, Input, PageHeader, Sheet, Textarea } from "@/components/ui";
import { del, post, put } from "@/lib/api";
import { money } from "@/lib/format";
import type { PortfolioEntry, Profile, Service } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";

function ProfileForm() {
  const { data } = useData<Profile>("/profile");
  const [p, setP] = useState<Profile | null>(null);
  const [skills, setSkills] = useState("");
  useEffect(() => { if (data) { setP(data); setSkills(data.skills.join(", ")); } }, [data]);
  if (!p) return <Skeleton className="h-96" />;
  const set = (k: keyof Profile) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setP({ ...p, [k]: e.target.type === "number" ? Number(e.target.value) : e.target.value });
  return (
    <div className="space-y-4 px-5 pb-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name"><Input value={p.name} onChange={set("name")} /></Field>
        <Field label="Email"><Input type="email" value={p.email} onChange={set("email")} /></Field>
      </div>
      <Field label="Headline" hint="One line that says what you do. Used to introduce you in first emails.">
        <Input value={p.headline} onChange={set("headline")} placeholder="Full-stack developer building web apps for small businesses" />
      </Field>
      <Field label="About you" hint="A few sentences of background. DevPilot only uses what you write here.">
        <Textarea value={p.bio} onChange={set("bio")} />
      </Field>
      <Field label="Skills" hint="Separate with commas.">
        <Input value={skills} onChange={(e) => setSkills(e.target.value)} placeholder="Next.js, FastAPI, PostgreSQL, Stripe" />
      </Field>
      <Field label="How you write" hint="DevPilot matches this tone in drafts.">
        <Textarea value={p.writing_style} onChange={set("writing_style")} className="min-h-20" />
      </Field>
      <div className="grid gap-4 sm:grid-cols-4">
        <Field label="Hourly rate"><Input type="number" value={p.hourly_rate} onChange={set("hourly_rate")} /></Field>
        <Field label="Currency"><Input value={p.currency} onChange={set("currency")} maxLength={3} /></Field>
        <Field label="Hours per week" hint="For delivery estimates."><Input type="number" value={p.weekly_capacity_hours} onChange={set("weekly_capacity_hours")} /></Field>
        <Field label="Time zone"><Input value={p.timezone} onChange={set("timezone")} /></Field>
      </div>
      <Field label="Availability"><Input value={p.availability} onChange={set("availability")} /></Field>
      <ActionButton label="Save profile" working="Saving" done="Saved"
        onAction={async () => { await put("/profile", { ...p, currency: p.currency.toUpperCase(), skills: skills.split(",").map((s) => s.trim()).filter(Boolean) }); announceChange(); }} />
    </div>
  );
}

function Services() {
  const { data, setData } = useData<Service[]>("/services");
  const [f, setF] = useState({ name: "", description: "", price_from: "", price_to: "", typical_hours: "" });
  return (
    <div className="px-5 pb-5">
      <ul className="mb-4 space-y-2">
        <AnimatePresence initial={false}>
          {data?.map((s) => (
            <motion.li key={s.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, x: 20 }}
              className="flex items-start gap-3 rounded-xl border border-line-soft bg-night/40 px-4 py-3">
              <div className="flex-1">
                <p className="font-medium text-ink">{s.name}</p>
                {s.description && <p className="text-sm text-muted">{s.description}</p>}
              </div>
              <p className="tnum text-sm text-ink-2">{s.price_from || s.price_to ? `${money(s.price_from)} to ${money(s.price_to)}` : "No range"}</p>
              <button aria-label={`Delete ${s.name}`} onClick={async () => { await del(`/services/${s.id}`); setData((d) => d?.filter((x) => x.id !== s.id) ?? null); announceChange(); }}
                className="text-faint hover:text-stop"><Trash2 size={14} /></button>
            </motion.li>
          ))}
        </AnimatePresence>
        {data?.length === 0 && <p className="text-sm text-muted">No services yet. Add what you sell, with a typical price range.</p>}
      </ul>
      <div className="grid gap-3 sm:grid-cols-[1.4fr_1fr_1fr_auto] sm:items-end">
        <Field label="Service"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Custom web app" /></Field>
        <Field label="From"><Input type="number" value={f.price_from} onChange={(e) => setF({ ...f, price_from: e.target.value })} /></Field>
        <Field label="To"><Input type="number" value={f.price_to} onChange={(e) => setF({ ...f, price_to: e.target.value })} /></Field>
        <ActionButton label="Add" working="Adding" done="Added" icon={<Plus size={15} />} disabled={!f.name.trim()}
          onAction={async () => {
            const s = await post<Service>("/services", { name: f.name, description: f.description, price_from: Number(f.price_from) || 0, price_to: Number(f.price_to) || 0, typical_hours: Number(f.typical_hours) || 0 });
            setData((d) => [...(d ?? []), s]);
            setF({ name: "", description: "", price_from: "", price_to: "", typical_hours: "" });
            announceChange();
          }} />
      </div>
    </div>
  );
}

const BLANK: Omit<PortfolioEntry, "id"> = { title: "", summary: "", contribution: "", technologies: [], industry: "", url: "", image_url: "", verified: false };

function PortfolioForm({ entry, onSaved }: { entry: Partial<PortfolioEntry>; onSaved: (p: PortfolioEntry) => void }) {
  const [f, setF] = useState({ ...BLANK, ...entry });
  const [tech, setTech] = useState((entry.technologies ?? []).join(", "));
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="space-y-4">
      <Field label="Project title"><Input value={f.title} onChange={set("title")} autoFocus /></Field>
      <Field label="What it is" hint="One or two sentences a client would understand."><Textarea value={f.summary} onChange={set("summary")} /></Field>
      <Field label="What you personally did" hint="Be specific and truthful. DevPilot quotes this, so it must be accurate.">
        <Textarea value={f.contribution} onChange={set("contribution")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Industry" hint="Matching industries raise a lead's score."><Input value={f.industry} onChange={set("industry")} /></Field>
        <Field label="Technologies"><Input value={tech} onChange={(e) => setTech(e.target.value)} placeholder="Next.js, Stripe" /></Field>
      </div>
      <Field label="Link"><Input value={f.url} onChange={set("url")} placeholder="https://" /></Field>
      <Field label="Screenshot URL"><Input value={f.image_url} onChange={set("image_url")} placeholder="https://" /></Field>
      <div className="rounded-xl border border-line-soft bg-night/40 p-4">
        <CheckBox checked={f.verified} onChange={(v) => setF({ ...f, verified: v })} label="I confirm this is accurate and I'm allowed to share it" />
        <p className="mt-2 pl-7 text-xs text-muted">Only confirmed entries appear in emails and replies.</p>
      </div>
      <ActionButton label="Save project" working="Saving" done="Saved" disabled={!f.title.trim()}
        onAction={async () => {
          const body = { ...f, technologies: tech.split(",").map((t) => t.trim()).filter(Boolean) };
          const saved = entry.id ? await put<PortfolioEntry>(`/portfolio/${entry.id}`, body) : await post<PortfolioEntry>("/portfolio", body);
          onSaved(saved);
        }} />
    </div>
  );
}

function PortfolioCard({ p, onEdit, onDeleted }: { p: PortfolioEntry; onEdit: () => void; onDeleted: () => void }) {
  const dust = useDust();
  return (
    <div ref={dust.ref} className="flex flex-col rounded-xl border border-line-soft bg-night/40 p-4">
      {p.image_url && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={p.image_url} alt="" className="mb-3 aspect-video w-full rounded-lg border border-line-soft object-cover" />
      )}
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium text-ink">{p.title}</p>
        {p.verified ? <Badge tone="go"><BadgeCheck size={12} />Confirmed</Badge> : <Badge tone="amber">Not confirmed</Badge>}
      </div>
      {p.summary && <p className="mt-1 line-clamp-3 text-sm text-muted">{p.summary}</p>}
      {p.technologies.length > 0 && <p className="mt-2 text-xs text-faint">{p.technologies.join(", ")}</p>}
      <div className="mt-auto flex items-center gap-1 pt-3">
        {p.url && <a href={p.url} target="_blank" rel="noreferrer noopener" className="mr-auto flex items-center gap-1 text-xs text-[#8fb0ff] hover:underline">Open <ExternalLink size={11} /></a>}
        <Button size="sm" variant="ghost" className="ml-auto" onClick={onEdit}><Pencil size={13} />Edit</Button>
        <Button size="sm" variant="ghost" aria-label="Delete" onClick={async () => { if (!confirm(`Delete ${p.title}?`)) return; await dust.run(); await del(`/portfolio/${p.id}`); onDeleted(); }}><Trash2 size={13} /></Button>
      </div>
    </div>
  );
}

export default function ProfilePage() {
  const { data: portfolio, setData, loading } = useData<PortfolioEntry[]>("/portfolio");
  const [editing, setEditing] = useState<Partial<PortfolioEntry> | null>(null);
  const toast = useToast();
  return (
    <div>
      <PageHeader title="Profile & portfolio" explain="The facts DevPilot is allowed to use about you. It never invents experience, clients or results." />
      <div className="grid gap-5 xl:grid-cols-[1.1fr_1fr]">
        <Card><CardHead title="About you" explain="Used to introduce you and to price work." /><ProfileForm /></Card>
        <div className="space-y-5">
          <Card id="services"><CardHead title="Services you sell" explain="With rough price ranges, for your own reference when pricing." /><Services /></Card>
          <Card id="portfolio">
            <CardHead title="Portfolio" explain="Projects DevPilot may mention. Your public portfolio site stays separate."
              action={<Button size="sm" variant="primary" onClick={() => setEditing({})}><Plus size={14} />Add</Button>} />
            <div className="px-5 pb-5">
              {loading ? <Skeleton className="h-40" /> : !portfolio?.length ? (
                <Empty icon={<FolderKanban size={22} />} title="No projects yet" body="Add work you've done. Emails can point to confirmed projects as proof."
                  action={<Button variant="primary" onClick={() => setEditing({})}>Add a project</Button>} />
              ) : (
                <div className="grid gap-3 sm:grid-cols-2">
                  {portfolio.map((p) => <PortfolioCard key={p.id} p={p} onEdit={() => setEditing(p)}
                    onDeleted={() => { setData((d) => d?.filter((x) => x.id !== p.id) ?? null); announceChange(); }} />)}
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>
      <Sheet open={editing !== null} onClose={() => setEditing(null)} title={editing?.id ? "Edit project" : "Add a portfolio project"}>
        {editing && <PortfolioForm entry={editing} onSaved={(p) => {
          setData((d) => (d?.some((x) => x.id === p.id) ? d.map((x) => (x.id === p.id ? p : x)) : [p, ...(d ?? [])]));
          setEditing(null); toast("Portfolio saved"); announceChange();
        }} />}
      </Sheet>
    </div>
  );
}

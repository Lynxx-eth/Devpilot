"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  AtSign, Copy, ExternalLink, FileUp, Globe, Mail, MapPin, PenLine, Phone, Radar, Trash2, Trophy, UserPlus, Users,
} from "lucide-react";
import { ActionButton, Button, MorphSelect, SearchInput } from "@/components/motion/controls";
import { Reveal, Shimmer, Skeleton, confettiBurst, useDust } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { Badge, Card, Empty, Field, Input, LEAD_STATUS, PageHeader, ScoreMeter, Select, Sheet, Textarea } from "@/components/ui";
import { ApiError, api, del, get, patch, post } from "@/lib/api";
import { ago, cx, longDate } from "@/lib/format";
import type { Lead, LeadStatus } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";
import { clearQuery, useQueryParam } from "@/lib/use-query";

const FILTERS: (LeadStatus | "")[] = ["", "new", "researched", "qualified", "contacted", "replied", "won", "lost", "opted_out"];

function AddLead({ onSaved }: { onSaved: (l: Lead) => void }) {
  const [f, setF] = useState({ company: "", contact_name: "", email: "", website: "", phone: "", country: "", industry: "", kind: "client", notes: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form className="space-y-4" onSubmit={(e) => e.preventDefault()}>
      <Field label="Company"><Input value={f.company} onChange={set("company")} required autoFocus /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Contact name"><Input value={f.contact_name} onChange={set("contact_name")} /></Field>
        <Field label="Email" hint="Found automatically if it's on their site."><Input type="email" value={f.email} onChange={set("email")} /></Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Website" hint="Leave empty if they don't have one."><Input value={f.website} onChange={set("website")} placeholder="example.com" /></Field>
        <Field label="Phone" hint="With country code, e.g. +234…"><Input type="tel" value={f.phone} onChange={set("phone")} /></Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Country"><Input value={f.country} onChange={set("country")} /></Field>
        <Field label="Industry"><Input value={f.industry} onChange={set("industry")} /></Field>
        <Field label="Type">
          <Select value={f.kind} onChange={set("kind")}><option value="client">Direct client</option><option value="agency">Agency partner</option></Select>
        </Field>
      </div>
      <Field label="Notes"><Textarea value={f.notes} onChange={set("notes")} placeholder="Where you found them, who referred you…" /></Field>
      <ActionButton label="Add lead" working="Adding" done="Added" icon={<UserPlus size={15} />}
        onAction={async () => {
          if (!f.company.trim()) throw new Error("Company is required");
          const l = await post<Lead>("/leads", { ...f, source: "manual" });
          onSaved(l);
        }} />
    </form>
  );
}

function ImportCsv({ onDone }: { onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<{ added: number; skipped_count: number; errors: string[] } | null>(null);
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        Use a spreadsheet saved as CSV. DevPilot recognises columns named Company, Contact, Email, Website, Country, Industry,
        Type and Notes. Rows that match an existing email or website are skipped.
      </p>
      <label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border border-dashed border-line bg-night/40 px-6 py-10 text-center hover:border-faint">
        <FileUp className="text-muted" />
        <span className="text-sm text-ink">{file ? file.name : "Choose a CSV file"}</span>
        <input type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); }} />
      </label>
      <ActionButton label="Import leads" working="Importing" done="Imported" disabled={!file}
        onAction={async () => {
          const fd = new FormData();
          fd.append("file", file!);
          const r = await api<{ added: number; skipped_count: number; errors: string[] }>("/leads/import", { method: "POST", body: fd });
          setResult(r);
          onDone();
        }} />
      {result && (
        <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="rounded-xl border border-line-soft bg-raised p-4 text-sm">
          <p className="text-ink">Added {result.added} lead{result.added === 1 ? "" : "s"}. Skipped {result.skipped_count} duplicate{result.skipped_count === 1 ? "" : "s"}.</p>
          {result.errors.map((e) => <p key={e} className="mt-1 text-amber">{e}</p>)}
        </motion.div>
      )}
    </div>
  );
}

const SOCIAL_LABEL: Record<string, string> = { x: "X", telegram: "Telegram", discord: "Discord", facebook: "Facebook", instagram: "Instagram" };
const SOURCE_LABEL: Record<string, string> = {
  manual: "manual entry", csv: "a CSV", url: "a pasted list", defillama: "DefiLlama (new crypto project)",
  hn_hiring: "Hacker News Who is hiring", show_hn: "a Show HN launch", maps: "a map search",
  dexscreener: "DEX Screener (new token)", job_boards: "a job board",
};
const SOURCE_FILTERS: [string, string][] = [
  ["", "All sources"], ["job_boards", "Job posts"], ["dexscreener", "Tokens and meme coins"], ["defillama", "Crypto projects"],
  ["maps", "Local businesses"], ["hn_hiring", "Hacker News hiring"], ["show_hn", "Show HN launches"], ["url", "Pasted websites"],
  ["manual", "Added by hand"], ["csv", "CSV imports"],
];

type Channel = "dm" | "text" | "call" | "apply";
const CHANNELS: { key: Channel; label: string; button: string }[] = [
  { key: "apply", label: "Job application", button: "Write my application" },
  { key: "call", label: "Call script", button: "Write a call script" },
  { key: "text", label: "WhatsApp / text", button: "Write a text message" },
  { key: "dm", label: "Social DM", button: "Write a DM" },
];

const money = (n: number) => `$${Math.round(n).toLocaleString()}`;

/** Job post or token facts, with links back to where they were found (job boards ask for that). */
function DetailsCard({ details: d }: { details: NonNullable<Lead["details"]> }) {
  if (d.type === "job") {
    return (
      <section className="rounded-xl border border-line-soft bg-raised/50 p-4">
        <p className="text-xs text-muted">Job post on {d.board}{d.posted ? `, ${d.posted}` : ""}</p>
        <h3 className="mt-0.5 font-semibold">{d.title}</h3>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {d.contract && <Badge tone="go">Contract / freelance</Badge>}
          {d.web3 && <Badge tone="sent">Web3</Badge>}
          {d.job_type && !d.contract && <Badge tone="muted">{d.job_type}</Badge>}
          {d.salary && <Badge tone="muted">{d.salary}</Badge>}
          {d.location && <Badge tone="muted">{d.location}</Badge>}
        </div>
        {d.matched.length > 0 && <p className="mt-2 text-xs text-faint">Matched your keywords: {d.matched.join(", ")}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <a href={d.post_url} target="_blank" rel="noreferrer noopener"><Button size="sm" variant="secondary">Read the post on {d.board}<ExternalLink size={12} /></Button></a>
        </div>
      </section>
    );
  }
  if (d.type === "token") {
    return (
      <section className="rounded-xl border border-line-soft bg-raised/50 p-4">
        <p className="text-xs text-muted">Token on {d.chain}{d.age_days !== null ? `, trading for ${d.age_days} days` : ""}</p>
        <div className="mt-2 grid grid-cols-3 gap-2 text-sm">
          <div><p className="text-xs text-faint">Liquidity</p><p className="tnum">{money(d.liquidity)}</p></div>
          <div><p className="text-xs text-faint">Market cap</p><p className="tnum">{money(d.market_cap)}</p></div>
          <div><p className="text-xs text-faint">Paid boosts</p><p className="tnum">{d.boosts}</p></div>
        </div>
        <p className="mt-3 text-xs text-amber">
          Meme-coin teams can disappear overnight. Ask for payment upfront (USDC/USDT) or per milestone, and never send
          anything to a wallet or sign a transaction they ask you to.
        </p>
        <div className="mt-3">
          <a href={d.post_url} target="_blank" rel="noreferrer noopener"><Button size="sm" variant="secondary">See the chart on DEX Screener<ExternalLink size={12} /></Button></a>
        </div>
      </section>
    );
  }
  return null;
}

function PitchSection({ id, socials, phone, applyUrl }: { id: number; socials: NonNullable<Lead["socials"]>; phone: string; applyUrl?: string }) {
  // Job posts: an application. Local businesses: call or text. Everyone else: a DM.
  const channels = CHANNELS.filter((c) => (applyUrl ? c.key === "apply" || c.key === "dm" : c.key !== "apply"));
  const [channel, setChannel] = useState<Channel>(applyUrl ? "apply" : phone ? "call" : "dm");
  const [text, setText] = useState<Partial<Record<Channel, string>>>({});
  const toast = useToast();
  const links = Object.entries(socials).filter(([k, v]) => v && k !== "discord");
  const digits = phone.replace(/[^\d+]/g, "");
  const current = text[channel] ?? "";
  return (
    <section className="rounded-xl border border-line-soft bg-night/40 p-4">
      <h3 className="font-semibold">Reach them directly</h3>
      <p className="text-[13px] text-muted">
        {applyUrl
          ? "Apply on their job page with this note. Short, specific applications sent early get the most replies."
          : "For local businesses a call or WhatsApp works far better than email, and founders often answer DMs first."}
        {" "}DevPilot writes it; you send it yourself.
      </p>
      <div className="mt-3 flex flex-wrap gap-1.5" role="tablist">
        {channels.map((c) => (
          <button key={c.key} role="tab" aria-selected={channel === c.key} onClick={() => setChannel(c.key)}
            className={cx("rounded-full px-3 py-1 text-xs", channel === c.key ? "bg-signal/20 text-ink" : "bg-raised text-muted hover:text-ink")}>
            {c.label}
          </button>
        ))}
      </div>
      {current ? (
        <div className="mt-3 space-y-2">
          <Textarea rows={channel === "call" || channel === "apply" ? 10 : 4} value={current} onChange={(e) => setText({ ...text, [channel]: e.target.value })} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" onClick={async () => { await navigator.clipboard.writeText(current); toast("Copied"); }}>
              <Copy size={14} />Copy
            </Button>
            {channel === "apply" && applyUrl && (
              <a href={applyUrl} target="_blank" rel="noreferrer noopener"><Button size="sm" variant="secondary">Open the job post to apply<ExternalLink size={12} /></Button></a>
            )}
            {channel === "call" && phone && <a href={`tel:${digits}`}><Button size="sm" variant="secondary"><Phone size={14} />Call {phone}</Button></a>}
            {channel === "text" && digits.startsWith("+") && (
              <a href={`https://wa.me/${digits.slice(1)}?text=${encodeURIComponent(current)}`} target="_blank" rel="noreferrer noopener">
                <Button size="sm" variant="secondary">Open WhatsApp<ExternalLink size={12} /></Button>
              </a>
            )}
            {channel === "text" && phone && <a href={`sms:${digits}?body=${encodeURIComponent(current)}`}><Button size="sm" variant="secondary">Send as SMS</Button></a>}
            {channel === "dm" && links.map(([k, url]) => (
              <a key={k} href={url} target="_blank" rel="noreferrer noopener"><Button size="sm" variant="secondary">Open {SOCIAL_LABEL[k] ?? k}<ExternalLink size={12} /></Button></a>
            ))}
          </div>
        </div>
      ) : (
        <div className="mt-3">
          <ActionButton label={CHANNELS.find((c) => c.key === channel)!.button} working="Writing" done="Written" variant="secondary" size="sm"
            icon={<PenLine size={14} />}
            onAction={async () => {
              const r = await post<{ text: string }>(`/leads/${id}/dm?channel=${channel}`);
              setText((t) => ({ ...t, [channel]: r.text }));
            }} />
          {(channel === "call" || channel === "text") && !phone && <p className="mt-2 text-xs text-faint">No phone number saved for this lead. Add one with Edit, or look it up on their map listing.</p>}
          {channel === "dm" && links.length === 0 && <p className="mt-2 text-xs text-faint">No social links found yet. Check the website to look for some.</p>}
        </div>
      )}
    </section>
  );
}

function LeadDetail({ id, onChanged, onDeleted }: { id: number; onChanged: () => void; onDeleted: () => void }) {
  const { data: lead, setData, loading } = useData<Lead>(`/leads/${id}`);
  const [researching, setResearching] = useState(false);
  const toast = useToast();
  const dust = useDust();
  const statusRef = useRef<HTMLDivElement>(null);

  const research = async () => {
    setResearching(true);
    try {
      const l = await post<Lead>(`/leads/${id}/research`);
      setData(l);
      toast(l.status === "qualified" ? `Qualified with a score of ${l.score}` : `Researched, score ${l.score}`);
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Research failed", "error");
      setData(await get<Lead>(`/leads/${id}`));
    } finally {
      setResearching(false);
    }
  };

  const setStatus = async (status: LeadStatus) => {
    try {
      const l = await patch<Lead>(`/leads/${id}`, { status });
      setData({ ...lead!, ...l });
      if (status === "won") {
        const r = statusRef.current?.getBoundingClientRect();
        confettiBurst(r ? { x: (r.left + r.width / 2) / window.innerWidth, y: r.top / window.innerHeight } : undefined);
        toast(`${l.company} marked as won`);
      }
      onChanged();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "Couldn't update", "error");
    }
  };

  if (loading || !lead) return <div className="space-y-3"><Skeleton className="h-20" /><Skeleton className="h-40" /><Skeleton className="h-40" /></div>;
  const a = lead.analysis;
  const outreach = lead.messages?.filter((m) => m.direction === "out") ?? [];

  return (
    <div ref={dust.ref} className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm text-muted">{[lead.contact_name, lead.industry, lead.country].filter(Boolean).join(", ") || "No details yet"}</p>
          {(lead.address || lead.place?.reviews) ? (
            <p className="mt-1 text-[13px] text-faint">
              {lead.address}
              {lead.place?.reviews ? `${lead.address ? ". " : ""}${lead.place.rating ?? "?"}★ from ${lead.place.reviews} Google reviews` : ""}
            </p>
          ) : null}
          <div className="mt-2 flex flex-wrap gap-3 text-sm">
            {lead.email && <a href={`mailto:${lead.email}`} className="flex items-center gap-1.5 text-[#8fb0ff] hover:underline"><Mail size={14} />{lead.email}</a>}
            {lead.website && <a href={lead.website} target="_blank" rel="noreferrer noopener" className="flex items-center gap-1.5 text-[#8fb0ff] hover:underline"><Globe size={14} />{lead.domain}<ExternalLink size={12} /></a>}
            {lead.phone && <a href={`tel:${lead.phone.replace(/[^\d+]/g, "")}`} className="flex items-center gap-1.5 text-[#8fb0ff] hover:underline"><Phone size={14} />{lead.phone}</a>}
            {lead.maps_url && <a href={lead.maps_url} target="_blank" rel="noreferrer noopener" className="flex items-center gap-1.5 text-[#8fb0ff] hover:underline"><MapPin size={14} />Map<ExternalLink size={12} /></a>}
            {(lead.source === "maps" || lead.details?.type === "token") && !lead.website && <Badge tone="amber">No website</Badge>}
            {Object.entries(lead.socials ?? {}).map(([k, url]) => url && (
              <a key={k} href={url} target="_blank" rel="noreferrer noopener" className="flex items-center gap-1.5 text-[#8fb0ff] hover:underline">
                <AtSign size={14} />{SOCIAL_LABEL[k] ?? k}<ExternalLink size={12} />
              </a>
            ))}
          </div>
        </div>
        <div ref={statusRef} className="w-48">
          <MorphSelect label="Lead status" value={lead.status} onChange={(v) => setStatus(v as LeadStatus)}
            options={FILTERS.filter(Boolean).map((s) => ({ value: s as LeadStatus, label: LEAD_STATUS[s].label, hint: LEAD_STATUS[s].explain }))} />
        </div>
      </div>

      {lead.details?.type && <DetailsCard details={lead.details} />}

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h3 className="font-semibold">Why it scored {lead.score}</h3>
          <ScoreMeter score={lead.score} />
        </div>
        <ul className="space-y-1.5">
          {lead.score_reasons.map((r, i) => (
            <li key={i} className="flex items-start gap-3 text-sm">
              <span className={cx("tnum w-9 shrink-0 text-right font-medium", r.points > 0 ? "text-go" : "text-faint")}>{r.points > 0 ? `+${r.points}` : "0"}</span>
              <span className="text-ink-2">{r.reason}</span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-faint">50 or more counts as qualified. The score is plain arithmetic; no AI is involved.</p>
      </section>

      <section className="rounded-xl border border-line-soft bg-night/40 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold">Website check</h3>
            <p className="text-[13px] text-muted">{a ? `Last checked ${ago(a.created_at)}` : "Reads their public homepage for concrete improvements you could offer."}</p>
          </div>
          <Button variant="secondary" size="sm" onClick={research} disabled={researching || !lead.website}>
            <Radar size={14} className={researching ? "animate-spin" : ""} />{a ? "Check again" : "Check website"}
          </Button>
        </div>
        <AnimatePresence mode="wait">
          {researching ? (
            <motion.p key="r" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mt-4 text-sm">
              <Shimmer>Reading {lead.domain || "their website"}…</Shimmer>
            </motion.p>
          ) : a?.error ? (
            <motion.p key="e" className="mt-3 text-sm text-stop">{a.error}</motion.p>
          ) : a ? (
            <motion.div key="a" initial={{ opacity: 0, filter: "blur(4px)" }} animate={{ opacity: 1, filter: "blur(0px)" }} className="mt-4 space-y-3 text-sm">
              {a.summary && <p className="text-ink-2"><span className="text-pilot">DevPilot&apos;s summary: </span>{a.summary}</p>}
              {a.opportunities.length > 0 ? (
                <ul className="space-y-1.5">
                  {a.opportunities.map((o) => <li key={o} className="flex gap-2 text-ink-2"><span className="mt-2 size-1 shrink-0 rounded-full bg-amber" />{o}</li>)}
                </ul>
              ) : <p className="text-muted">No obvious technical problems found. Their site looks solid.</p>}
              <dl className="grid grid-cols-2 gap-x-6 gap-y-1 border-t border-line-soft pt-3 text-[13px] sm:grid-cols-3">
                <div><dt className="text-faint">Secure (HTTPS)</dt><dd>{a.signals.https ? "Yes" : "No"}</dd></div>
                <div><dt className="text-faint">Mobile-ready</dt><dd>{a.signals.mobile_viewport ? "Yes" : "No"}</dd></div>
                <div><dt className="text-faint">Response time</dt><dd className="tnum">{a.signals.load_seconds}s</dd></div>
                <div><dt className="text-faint">Page size</dt><dd className="tnum">{a.signals.page_kb} KB</dd></div>
                <div><dt className="text-faint">Built with</dt><dd>{a.signals.platform || "Unknown"}</dd></div>
                <div><dt className="text-faint">Footer year</dt><dd>{a.signals.copyright_year ?? "None"}</dd></div>
                <div><dt className="text-faint">Waitlist</dt><dd>{a.signals.waitlist ? (a.signals.has_referral ? "Yes, with referrals" : "Yes, no referrals") : "No"}</dd></div>
                <div><dt className="text-faint">Crypto project</dt><dd>{a.signals.web3 ? "Yes" : "No"}</dd></div>
                {a.signals.web3 && <div><dt className="text-faint">App / docs</dt><dd>{a.signals.has_app_link ? "App" : "No app"}, {a.signals.has_docs ? "docs" : "no docs"}</dd></div>}
              </dl>
            </motion.div>
          ) : null}
        </AnimatePresence>
      </section>

      <section>
        <h3 className="mb-2 font-semibold">Emails</h3>
        {outreach.length === 0 ? (
          <p className="text-sm text-muted">No emails yet. Draft one and it&apos;ll wait in Needs you for your approval.</p>
        ) : (
          <ul className="space-y-1.5 text-sm">
            {outreach.map((m) => (
              <li key={m.id} className="flex items-center justify-between gap-3">
                <span className="truncate text-ink-2">{m.subject}</span>
                <Badge tone={m.status === "sent" ? "sent" : m.status === "needs_review" ? "amber" : "muted"}>{m.status === "needs_review" ? "Needs you" : m.status}</Badge>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          <ActionButton label="Draft first email" working="Writing" done="Drafted" icon={<PenLine size={15} />}
            disabled={!lead.email || lead.status === "opted_out"}
            onAction={async () => {
              await post(`/leads/${id}/draft`);
              toast("Draft ready in Needs you");
              setData(await get<Lead>(`/leads/${id}`));
              announceChange();
            }} />
          {lead.status !== "won" && (
            <Button variant="go" onClick={() => setStatus("won")}><Trophy size={15} />Mark as won</Button>
          )}
          <Link href={`/pricing?new=1&lead=${id}`}><Button variant="secondary">Price a project</Button></Link>
        </div>
        {!lead.email && <p className="mt-2 text-xs text-amber">Add an email address (or check the website to find one) before drafting.</p>}
      </section>

      <PitchSection id={id} socials={lead.socials ?? {}} phone={lead.phone ?? ""}
        applyUrl={lead.details?.type === "job" ? lead.details.apply_url : undefined} />

      <section className="border-t border-line-soft pt-4">
        <p className="mb-3 text-xs text-faint">
          Added {longDate(lead.created_at)} from {SOURCE_LABEL[lead.source] ?? "manual entry"}
          {lead.source === "csv" && ` (${lead.source_detail})`}
          {lead.source_detail.startsWith("http") && <> (<a href={lead.source_detail} target="_blank" rel="noreferrer noopener" className="text-[#8fb0ff] hover:underline">see where</a>)</>}.
        </p>
        <Button variant="danger" size="sm" onClick={async () => {
          if (!confirm(`Delete ${lead.company}? This removes its research and score.`)) return;
          await dust.run();
          await del(`/leads/${id}`);
          toast(`${lead.company} deleted`, "info");
          onDeleted();
        }}><Trash2 size={14} />Delete lead</Button>
      </section>
    </div>
  );
}

export default function LeadsPage() {
  const [status, setStatus] = useState<LeadStatus | "">("");
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [sheet, setSheet] = useState<"add" | "import" | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const toast = useToast();
  const newParam = useQueryParam("new");
  const statusParam = useQueryParam("status");
  const leadParam = useQueryParam("l");
  const sourceParam = useQueryParam("source");
  const [source, setSource] = useState("");

  useEffect(() => { if (newParam) { setSheet("add"); clearQuery(); } }, [newParam]);
  useEffect(() => { if (statusParam) setStatus(statusParam as LeadStatus); }, [statusParam]);
  useEffect(() => { if (leadParam) setOpen(Number(leadParam)); }, [leadParam]);
  useEffect(() => { if (sourceParam) setSource(sourceParam); }, [sourceParam]);
  useEffect(() => { const t = setTimeout(() => setDebounced(q), 220); return () => clearTimeout(t); }, [q]);

  const path = useMemo(() => `/leads?status=${status}&q=${encodeURIComponent(debounced)}&source=${source}`, [status, debounced, source]);
  const { data, loading, reload } = useData<{ leads: Lead[]; counts: Record<string, number> }>(path);
  const total = data ? Object.values(data.counts).reduce((s, n) => s + n, 0) : 0;
  const openLead = data?.leads.find((l) => l.id === open);

  return (
    <div>
      <PageHeader title="Leads" explain="People and businesses you might work with. Check their website to score them, then draft a first email."
        actions={<>
          <Button onClick={() => setSheet("import")}><FileUp size={15} />Import CSV</Button>
          <Button variant="primary" onClick={() => setSheet("add")}><UserPlus size={15} />Add lead</Button>
        </>} />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="w-full max-w-xs"><SearchInput value={q} onChange={setQ} placeholder="Search name, email, industry" /></div>
        <Select aria-label="Filter by source" value={source} onChange={(e) => setSource(e.target.value)} className="w-auto">
          {SOURCE_FILTERS.map(([k, label]) => <option key={k || "all"} value={k}>{label}</option>)}
        </Select>
        <div className="flex flex-wrap gap-1" role="tablist" aria-label="Filter by status">
          {FILTERS.map((s) => {
            const active = status === s;
            const n = s ? data?.counts[s] ?? 0 : total;
            return (
              <button key={s || "all"} role="tab" aria-selected={active} onClick={() => setStatus(s)}
                className={cx("relative h-8 rounded-full px-3 text-[13px] transition-colors", active ? "text-ink" : "text-muted hover:text-ink")}>
                {active && <motion.span layoutId="lead-filter" className="absolute inset-0 rounded-full bg-raised ring-1 ring-line" transition={{ type: "spring", stiffness: 500, damping: 36 }} />}
                <span className="relative">{s ? LEAD_STATUS[s].label : "All"} <span className="tnum text-faint">{n}</span></span>
              </button>
            );
          })}
        </div>
      </div>

      <Card className="overflow-hidden">
        <Reveal ready={!loading} skeleton={<div className="space-y-2 p-4">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-12" />)}</div>}>
          {data && data.leads.length === 0 ? (
            total === 0 ? (
              <Empty icon={<Users size={22} />} title="Add your first lead"
                body="Start with a business you'd genuinely like to help. Add it by hand or import a list you already have."
                action={<Button variant="primary" onClick={() => setSheet("add")}><UserPlus size={15} />Add lead</Button>} />
            ) : <p className="p-8 text-center text-sm text-muted">No leads match this filter.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-sm">
                <thead className="border-b border-line-soft text-xs text-muted">
                  <tr>
                    <th className="px-5 py-3 font-medium">Company</th>
                    <th className="px-3 py-3 font-medium">Status</th>
                    <th className="px-3 py-3 font-medium">Score</th>
                    <th className="px-3 py-3 font-medium">Industry</th>
                    <th className="px-3 py-3 font-medium">Country</th>
                    <th className="px-5 py-3 text-right font-medium">Updated</th>
                  </tr>
                </thead>
                <tbody>
                  <AnimatePresence initial={false}>
                    {data?.leads.map((l) => (
                      <motion.tr key={l.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                        onClick={() => setOpen(l.id)} className="cursor-pointer border-b border-line-soft last:border-0 hover:bg-raised/60">
                        <td className="px-5 py-3">
                          <button className="text-left" onClick={(e) => { e.stopPropagation(); setOpen(l.id); }}>
                            <span className="block font-medium text-ink">{l.company}</span>
                            <span className="block text-xs text-muted">{l.email || l.domain || "No email yet"}</span>
                          </button>
                        </td>
                        <td className="px-3 py-3"><Badge tone={LEAD_STATUS[l.status].tone}>{LEAD_STATUS[l.status].label}</Badge></td>
                        <td className="px-3 py-3"><ScoreMeter score={l.score} /></td>
                        <td className="px-3 py-3 text-ink-2">{l.industry || <span className="text-faint">–</span>}{l.kind === "agency" && <Badge className="ml-2" tone="sent">Agency</Badge>}</td>
                        <td className="px-3 py-3 text-ink-2">{l.country || <span className="text-faint">–</span>}</td>
                        <td className="px-5 py-3 text-right text-xs text-faint">{ago(l.updated_at)}</td>
                      </motion.tr>
                    ))}
                  </AnimatePresence>
                </tbody>
              </table>
            </div>
          )}
        </Reveal>
      </Card>

      <Sheet open={sheet === "add"} onClose={() => setSheet(null)} title="Add a lead">
        <AddLead onSaved={(l) => { setSheet(null); toast(`${l.company} added`); reload(); announceChange(); setOpen(l.id); }} />
      </Sheet>
      <Sheet open={sheet === "import"} onClose={() => setSheet(null)} title="Import leads from CSV">
        <ImportCsv onDone={() => { reload(); announceChange(); }} />
      </Sheet>
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={openLead?.company ?? "Lead"} wide>
        {open !== null && <LeadDetail key={open} id={open} onChanged={() => { reload(); announceChange(); }}
          onDeleted={() => { setOpen(null); reload(); announceChange(); }} />}
      </Sheet>
    </div>
  );
}

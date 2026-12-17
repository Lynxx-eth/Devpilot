"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Crosshair, MapPin, Radar, Rocket, Sparkles } from "lucide-react";
import { ActionButton } from "@/components/motion/controls";
import { CheckBox, NumberPop, Reveal, Shimmer, Skeleton } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { Badge, Card, CardHead, Field, Input, PageHeader, Select, Textarea, Toggle } from "@/components/ui";
import { post, put } from "@/lib/api";
import { ago } from "@/lib/format";
import type { AutopilotRun, AutopilotStatus } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";

type Values = Record<string, unknown>;

const STEPS = [
  { n: "1", title: "Find", body: "Pulls new prospects from the sources you tick, plus any websites you paste." },
  { n: "2", title: "Research", body: "Checks each website: waitlist, crypto signals, speed, mobile, contact email, X and Telegram." },
  { n: "3", title: "Score", body: "Gives every lead a 0–100 score with written reasons. 50+ counts as qualified." },
  { n: "4", title: "Draft", body: "Writes a first email, a job application, a DM or a call script, whichever fits the lead." },
  { n: "5", title: "You approve", body: "Nothing is sent until you approve, one at a time or all at once in Needs you." },
];

const SOURCE_NAMES: Record<string, string> = {
  defillama: "DefiLlama", hn_hiring: "Hacker News hiring", show_hn: "Show HN", dexscreener: "DEX Screener tokens",
  job_boards: "Job boards", maps: "Local businesses (automatic)", maps_now: "Local businesses", pasted: "Pasted websites",
};

function RunSummary({ run }: { run: AutopilotRun }) {
  if (run.state === "running") {
    return <p className="text-sm"><Shimmer>Searching sources and researching websites. This takes a few minutes…</Shimmer></p>;
  }
  if (run.state === "failed") return <p className="text-sm text-stop">Last run failed: {run.error}</p>;
  const stats = [
    { label: "New leads", value: run.added ?? 0 },
    { label: "Qualified", value: run.qualified ?? 0 },
    { label: "Emails drafted", value: run.drafted ?? 0 },
    { label: "To DM on X/Telegram", value: run.to_dm ?? 0 },
    { label: "To call or text", value: run.to_call ?? 0 },
    { label: "Jobs to apply for", value: run.to_apply ?? 0 },
  ];
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {stats.map((s) => (
          <div key={s.label} className="rounded-lg border border-line-soft bg-raised/60 p-3">
            <p className="text-xs text-muted">{s.label}</p>
            <p className="tnum text-xl font-semibold"><NumberPop value={s.value} /></p>
          </div>
        ))}
      </div>
      <ul className="space-y-1 text-xs text-muted">
        {Object.entries(run.sources ?? {}).map(([k, v]) => (
          <li key={k}>
            <span className="text-ink">{SOURCE_NAMES[k] ?? k}:</span>{" "}
            {v.error ? <span className="text-stop">{v.error}</span> : `${v.found} found`}
            {v.no_website !== undefined && !v.error && `, ${v.no_website} with no website (via ${v.provider === "google" ? "Google Maps" : "OpenStreetMap"})`}
            {v.searched && v.searched.length > 0 && <span className="block pl-3">Searched: {v.searched.join(" · ")}</span>}
            {v.boards && <span className="block pl-3">{Object.entries(v.boards).map(([b, n]) => `${b}: ${typeof n === "number" ? n : "didn't answer"}`).join(" · ")}</span>}
            {v.warning && !v.error && <span className="block pl-3 text-amber">{v.warning}</span>}
          </li>
        ))}
        {run.failed_research ? <li>{run.failed_research} websites couldn&apos;t be opened.</li> : null}
        {run.stopped_early && <li className="text-amber">{run.stopped_early}</li>}
        {run.finished && <li>Finished {ago(run.finished)}.</li>}
      </ul>
      <div className="flex flex-wrap gap-2">
        {(run.drafted ?? 0) > 0 && <Link href="/approvals" className="nudge-link inline-flex items-center gap-1 text-sm text-signal">Review {run.drafted} drafted emails <ArrowRight size={14} /></Link>}
        {(run.to_apply ?? 0) > 0 && <Link href="/leads?source=job_boards" className="nudge-link inline-flex items-center gap-1 text-sm text-signal">Apply to {run.to_apply} jobs <ArrowRight size={14} /></Link>}
        <Link href="/leads" className="nudge-link inline-flex items-center gap-1 text-sm text-signal">See all leads <ArrowRight size={14} /></Link>
      </div>
    </div>
  );
}

function LocalSearch({ local, running, onStarted }: { local: AutopilotStatus["local"]; running: boolean; onStarted: () => void }) {
  const [f, setF] = useState({ category: local.category, area: local.area, radius_km: String(local.radius_km) });
  const [key, setKey] = useState("");
  const [keySet, setKeySet] = useState(local.google_key_set);
  const [locating, setLocating] = useState(false);
  const [areas, setAreas] = useState(local.auto_areas.join("\n"));
  const [cats, setCats] = useState<string[]>(local.auto_categories);
  const [perRun, setPerRun] = useState(String(local.per_run));
  const toast = useToast();
  return (
    <Card>
      <div className="px-5 pt-4">
        <CardHead title="Local businesses on the map"
          explain="Restaurants, real estate agents, salons and more near a place you choose. Businesses with no website come first: they're the easiest first gigs." />
      </div>
      <div className="space-y-4 px-5 pb-5">
        <div className="grid gap-3 sm:grid-cols-[1fr_1.4fr_6rem]">
          <Field label="Business type">
            <Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
              {local.categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </Select>
          </Field>
          <Field label="Area" hint="Neighbourhood, city, country. Or use your location.">
            <div className="flex gap-2">
              <Input value={f.area} onChange={(e) => setF({ ...f, area: e.target.value })} placeholder="Lekki, Lagos, Nigeria" />
              <button type="button" title="Use my location" aria-label="Use my location"
                className="shrink-0 rounded-lg border border-line-soft bg-raised px-2.5 text-muted transition-colors hover:text-ink disabled:opacity-50"
                disabled={locating}
                onClick={() => {
                  if (!navigator.geolocation) { toast("This browser can't share your location. Type the area instead."); return; }
                  setLocating(true);
                  navigator.geolocation.getCurrentPosition(
                    (p) => { setF((x) => ({ ...x, area: `${p.coords.latitude.toFixed(4)}, ${p.coords.longitude.toFixed(4)}` })); setLocating(false); },
                    () => { toast("Location wasn't shared. Type the area instead."); setLocating(false); },
                    { enableHighAccuracy: false, timeout: 15000 },
                  );
                }}>
                <Crosshair size={16} className={locating ? "animate-pulse" : ""} />
              </button>
            </div>
          </Field>
          <Field label="Radius (km)">
            <Input type="number" value={f.radius_km} onChange={(e) => setF({ ...f, radius_km: e.target.value })} />
          </Field>
        </div>
        <ActionButton label="Search this area" working="Starting" done="Searching" icon={<MapPin size={15} />}
          disabled={running || f.area.trim().length < 2}
          onAction={async () => {
            await post("/autopilot/local", { category: f.category, area: f.area, radius_km: Number(f.radius_km) || 5 });
            toast("Searching the map. Results appear under Last run in a minute or two.");
            onStarted();
          }} />
        <div className="rounded-lg border border-line-soft bg-raised/50 p-3 text-[13px]">
          <p className="font-medium text-ink">Search automatically</p>
          <p className="mt-1 text-muted">
            List the areas you work in. Every Autopilot run searches the next few area and business type pairs, so you
            never have to type a location again. Tick &ldquo;Local businesses&rdquo; under Sources to switch it on.
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-[1.2fr_1fr]">
            <Field label="Areas, one per line" hint="Up to 20. Neighbourhoods work better than whole countries.">
              <Textarea rows={4} value={areas} onChange={(e) => setAreas(e.target.value)} placeholder={"Lekki, Lagos\nIkeja, Lagos\nVictoria Island, Lagos"} />
            </Field>
            <div className="space-y-1.5">
              <p className="text-xs font-medium text-muted">Business types</p>
              {local.categories.map((c) => (
                <CheckBox key={c.key} checked={cats.includes(c.key)} label={c.label}
                  onChange={(on) => setCats(on ? [...cats, c.key] : cats.filter((x) => x !== c.key))} />
              ))}
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <Field label="Searches per run" hint="Each takes about a minute.">
              <Input type="number" min={1} max={4} value={perRun} onChange={(e) => setPerRun(e.target.value)} className="w-24" />
            </Field>
            <ActionButton label="Save automatic search" working="Saving" done="Saved" variant="secondary" size="sm"
              onAction={async () => {
                await put("/settings", { "local.auto_areas": areas, "local.auto_categories": cats, "local.per_run": Number(perRun) || 2, "local.radius_km": Number(f.radius_km) || 5 });
              }} />
          </div>
        </div>
        <div className="rounded-lg border border-line-soft bg-raised/50 p-3 text-[13px]">
          <p className="flex items-center gap-2 font-medium text-ink">
            Data source: {keySet ? <Badge tone="go">Google Maps</Badge> : <Badge tone="muted">OpenStreetMap (free)</Badge>}
          </p>
          <p className="mt-1 text-muted">
            OpenStreetMap is free, but its community servers are often busy and it misses many businesses and phone numbers.
            For reliable results, add a Google Places API key: full Google Maps listings with ratings and review counts.
            Google needs a billing account and includes a free monthly allowance (roughly 300 searches a month here).
          </p>
          <div className="mt-2 flex items-end gap-2">
            <Field label="Google Places API key (optional)" className="flex-1">
              <Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={keySet ? "Saved. Type to replace it" : "Not set"} />
            </Field>
            <ActionButton label="Save key" working="Saving" done="Saved" variant="secondary" size="sm" disabled={!key}
              onAction={async () => { await put("/settings", { "google.places_key": key }); setKey(""); setKeySet(true); }} />
          </div>
        </div>
      </div>
    </Card>
  );
}

export default function DiscoverPage() {
  const { data, reload, loading } = useData<AutopilotStatus>("/autopilot");
  const { data: settings, setData: setSettings } = useData<{ values: Values }>("/settings");
  const [v, setV] = useState<Values>({});
  const [pasted, setPasted] = useState("");
  const toast = useToast();

  useEffect(() => { if (settings) setV(settings.values); }, [settings]);
  // While a run is going, refresh every few seconds.
  const running = Boolean(data?.running || data?.last_run?.state === "running");
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => { reload(); announceChange(); }, 4000);
    return () => clearInterval(t);
  }, [running, reload]);

  const sources = (v["autopilot.sources"] as string[]) ?? [];
  const setK = (k: string, val: unknown) => setV((x) => ({ ...x, [k]: val }));
  const saveKeys = async (keys: string[]) => {
    const r = await put<{ values: Values }>("/settings", Object.fromEntries(keys.map((k) => [k, v[k]])));
    setSettings(r);
  };

  return (
    <div>
      <PageHeader title="Find clients"
        explain="Autopilot finds prospects in free public sources, researches them and drafts first emails. You approve before anything is sent." />

      <Card className="mb-5 p-5">
        <ol className="grid gap-3 sm:grid-cols-5">
          {STEPS.map((s) => (
            <li key={s.n} className="rounded-lg border border-line-soft bg-raised/50 p-3">
              <span className="tnum text-xs text-pilot">Step {s.n}</span>
              <p className="font-medium text-ink">{s.title}</p>
              <p className="mt-1 text-xs text-muted">{s.body}</p>
            </li>
          ))}
        </ol>
      </Card>

      <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
        <div className="space-y-5">
          {data?.local && <LocalSearch local={data.local} running={running} onStarted={reload} />}
          <Card>
            <div className="px-5 pt-4"><CardHead title="Run it now" explain="Uses the sources ticked on the right. Paste extra websites here, for example from X searches like 'join the waitlist'." /></div>
            <div className="space-y-4 px-5 pb-5">
              <Field label="Websites to add (optional)" hint="One per line or separated by commas. Duplicates and leads you already have are skipped.">
                <Textarea rows={4} value={pasted} onChange={(e) => setPasted(e.target.value)} placeholder={"orbit.fi\nhttps://somestartup.xyz"} />
              </Field>
              <div className="flex flex-wrap gap-2">
                <ActionButton label="Find everything" working="Starting" done="Running" icon={<Sparkles size={15} />} disabled={running}
                  onAction={async () => {
                    await post("/autopilot/run", { pasted, sources: ["all"] });
                    setPasted("");
                    toast("Searching every source: crypto, tokens, jobs, launches and your local areas. You'll get a notification when it's done.");
                    reload();
                  }} />
                <ActionButton label="Ticked sources only" working="Starting" done="Running" variant="secondary" icon={<Rocket size={15} />} disabled={running}
                  onAction={async () => {
                    await post("/autopilot/run", { pasted });
                    setPasted("");
                    toast("Autopilot started. You can leave this page; you'll get a notification when it's done.");
                    reload();
                  }} />
              </div>
            </div>
          </Card>

          <Card>
            <div className="px-5 pt-4"><CardHead title="Last run" explain="What the most recent search found." /></div>
            <div className="px-5 pb-5">
              <Reveal ready={!loading} skeleton={<Skeleton className="h-24" />}>
                {data?.last_run ? <RunSummary run={data.last_run} /> : (
                  <div className="flex items-center gap-3 text-sm text-muted"><Radar size={18} />No runs yet. Click Find clients now to start.</div>
                )}
              </Reveal>
            </div>
          </Card>
        </div>

        <div className="space-y-5">
          <Card>
            <div className="px-5 pt-4"><CardHead title="Sources" explain="Free, public sources. Tick the ones that fit the clients you want." /></div>
            <div className="space-y-3 px-5 pb-5">
              {data?.sources.map((s) => (
                <div key={s.key} className="rounded-lg border border-line-soft bg-raised/50 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <CheckBox checked={sources.includes(s.key)} label={s.label}
                      onChange={(on) => setK("autopilot.sources", on ? [...sources, s.key] : sources.filter((x) => x !== s.key))} />
                    <Badge tone="muted" className="tnum">{s.leads} leads</Badge>
                  </div>
                  <p className="mt-1 pl-7 text-xs text-muted">{s.explain}</p>
                </div>
              ))}
              <Field label="Keywords for hiring posts" hint="A post must mention at least one of these.">
                <Input value={String(v["autopilot.keywords"] ?? "")} onChange={(e) => setK("autopilot.keywords", e.target.value)} />
              </Field>
              <Field label="Job keywords" hint="Job board posts must mention one of these.">
                <Input value={String(v["autopilot.job_keywords"] ?? "")} onChange={(e) => setK("autopilot.job_keywords", e.target.value)} />
              </Field>
              <Toggle checked={Boolean(v["autopilot.jobs_include_fulltime"])} onChange={(on) => setK("autopilot.jobs_include_fulltime", on)}
                label="Include full-time jobs" hint="Off: only contract and freelance work, plus any crypto/web3 job." />
              <Field label="Tokens: minimum liquidity ($)" hint="Skips tokens below this. Very low liquidity usually means a dead or rugged coin.">
                <Input type="number" value={String(v["autopilot.dex_min_liquidity"] ?? "")} onChange={(e) => setK("autopilot.dex_min_liquidity", e.target.value)} />
              </Field>
              <Field label="Launch post searches" hint="Phrases looked for in recent Show HN launches.">
                <Input value={String(v["autopilot.showhn_queries"] ?? "")} onChange={(e) => setK("autopilot.showhn_queries", e.target.value)} />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Crypto: listed in last (days)">
                  <Input type="number" value={String(v["autopilot.defillama_days"] ?? "")} onChange={(e) => setK("autopilot.defillama_days", e.target.value)} />
                </Field>
                <Field label="Crypto: max TVL ($)" hint="Smaller projects hire freelancers.">
                  <Input type="number" value={String(v["autopilot.defillama_max_tvl"] ?? "")} onChange={(e) => setK("autopilot.defillama_max_tvl", e.target.value)} />
                </Field>
              </div>
              <ActionButton label="Save sources" working="Saving" done="Saved" variant="secondary"
                onAction={() => saveKeys(["autopilot.sources", "autopilot.keywords", "autopilot.showhn_queries",
                  "autopilot.defillama_days", "autopilot.defillama_max_tvl", "autopilot.job_keywords",
                  "autopilot.jobs_include_fulltime", "autopilot.dex_min_liquidity"])} />
            </div>
          </Card>

          <Card>
            <div className="px-5 pt-4"><CardHead title="Automatic runs" explain="Runs the ticked sources by itself and sends you a summary on Telegram and in Notifications." /></div>
            <div className="space-y-4 px-5 pb-5">
              <Toggle checked={Boolean(v["autopilot.enabled"])} onChange={(on) => setK("autopilot.enabled", on)}
                label="Run automatically" hint="Needs the app awake at run time. On Render's free plan, keep the uptime monitor running." />
              <Field label="How often" hint="Job posts and new tokens go fast. Twice a day catches them early.">
                <Select value={String(v["autopilot.runs_per_day"] ?? 1)} onChange={(e) => setK("autopilot.runs_per_day", Number(e.target.value))}>
                  <option value="1">Once a day (07:00 UTC)</option>
                  <option value="2">Twice a day (07:00 and 19:00 UTC)</option>
                  <option value="4">Four times a day (every 6 hours)</option>
                </Select>
              </Field>
              <Toggle checked={Boolean(v["autopilot.auto_draft"])} onChange={(on) => setK("autopilot.auto_draft", on)}
                label="Draft first emails automatically" hint="Drafts still wait for your approval in Needs you." />
              <Field label="New leads per run" hint="Up to 100. 20–30 keeps your review time to a few minutes.">
                <Input type="number" value={String(v["autopilot.max_new_leads"] ?? "")} onChange={(e) => setK("autopilot.max_new_leads", e.target.value)} />
              </Field>
              <ActionButton label="Save" working="Saving" done="Saved" variant="secondary"
                onAction={() => saveKeys(["autopilot.enabled", "autopilot.runs_per_day", "autopilot.auto_draft", "autopilot.max_new_leads"])} />
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

"use client";

import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { Bot, Database, KeyRound, Mail, MessageCircleReply, PlugZap, Send, ShieldCheck } from "lucide-react";
import { ActionButton, Button, MorphSelect } from "@/components/motion/controls";
import { CheckBox, Skeleton } from "@/components/motion/effects";
import { useToast } from "@/components/motion/toast";
import { Badge, Card, CardHead, Field, Input, PageHeader, Textarea, Toggle } from "@/components/ui";
import { get, post, put } from "@/lib/api";
import { ago } from "@/lib/format";
import { announceChange, useData } from "@/lib/use-data";

type Values = Record<string, unknown>;
interface GmailCredentials { client_id: string; secret_length: number; secret_end: string; secret_start: string }
interface SettingsData { values: Values; intents: Record<string, string>; gmail_redirect_uri: string; gmail_credentials?: GmailCredentials }

const HARD_STOP = ["pricing", "scope", "deadline", "contract", "payment", "other"];
const NO_REPLY = ["unsubscribe", "out_of_office", "not_interested"];

function Secret({ label, set, value, onChange, hint }: { label: string; set: boolean; value: string; onChange: (v: string) => void; hint?: string }) {
  return (
    <Field label={label} hint={hint}>
      <Input type="password" autoComplete="off" value={value} onChange={(e) => onChange(e.target.value)}
        placeholder={set ? "Saved. Type to replace it" : "Not set"} />
    </Field>
  );
}

function Section({ id, icon, title, explain, children }: { id: string; icon: React.ReactNode; title: string; explain: string; children: React.ReactNode }) {
  return (
    <Card id={id} className="scroll-mt-6">
      <div className="flex items-start gap-3 px-5 pt-4">
        <span className="mt-0.5 grid size-8 place-items-center rounded-lg bg-raised text-ink-2">{icon}</span>
        <div className="flex-1"><CardHead title={title} explain={explain} /></div>
      </div>
      <div className="space-y-4 px-5 pb-5 sm:pl-16">{children}</div>
    </Card>
  );
}

export default function SettingsPage() {
  const { data, setData, loading } = useData<SettingsData>("/settings");
  const [v, setV] = useState<Values>({});
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const toast = useToast();
  const { data: backups, reload: reloadBackups } = useData<{ file: string; kb: number; created: string }[]>("/backups");
  const { data: profile, reload: reloadProfile } = useData<{ totp_enabled: boolean }>("/profile");
  const [totp, setTotp] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState({ current: "", next: "" });

  useEffect(() => { if (data) setV(data.values); }, [data]);
  const [gmailError, setGmailError] = useState("");
  const [script, setScript] = useState("");
  const [scriptUrl, setScriptUrl] = useState("");
  const [gmailCheck, setGmailCheck] = useState<{ ok: boolean; message: string } | null>(null);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    if (q.get("gmail") === "connected") toast("Gmail connected");
    if (q.get("gmail") === "error") {
      const reason = q.get("reason") || "Gmail connection failed";
      setGmailError(reason);
      toast("Gmail didn't connect. The reason is in the Gmail section", "error");
    }
  }, [toast]);

  if (loading || !data) return <div><PageHeader title="Settings" explain="Connections, safety rules and spending limits." /><Skeleton className="h-96 rounded-2xl" /></div>;

  const s = (k: string) => (v[k] ?? "") as string;
  const n = (k: string) => Number(v[k] ?? 0);
  const b = (k: string) => Boolean(v[k]);
  const setK = (k: string, val: unknown) => setV((x) => ({ ...x, [k]: val }));
  const save = async (keys: string[], secretKeys: string[] = []) => {
    const body: Values = Object.fromEntries(keys.map((k) => [k, v[k]]));
    for (const k of secretKeys) if (secrets[k]) body[k] = secrets[k];
    const r = await put<SettingsData>("/settings", body);
    setData(r);
    setSecrets((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !secretKeys.includes(k))));
    announceChange();
  };
  const provider = s("ai.provider") as "none" | "openai" | "gemini";
  const allowed = (v["replies.allowed_intents"] as string[]) ?? [];

  return (
    <div>
      <PageHeader title="Settings" explain="Connections, safety rules and spending limits. Keys and tokens are encrypted before they're stored." />
      <div className="space-y-5">
        <Section id="ai" icon={<Bot size={16} />} title="AI provider" explain="Choose who writes drafts and reads replies. Switch any time; DevPilot still works with AI off, using templates and keyword rules.">
          <div className="max-w-xs">
            <MorphSelect label="AI provider" value={provider} onChange={(x) => setK("ai.provider", x)} options={[
              { value: "none", label: "Off", hint: "Templates and keyword rules only. Free." },
              { value: "openai", label: "OpenAI", hint: "Uses your OpenAI API key" },
              { value: "gemini", label: "Google Gemini", hint: "Uses your Google AI Studio key" },
            ]} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-3 rounded-xl border border-line-soft p-4">
              <p className="flex items-center gap-2 font-medium">OpenAI {data.values["ai.openai_key_set"] ? <Badge tone="go">Key saved</Badge> : <Badge>No key</Badge>}</p>
              <Secret label="API key" set={Boolean(data.values["ai.openai_key_set"])} value={secrets["ai.openai_key"] ?? ""} onChange={(x) => setSecrets({ ...secrets, "ai.openai_key": x })} hint="platform.openai.com, API keys. Billed separately from ChatGPT." />
              <Field label="Model"><Input value={s("ai.openai_model")} onChange={(e) => setK("ai.openai_model", e.target.value)} /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="$ per 1M input tokens"><Input type="number" step="0.01" value={n("ai.openai_price_in")} onChange={(e) => setK("ai.openai_price_in", e.target.value)} /></Field>
                <Field label="$ per 1M output tokens"><Input type="number" step="0.01" value={n("ai.openai_price_out")} onChange={(e) => setK("ai.openai_price_out", e.target.value)} /></Field>
              </div>
              <ActionButton size="sm" variant="secondary" label="Save and test" working="Testing" done="Works" icon={<PlugZap size={14} />}
                onAction={async () => { await save(["ai.openai_model", "ai.openai_price_in", "ai.openai_price_out"], ["ai.openai_key"]); await post("/settings/ai/test", { provider: "openai" }); }} />
            </div>
            <div className="space-y-3 rounded-xl border border-line-soft p-4">
              <p className="flex items-center gap-2 font-medium">Gemini {data.values["ai.gemini_key_set"] ? <Badge tone="go">Key saved</Badge> : <Badge>No key</Badge>}</p>
              <Secret label="API key" set={Boolean(data.values["ai.gemini_key_set"])} value={secrets["ai.gemini_key"] ?? ""} onChange={(x) => setSecrets({ ...secrets, "ai.gemini_key": x })} hint="aistudio.google.com, Get API key." />
              <Field label="Model"><Input value={s("ai.gemini_model")} onChange={(e) => setK("ai.gemini_model", e.target.value)} /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="$ per 1M input tokens"><Input type="number" step="0.01" value={n("ai.gemini_price_in")} onChange={(e) => setK("ai.gemini_price_in", e.target.value)} /></Field>
                <Field label="$ per 1M output tokens"><Input type="number" step="0.01" value={n("ai.gemini_price_out")} onChange={(e) => setK("ai.gemini_price_out", e.target.value)} /></Field>
              </div>
              <ActionButton size="sm" variant="secondary" label="Save and test" working="Testing" done="Works" icon={<PlugZap size={14} />}
                onAction={async () => { await save(["ai.gemini_model", "ai.gemini_price_in", "ai.gemini_price_out"], ["ai.gemini_key"]); await post("/settings/ai/test", { provider: "gemini" }); }} />
            </div>
          </div>
          <p className="text-xs text-faint">Prices change. Copy the current numbers from each provider&apos;s pricing page so spend estimates and caps stay accurate.</p>
          <div className="grid max-w-md grid-cols-2 gap-3">
            <Field label="Daily limit ($)" hint="AI stops for the day when reached."><Input type="number" step="0.5" value={n("ai.daily_budget")} onChange={(e) => setK("ai.daily_budget", e.target.value)} /></Field>
            <Field label="Monthly limit ($)"><Input type="number" step="1" value={n("ai.monthly_budget")} onChange={(e) => setK("ai.monthly_budget", e.target.value)} /></Field>
          </div>
          <ActionButton label="Save AI settings" working="Saving" done="Saved"
            onAction={() => save(["ai.provider", "ai.daily_budget", "ai.monthly_budget", "ai.openai_model", "ai.gemini_model"], ["ai.openai_key", "ai.gemini_key"])} />
        </Section>

        <Section id="replies" icon={<MessageCircleReply size={16} />} title="Automatic replies" explain="Which replies DevPilot may send without asking. Price, scope, dates, contracts and payments always come to you, whatever you choose here.">
          <Toggle checked={b("replies.auto_send")} onChange={(x) => setK("replies.auto_send", x)} label="Send routine replies automatically"
            hint="Off means every reply waits in Needs you. Needs Gmail connected." />
          <div>
            <p className="mb-2 text-[13px] font-medium text-ink-2">Routine reply types</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {Object.entries(data.intents).filter(([k]) => !HARD_STOP.includes(k) && !NO_REPLY.includes(k)).map(([k, label]) => (
                <CheckBox key={k} checked={allowed.includes(k)} label={label}
                  onChange={(on) => setK("replies.allowed_intents", on ? [...allowed, k] : allowed.filter((x) => x !== k))} />
              ))}
            </div>
            <p className="mt-2 text-xs text-faint">Never automatic: {HARD_STOP.map((k) => data.intents[k].toLowerCase()).join("; ")}.</p>
          </div>
          <div className="grid max-w-xl gap-3 sm:grid-cols-2">
            <Field label="Minimum confidence" hint={`${Math.round(n("replies.min_confidence") * 100)}%: below this, it asks you.`}>
              <input type="range" min={0.5} max={1} step={0.05} value={n("replies.min_confidence")} onChange={(e) => setK("replies.min_confidence", Number(e.target.value))} className="w-full accent-[#4c7dff]" />
            </Field>
            <Field label="Booking link" hint="Used when someone wants a call."><Input value={s("replies.booking_link")} onChange={(e) => setK("replies.booking_link", e.target.value)} placeholder="https://cal.com/you" /></Field>
          </div>
          <ActionButton label="Save reply rules" working="Saving" done="Saved"
            onAction={() => save(["replies.auto_send", "replies.allowed_intents", "replies.min_confidence", "replies.booking_link"])} />
        </Section>

        <Section id="outreach" icon={<Send size={16} />} title="Outreach" explain="Limits that protect your sender reputation. First emails always need your approval; that can't be turned off.">
          <div className="grid max-w-xl gap-3 sm:grid-cols-2">
            <Field label="Emails per day" hint="Gmail limits new senders; start low."><Input type="number" value={n("outreach.daily_send_cap")} onChange={(e) => setK("outreach.daily_send_cap", e.target.value)} /></Field>
            <Field label="Follow up after (days)" hint="Comma-separated, e.g. 3, 7">
              <Input value={((v["outreach.followup_days"] as number[]) ?? []).join(", ")}
                onChange={(e) => setK("outreach.followup_days", e.target.value.split(",").map((x) => parseInt(x.trim(), 10)).filter((x) => x > 0))} />
            </Field>
          </div>
          <Field label="Signature"><Textarea value={s("outreach.signature")} onChange={(e) => setK("outreach.signature", e.target.value)} className="min-h-20" placeholder={"Alex Doe\nFreelance developer\nalex.dev"} /></Field>
          <Field label="Opt-out line" hint="Added to every first email and follow-up."><Input value={s("outreach.unsubscribe_line")} onChange={(e) => setK("outreach.unsubscribe_line", e.target.value)} /></Field>
          <ActionButton label="Save outreach settings" working="Saving" done="Saved"
            onAction={() => save(["outreach.daily_send_cap", "outreach.followup_days", "outreach.signature", "outreach.unsubscribe_line"])} />
        </Section>

        <Section id="gmail" icon={<Mail size={16} />} title="Gmail" explain="Sends approved emails from your Gmail and reads replies in threads DevPilot started. No password is stored.">
          {s("gmail.address") ? (
            <div className="flex flex-wrap items-center gap-3">
              <Badge tone="go">Connected</Badge>
              <span className="text-sm text-ink">{s("gmail.address")}</span>
              <span className="text-xs text-muted">Last checked {ago(v["gmail.last_sync"] as string | null)}</span>
              <Button size="sm" variant="danger" onClick={async () => { await post("/gmail/disconnect"); setData(await get<SettingsData>("/settings")); toast("Gmail disconnected", "info"); }}>Disconnect</Button>
            </div>
          ) : (
            <>
              {gmailError && (
                <div role="alert" className="rounded-xl border border-red-500/40 bg-red-500/10 px-3 py-2.5 text-sm text-ink">
                  <b className="block text-red-300">Gmail didn&apos;t connect</b>
                  <span className="mt-0.5 block text-ink-2">{gmailError}</span>
                </div>
              )}
              <div className="space-y-3 rounded-xl border border-pilot/30 bg-pilot/5 p-3">
                <div>
                  <b className="text-sm text-ink">Easy way: connect with Google Apps Script</b>
                  <p className="mt-0.5 text-xs text-muted">No Google Cloud, client ID or secret. Takes about 3 minutes. Emails still send from your own Gmail.</p>
                </div>
                <ol className="list-decimal space-y-1.5 pl-5 text-sm text-ink-2">
                  <li>
                    {!script ? (
                      <button type="button" className="font-medium text-pilot underline underline-offset-4"
                        onClick={async () => { const r = await get<{ code: string }>("/gmail/script"); setScript(r.code); }}>
                        Show your DevPilot script
                      </button>
                    ) : (
                      <Button size="sm" variant="primary" onClick={() => {
                        // iPhone Safari only allows copying straight from a tap, so the script is loaded first.
                        navigator.clipboard.writeText(script).then(() => toast("Script copied. Now paste it in Apps Script"),
                          () => toast("Tap inside the box, Select All, then Copy", "info"));
                      }}>Copy script</Button>
                    )}{" "}(it contains your private key).
                    {script && <Textarea readOnly value={script} onFocus={(e) => e.currentTarget.select()} className="mt-2 min-h-32 font-mono text-[11px]" />}
                  </li>
                  <li>Open <a className="text-pilot underline underline-offset-4" href="https://script.google.com/home/projects/create" target="_blank" rel="noreferrer">script.google.com</a> (signed in to the Gmail you want to send from). Delete the sample code, paste the script, and save.</li>
                  <li>On the left, click <b className="text-ink">Services +</b>, choose <b className="text-ink">Gmail API</b>, click <b className="text-ink">Add</b>.</li>
                  <li>At the top, choose the <b className="text-ink">authorize</b> function and click <b className="text-ink">Run</b>. Allow access. If Google says the app isn&apos;t verified, tap <b className="text-ink">Advanced</b> then <b className="text-ink">Go to (unsafe)</b>. It&apos;s your own script.</li>
                  <li>Click <b className="text-ink">Deploy → New deployment</b>, type <b className="text-ink">Web app</b>, Execute as <b className="text-ink">Me</b>, Who has access <b className="text-ink">Anyone</b>. Deploy and copy the <b className="text-ink">Web app URL</b>.</li>
                  <li>Paste it here and connect.</li>
                </ol>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <Input placeholder="https://script.google.com/macros/s/.../exec" value={scriptUrl} onChange={(e) => setScriptUrl(e.target.value)} />
                  <ActionButton label="Connect" working="Connecting" done="Connected" disabled={!scriptUrl.trim()}
                    onAction={async () => { const r = await post<{ address: string }>("/gmail/script/connect", { url: scriptUrl }); setGmailError(""); setData(await get<SettingsData>("/settings")); toast(`Gmail connected: ${r.address}`); }} />
                </div>
              </div>
              <details className="rounded-xl border border-line p-3">
                <summary className="cursor-pointer text-sm text-ink-2">Advanced: connect with a Google Cloud client ID and secret</summary>
                <div className="mt-3 space-y-3">
              <ol className="list-decimal space-y-1.5 pl-5 text-sm text-ink-2">
                <li>In Google Cloud Console, create a project and enable the Gmail API.</li>
                <li>OAuth consent screen: External, add yourself as a test user, then set publishing status to <b className="text-ink">In production</b>. In Testing mode Google expires access every 7 days. You&apos;ll see an &ldquo;unverified app&rdquo; warning; that&apos;s expected for a personal app.</li>
                <li>Create an OAuth client ID of type Web application with this redirect URI:
                  <code className="mt-1 block w-fit select-all rounded-md bg-night px-2 py-1 text-xs text-pilot">{data.gmail_redirect_uri}</code></li>
                <li>Paste the client ID and secret below, save, then connect.</li>
              </ol>
              {data.gmail_credentials && data.gmail_credentials.secret_length > 0 && (
                <p className="text-xs text-muted">
                  Saved secret: {data.gmail_credentials.secret_length} characters, starts <code className="text-ink-2">{data.gmail_credentials.secret_start}</code>, ends <code className="text-ink-2">…{data.gmail_credentials.secret_end}</code>. Google Cloud shows the ending of each client secret, so you can compare it there.
                </p>
              )}
              {gmailCheck && (
                <div role="status" className={`rounded-xl border px-3 py-2.5 text-sm ${gmailCheck.ok ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200" : "border-red-500/40 bg-red-500/10 text-ink-2"}`}>
                  {gmailCheck.message}
                </div>
              )}
              <div className="grid gap-3 md:grid-cols-2">
                <Field label="Client ID"><Input value={s("gmail.client_id")} onChange={(e) => setK("gmail.client_id", e.target.value)} /></Field>
                <Secret label="Client secret" set={Boolean(data.values["gmail.client_secret_set"])} value={secrets["gmail.client_secret"] ?? ""} onChange={(x) => setSecrets({ ...secrets, "gmail.client_secret": x })} />
              </div>
              <div className="flex flex-wrap gap-2">
                <ActionButton variant="secondary" label="Save" working="Saving" done="Saved" onAction={() => save(["gmail.client_id"], ["gmail.client_secret"])} />
                <ActionButton variant="secondary" label="Check ID and secret" working="Asking Google" done="Checked"
                  onAction={async () => { await save(["gmail.client_id"], ["gmail.client_secret"]); setGmailCheck(await post<{ ok: boolean; message: string }>("/gmail/check")); }} />
                <ActionButton label="Connect Gmail" working="Opening Google" done="Redirecting"
                  onAction={async () => { await save(["gmail.client_id"], ["gmail.client_secret"]); const r = await get<{ url: string }>("/gmail/connect"); window.location.href = r.url; }} />
              </div>
                </div>
              </details>
            </>
          )}
        </Section>

        <Section id="notifications" icon={<ShieldCheck size={16} />} title="Notifications" explain="Everything shows in the dashboard. Items that need you can also go to Telegram and your email.">
          <Toggle checked={b("notify.telegram_enabled")} onChange={(x) => setK("notify.telegram_enabled", x)} label="Telegram"
            hint="Create a bot with @BotFather, paste its token, send your bot any message, then click Find my chat." />
          <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
            <Secret label="Bot token" set={Boolean(data.values["notify.telegram_token_set"])} value={secrets["notify.telegram_token"] ?? ""} onChange={(x) => setSecrets({ ...secrets, "notify.telegram_token": x })} />
            <Field label="Chat ID"><Input value={s("notify.telegram_chat_id")} onChange={(e) => setK("notify.telegram_chat_id", e.target.value)} /></Field>
            <ActionButton variant="secondary" label="Find my chat" working="Looking" done="Found"
              onAction={async () => { await save([], ["notify.telegram_token"]); const r = await post<{ chat_id: string }>("/settings/telegram/find-chat"); setK("notify.telegram_chat_id", r.chat_id); }} />
          </div>
          <Toggle checked={b("notify.email_enabled")} onChange={(x) => setK("notify.email_enabled", x)} label="Email me too" hint="Sent to your connected Gmail address." />
          <div className="flex flex-wrap gap-2">
            <ActionButton label="Save notifications" working="Saving" done="Saved"
              onAction={() => save(["notify.telegram_enabled", "notify.telegram_chat_id", "notify.email_enabled"], ["notify.telegram_token"])} />
            <ActionButton variant="secondary" label="Send a test" working="Sending" done="Sent"
              onAction={async () => {
                const r = await post<{ deliveries: Record<string, string> }>("/settings/notify/test");
                const failed = Object.entries(r.deliveries).filter(([, x]) => x !== "sent");
                if (failed.length) throw new Error(failed.map(([k, x]) => `${k}: ${x}`).join("; "));
                announceChange();
              }} />
          </div>
        </Section>

        <Section id="security" icon={<KeyRound size={16} />} title="Sign-in security" explain="You're the only account. Add a second step so a leaked password isn't enough.">
          {profile?.totp_enabled ? (
            <div className="flex flex-wrap items-end gap-3">
              <Badge tone="go">Two-step sign-in is on</Badge>
              <Field label="Current code" className="w-36"><Input inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
              <ActionButton variant="danger" label="Turn off" working="Turning off" done="Off" onAction={async () => { await post("/auth/totp/disable", { code }); setCode(""); reloadProfile(); }} />
            </div>
          ) : totp ? (
            <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="space-y-3">
              <p className="text-sm text-ink-2">In your authenticator app (Google Authenticator, 1Password, Authy), add an account with this key, then enter the 6-digit code it shows.</p>
              <code className="block w-fit select-all rounded-md bg-night px-3 py-2 text-sm tracking-wider text-pilot">{totp.secret}</code>
              <div className="flex items-end gap-3">
                <Field label="Code" className="w-36"><Input inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
                <ActionButton label="Turn on" working="Checking" done="On" onAction={async () => { await post("/auth/totp/enable", { code }); setTotp(null); setCode(""); reloadProfile(); }} />
              </div>
            </motion.div>
          ) : (
            <Button onClick={async () => setTotp(await post<{ secret: string; uri: string }>("/auth/totp/start"))}>Set up two-step sign-in</Button>
          )}
          <div className="grid max-w-xl gap-3 border-t border-line-soft pt-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <Field label="Current password"><Input type="password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
            <Field label="New password"><Input type="password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
            <ActionButton variant="secondary" label="Change" working="Saving" done="Changed" disabled={!pw.current || pw.next.length < 10}
              onAction={async () => { await post("/auth/password", { current: pw.current, new: pw.next }); setPw({ current: "", next: "" }); }} />
          </div>
        </Section>

        <Section id="backup" icon={<Database size={16} />} title="Backups" explain="A copy of your database, saved to backend/data/backups on this computer.">
          <ActionButton label="Back up now" working="Backing up" done="Saved" onAction={async () => { const r = await post<{ file: string }>("/backup"); toast(`Saved ${r.file}`); reloadBackups(); }} />
          {backups?.length ? (
            <ul className="space-y-1 text-sm">
              {backups.slice(0, 5).map((x) => <li key={x.file} className="flex justify-between gap-4 text-ink-2"><span>{x.file}</span><span className="tnum text-faint">{x.kb} KB</span></li>)}
            </ul>
          ) : <p className="text-sm text-muted">No backups yet.</p>}
        </Section>
      </div>
    </div>
  );
}

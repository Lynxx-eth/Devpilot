export function money(n: number, currency = "USD", compact = false) {
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      maximumFractionDigits: compact || Number.isInteger(n) ? 0 : 2,
      notation: compact && Math.abs(n) >= 10000 ? "compact" : "standard",
    }).format(n);
  } catch {
    return `${currency} ${n.toFixed(0)}`;
  }
}

function toDate(iso: string) {
  // Backend sends naive UTC with a trailing Z; dates without time are local calendar days.
  return iso.length <= 10 ? new Date(iso + "T00:00:00") : new Date(iso);
}

export function ago(iso: string | null | undefined) {
  if (!iso) return "never";
  const s = Math.round((Date.now() - toDate(iso).getTime()) / 1000);
  if (s < 45) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h}h ago`;
  const d = Math.round(h / 24);
  if (d < 7) return d === 1 ? "yesterday" : `${d} days ago`;
  return shortDate(iso);
}

export function shortDate(iso: string | null | undefined) {
  if (!iso) return "";
  return toDate(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function longDate(iso: string | null | undefined) {
  if (!iso) return "";
  return toDate(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function pct(n: number | null | undefined) {
  return n == null ? "–" : `${Math.round(n * 100)}%`;
}

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

/** Turn audit-log actions into sentences a person would say. */
export function describeAudit(a: { actor: string; action: string; detail: Record<string, unknown> }) {
  const d = a.detail ?? {};
  const map: Record<string, string> = {
    "account.created": "You set up DevPilot",
    signed_in: "You signed in",
    "profile.updated": "You updated your profile",
    "portfolio.added": `You added "${d.title}" to your portfolio`,
    "lead.added": `You added ${d.company}`,
    "lead.imported": `You imported ${d.added} lead${d.added === 1 ? "" : "s"}`,
    "lead.updated": "You updated a lead",
    "lead.deleted": `You deleted ${d.company}`,
    "lead.researched": `DevPilot researched a website (score ${d.score})`,
    "outreach.drafted": `DevPilot drafted an email to ${d.lead}`,
    "message.approved": d.edited ? "You edited and approved an email" : "You approved an email",
    "message.rejected": "You discarded a draft",
    "message.sent": `Email sent to ${d.to}`,
    "reply.classified": `A reply came in (${String(d.intent ?? "").replace(/_/g, " ")})`,
    "reply.written": "You wrote a reply",
    "estimate.created": "A quote draft was created",
    "estimate.approved": "You approved a quote",
    "estimate.accepted": "A client accepted your quote",
    "estimate.declined": "A client declined your quote",
    "estimate.sent": "You sent a quote",
    "project.created": "A project workspace was created",
    "invoice.created": "You created an invoice",
    "totp.enabled": "You turned on two-step sign-in",
    "password.changed": "You changed your password",
  };
  return map[a.action] ?? a.action.replace(/[._]/g, " ");
}

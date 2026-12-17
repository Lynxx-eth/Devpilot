export type LeadStatus = "new" | "researched" | "qualified" | "contacted" | "replied" | "won" | "lost" | "opted_out";

export interface ScoreReason {
  points: number;
  reason: string;
}

export interface Analysis {
  id: number;
  url: string;
  title: string;
  description: string;
  signals: Record<string, unknown> & {
    https?: boolean;
    load_seconds?: number;
    page_kb?: number;
    mobile_viewport?: boolean;
    platform?: string;
    copyright_year?: number | null;
    emails?: string[];
    waitlist?: boolean;
    has_referral?: boolean;
    web3?: boolean;
    has_app_link?: boolean;
    has_docs?: boolean;
  };
  opportunities: string[];
  summary: string;
  error: string;
  created_at: string;
}

export interface Lead {
  id: number;
  company: string;
  contact_name: string;
  email: string;
  website: string;
  domain: string;
  country: string;
  industry: string;
  kind: "client" | "agency";
  source: string;
  source_detail: string;
  socials: { x?: string; telegram?: string; discord?: string; facebook?: string; instagram?: string } | null;
  phone: string | null;
  address: string | null;
  maps_url: string | null;
  place: { provider?: "google" | "osm"; category?: string; rating?: number | null; reviews?: number } | null;
  details: LeadDetails | null;
  status: LeadStatus;
  score: number;
  score_reasons: ScoreReason[];
  notes: string;
  created_at: string;
  updated_at: string;
  researched_at: string | null;
  analysis?: Analysis | null;
  messages?: Message[];
}

export interface AutopilotRun {
  state: "running" | "done" | "failed";
  started?: string;
  finished?: string;
  error?: string;
  sources?: Record<string, {
    found: number; error?: string; provider?: string; no_website?: number; warning?: string;
    searched?: string[]; boards?: Record<string, number | string>;
  }>;
  to_call?: number;
  to_apply?: number;
  added?: number;
  researched?: number;
  qualified?: number;
  drafted?: number;
  to_dm?: number;
  failed_research?: number;
  stopped_early?: string;
}

export interface AutopilotStatus {
  running: boolean;
  last_run: AutopilotRun | null;
  sources: { key: string; label: string; explain: string; leads: number }[];
  pasted_leads: number;
  local: {
    categories: { key: string; label: string }[];
    category: string;
    area: string;
    radius_km: number;
    google_key_set: boolean;
    auto_areas: string[];
    auto_categories: string[];
    per_run: number;
  };
}

export interface PolicyCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface Message {
  id: number;
  conversation_id: number | null;
  lead_id: number | null;
  direction: "in" | "out";
  kind: "outreach" | "followup" | "reply" | "inbound";
  to_email: string;
  from_email: string;
  subject: string;
  body: string;
  status: "draft" | "needs_review" | "approved" | "scheduled" | "sent" | "failed" | "received" | "cancelled";
  ai_generated: boolean;
  ai_provider: string;
  intent: string;
  confidence: number;
  policy: { allowed?: boolean; checks?: PolicyCheck[]; reason?: string; summary?: string; auto_sent?: boolean };
  sent_at: string | null;
  created_at: string;
  error: string;
  follow_up_step: number;
  company?: string;
}

export interface Approval {
  id: number;
  kind: "message" | "quote";
  ref_id: number;
  title: string;
  reason: string;
  status: string;
  created_at: string;
  message?: Message | null;
  inbound?: Message | null;
  estimate?: Estimate | null;
  company?: string;
}

export interface Conversation {
  id: number;
  lead_id: number | null;
  subject: string;
  counterpart_email: string;
  status: "open" | "waiting" | "needs_you" | "closed";
  last_message_at: string;
  company: string;
  contact?: string;
  last_snippet?: string;
  count?: number;
  messages?: Message[];
  lead?: Lead | null;
  intents?: Record<string, string>;
}

export interface EstimateItem {
  name: string;
  hours: number;
  note: string;
}

export interface Tier {
  price: number;
  explain: string;
}

export interface Estimate {
  id: number;
  lead_id: number | null;
  title: string;
  brief: string;
  items: EstimateItem[];
  hourly_rate: number;
  expenses: number;
  risk: "low" | "medium" | "high";
  contingency_pct: number;
  breakdown: {
    base_hours: number;
    adjusted_hours: number;
    risk_multiplier: number;
    weeks: number;
    effective_rate: number;
    tiers: { competitive: Tier; recommended: Tier; premium: Tier };
  };
  rationale: string;
  status: "draft" | "approved" | "sent" | "accepted" | "declined";
  approved_price: number | null;
  approved_weeks: number | null;
  company: string;
  created_at: string;
}

export interface Task {
  id: number;
  project_id: number;
  phase: "requirements" | "build" | "quality";
  title: string;
  done: boolean;
  milestone: string;
  position: number;
}

export interface Project {
  id: number;
  name: string;
  lead_id: number | null;
  estimate_id: number | null;
  status: "planning" | "active" | "review" | "done" | "paused";
  budget: number;
  start_date: string | null;
  due_date: string | null;
  notes: string;
  company: string;
  tasks_total: number;
  tasks_done: number;
  tasks?: Task[];
  invoices?: Invoice[];
  changes?: ChangeRequest[];
}

export interface ChangeRequest {
  id: number;
  project_id: number;
  title: string;
  description: string;
  hours: number;
  price: number;
  extra_days: number;
  status: "proposed" | "approved" | "rejected";
  decided_at: string | null;
  created_at: string;
}

export interface Invoice {
  id: number;
  project_id: number | null;
  number: string;
  amount: number;
  status: "draft" | "sent" | "paid";
  issued_on: string | null;
  paid_on: string | null;
  note: string;
  project?: string;
}

export interface Expense {
  id: number;
  spent_on: string;
  category: string;
  amount: number;
  note: string;
  project_id: number | null;
}

export interface Notification {
  id: number;
  title: string;
  body: string;
  level: "info" | "action" | "success" | "warning";
  link: string;
  read: boolean;
  deliveries: Record<string, string>;
  created_at: string;
}

export interface AuditEntry {
  id: number;
  actor: "owner" | "system" | "ai";
  action: string;
  entity: string;
  entity_id: number | null;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface Profile {
  name: string;
  email: string;
  headline: string;
  bio: string;
  skills: string[];
  writing_style: string;
  timezone: string;
  currency: string;
  hourly_rate: number;
  weekly_capacity_hours: number;
  availability: string;
  totp_enabled: boolean;
}

export interface Service {
  id: number;
  name: string;
  description: string;
  price_from: number;
  price_to: number;
  typical_hours: number;
  active: boolean;
}

export interface PortfolioEntry {
  id: number;
  title: string;
  summary: string;
  contribution: string;
  technologies: string[];
  industry: string;
  url: string;
  image_url: string;
  verified: boolean;
}

/** Extra facts for job posts and tokens found by Autopilot. */
export type LeadDetails =
  | {
      type: "job"; board: string; title: string; post_url: string; apply_url: string; salary: string;
      location: string; job_type: string; contract: boolean; web3: boolean; matched: string[]; posted: string;
    }
  | {
      type: "token"; chain: string; symbol: string; address: string; liquidity: number; market_cap: number;
      boosts: number; age_days: number | null; post_url: string;
    }
  | { type?: undefined };

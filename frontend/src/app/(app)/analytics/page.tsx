"use client";

import { BarList, GroupedBars, SERIES } from "@/components/charts";
import { NumberPop, Skeleton } from "@/components/motion/effects";
import { Card, CardHead, PageHeader } from "@/components/ui";
import { money, pct } from "@/lib/format";
import { useData } from "@/lib/use-data";

interface Analytics {
  funnel: { stage: string; count: number }[];
  rates: { reply_rate: number | null; win_rate: number | null };
  money: { month: string; revenue: number; expenses: number }[];
  outstanding: number;
  sources: { source: string; count: number }[];
  intents: { intent: string; label: string; count: number }[];
  replies: { auto: number; by_you: number };
  ai_usage: { day: string; cost: number; calls: number }[];
  ai_budget: { today: number; month: number; daily_budget: number; monthly_budget: number; provider: string };
  ai_calls: number;
}

const monthLabel = (m: string) => new Date(m + "T00:00:00").toLocaleDateString(undefined, { month: "short" });

export default function AnalyticsPage() {
  const { data: d } = useData<Analytics>("/analytics");
  if (!d) return <div><PageHeader title="Analytics" explain="How your pipeline converts and where the money goes." /><div className="grid gap-5 lg:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-72 rounded-2xl" />)}</div></div>;
  const totalReplies = d.replies.auto + d.replies.by_you;
  return (
    <div>
      <PageHeader title="Analytics" explain="How your pipeline converts and where the money goes. Every number comes from your own records." />
      <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Card className="p-5"><p className="text-sm text-ink-2">Reply rate</p><p className="title-cut mt-2 text-[28px] font-semibold">{pct(d.rates.reply_rate)}</p><p className="mt-2 text-xs text-muted">Contacted leads who wrote back</p></Card>
        <Card className="p-5"><p className="text-sm text-ink-2">Win rate</p><p className="title-cut mt-2 text-[28px] font-semibold">{pct(d.rates.win_rate)}</p><p className="mt-2 text-xs text-muted">Won out of all won or lost leads</p></Card>
        <Card className="p-5"><p className="text-sm text-ink-2">Replies sent automatically</p><p className="title-cut mt-2 text-[28px] font-semibold"><NumberPop value={d.replies.auto} /></p><p className="mt-2 text-xs text-muted">{totalReplies ? `Out of ${totalReplies} replies; the rest were yours` : "Routine replies that passed every safety check"}</p></Card>
        <Card className="p-5"><p className="text-sm text-ink-2">AI spend this month</p><p className="title-cut mt-2 text-[28px] font-semibold tnum">${d.ai_budget.month.toFixed(2)}</p><p className="mt-2 text-xs text-muted">Of your ${d.ai_budget.monthly_budget.toFixed(2)} cap, {d.ai_calls} calls in total</p></Card>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title="Pipeline funnel" explain="How many leads reached each stage. Qualified means a score of 50 or more." />
          <div className="px-5 pb-5"><BarList rows={d.funnel.map((f) => ({ label: f.stage, value: f.count }))} /></div>
        </Card>
        <Card>
          <CardHead title="Paid vs spent" explain={`Last 6 months. ${d.outstanding ? `${money(d.outstanding)} is invoiced but not paid yet.` : "No unpaid invoices."}`} />
          <div className="px-5 pb-5">
            <GroupedBars data={d.money} x="month" xLabel={monthLabel} format={(n) => money(n, "USD", true)}
              series={[{ key: "revenue", label: "Paid to you" }, { key: "expenses", label: "Spent" }]} />
          </div>
        </Card>
        <Card>
          <CardHead title="What clients write about" explain="How DevPilot classified incoming replies." />
          <div className="px-5 pb-5">
            {d.intents.length ? <BarList color={SERIES[2]} rows={d.intents.sort((a, b) => b.count - a.count).map((i) => ({ label: i.label, value: i.count }))} />
              : <p className="py-6 text-sm text-muted">No replies yet.</p>}
          </div>
        </Card>
        <Card>
          <CardHead title="Where leads come from" explain="Added by hand, imported from CSV, or found on a website." />
          <div className="px-5 pb-5">
            {d.sources.length ? <BarList rows={d.sources.map((s) => ({ label: s.source === "csv" ? "CSV import" : s.source === "manual" ? "Added by hand" : s.source, value: s.count }))} />
              : <p className="py-6 text-sm text-muted">No leads yet.</p>}
          </div>
        </Card>
      </div>
    </div>
  );
}

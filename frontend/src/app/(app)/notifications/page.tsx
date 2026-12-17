"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, Bell, CheckCircle2, Info, RotateCw } from "lucide-react";
import { ActionButton, Button } from "@/components/motion/controls";
import { Reveal, Skeleton } from "@/components/motion/effects";
import { Card, Empty, PageHeader } from "@/components/ui";
import { post } from "@/lib/api";
import { ago, cx } from "@/lib/format";
import type { Notification } from "@/lib/types";
import { announceChange, useData } from "@/lib/use-data";

const LEVEL = {
  action: { icon: Bell, cls: "bg-amber/15 text-amber" },
  warning: { icon: AlertTriangle, cls: "bg-stop/15 text-stop" },
  success: { icon: CheckCircle2, cls: "bg-go/15 text-go" },
  info: { icon: Info, cls: "bg-line text-ink-2" },
};

export default function NotificationsPage() {
  const { data, setData, loading } = useData<{ items: Notification[]; unread: number }>("/notifications", { listen: true });
  const markAll = async () => {
    await post("/notifications/read-all");
    setData((d) => d && { unread: 0, items: d.items.map((n) => ({ ...n, read: true })) });
    announceChange();
  };
  return (
    <div>
      <PageHeader title="Notifications" explain="Everything DevPilot told you about. Items that need you are also sent to Telegram and email if you turned those on."
        actions={data?.unread ? <ActionButton variant="secondary" label="Mark all as read" working="Marking" done="Done" onAction={markAll} /> : undefined} />
      <Card className="overflow-hidden">
        <Reveal ready={!loading} skeleton={<div className="space-y-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div>}>
          {!data?.items.length ? (
            <Empty icon={<Bell size={22} />} title="No notifications" body="You'll be told when a reply needs you, a follow-up is due or a quote is accepted." />
          ) : (
            <ul>
              <AnimatePresence initial={false}>
                {data.items.map((n) => {
                  const L = LEVEL[n.level] ?? LEVEL.info;
                  const failed = Object.entries(n.deliveries ?? {}).filter(([, v]) => v.startsWith("failed"));
                  return (
                    <motion.li key={n.id} layout className={cx("flex items-start gap-4 border-b border-line-soft px-5 py-4 last:border-0", !n.read && "bg-signal/[0.04]")}>
                      <span className={cx("grid size-8 shrink-0 place-items-center rounded-full", L.cls)}><L.icon size={15} /></span>
                      <div className="min-w-0 flex-1">
                        <p className="flex items-center gap-2 font-medium text-ink">{!n.read && <span className="size-1.5 rounded-full bg-signal" aria-label="Unread" />}{n.title}</p>
                        {n.body && <p className="mt-0.5 text-sm text-muted">{n.body}</p>}
                        <p className="mt-1.5 text-xs text-faint">
                          {ago(n.created_at)}
                          {Object.entries(n.deliveries ?? {}).map(([ch, v]) => (
                            <span key={ch} className={cx("ml-3", v === "sent" ? "text-go" : "text-stop")}>{ch === "telegram" ? "Telegram" : "Email"}: {v === "sent" ? "delivered" : v.replace("failed: ", "failed, ")}</span>
                          ))}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        {failed.length > 0 && (
                          <Button size="sm" variant="ghost" onClick={async () => { const r = await post<Notification>(`/notifications/${n.id}/resend`); setData((d) => d && { ...d, items: d.items.map((x) => (x.id === n.id ? r : x)) }); }}>
                            <RotateCw size={13} />Resend
                          </Button>
                        )}
                        {n.link && (
                          <Link href={n.link} onClick={() => post(`/notifications/${n.id}/read`).then(announceChange)} className="nudge-link flex items-center gap-1 rounded-md px-2 py-1 text-sm text-[#8fb0ff] hover:bg-raised">
                            Open <ArrowRight size={14} />
                          </Link>
                        )}
                      </div>
                    </motion.li>
                  );
                })}
              </AnimatePresence>
            </ul>
          )}
        </Reveal>
      </Card>
    </div>
  );
}

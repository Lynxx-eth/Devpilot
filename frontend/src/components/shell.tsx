"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BarChart3, Radar, Bell, Briefcase, Calculator, CircleDollarSign, Inbox, LayoutDashboard, LogOut, Menu, MessagesSquare,
  Send, Settings, UserRound, Users, X,
} from "lucide-react";
import { get, post } from "@/lib/api";
import { cx } from "@/lib/format";
import { useData } from "@/lib/use-data";
import { Logo } from "./logo";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/approvals", label: "Needs you", icon: Inbox, count: "approvals" as const },
  { href: "/discover", label: "Find clients", icon: Radar },
  { href: "/leads", label: "Leads", icon: Users },
  { href: "/outreach", label: "Outreach", icon: Send },
  { href: "/conversations", label: "Conversations", icon: MessagesSquare, count: "conversations" as const },
  { href: "/pricing", label: "Pricing", icon: Calculator },
  { href: "/projects", label: "Projects", icon: Briefcase },
  { href: "/money", label: "Money", icon: CircleDollarSign },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
];
const NAV_BOTTOM = [
  { href: "/notifications", label: "Notifications", icon: Bell, count: "notifications" as const },
  { href: "/profile", label: "Profile & portfolio", icon: UserRound },
  { href: "/settings", label: "Settings", icon: Settings },
];

interface Counts {
  metrics: { needs_you: number };
  system: { conversations_need_you: number };
  owner: string;
}

function NavLink({ item, active, count, onNavigate }: {
  item: (typeof NAV)[number] | (typeof NAV_BOTTOM)[number];
  active: boolean;
  count?: number;
  onNavigate?: () => void;
}) {
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cx(
        "relative flex h-9 items-center gap-3 rounded-lg px-3 text-[14px] transition-colors",
        active ? "text-ink" : "text-muted hover:text-ink",
      )}
    >
      {active && (
        <motion.span layoutId="nav-active" className="absolute inset-0 rounded-lg bg-signal/15 ring-1 ring-inset ring-signal/25"
          transition={{ type: "spring", stiffness: 500, damping: 38 }} />
      )}
      <Icon size={17} className={cx("relative", active && "text-[#8fb0ff]")} />
      <span className="relative flex-1">{item.label}</span>
      {!!count && (
        <motion.span key={count} initial={{ scale: 0.5 }} animate={{ scale: 1 }}
          className="tnum relative grid h-5 min-w-5 place-items-center rounded-full bg-amber px-1.5 text-[11px] font-semibold text-night">
          {count}
        </motion.span>
      )}
    </Link>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const { data } = useData<Counts>(ready ? "/dashboard" : null, { listen: true });
  const { data: notes } = useData<{ unread: number }>(ready ? "/notifications" : null, { listen: true });

  useEffect(() => {
    get<{ needs_setup: boolean; signed_in: boolean }>("/auth/status")
      .then((s) => {
        if (s.needs_setup) router.replace("/setup");
        else if (!s.signed_in) router.replace("/login");
        else setReady(true);
      })
      .catch(() => setReady(true));
  }, [router]);

  useEffect(() => setMobileOpen(false), [path]);

  const counts = {
    approvals: data?.metrics.needs_you ?? 0,
    conversations: data?.system.conversations_need_you ?? 0,
    notifications: notes?.unread ?? 0,
  };
  const isActive = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));

  const nav = (
    <nav className="flex h-full flex-col gap-6 p-3">
      <Link href="/" className="flex items-center gap-2.5 px-2 pt-2">
        <Logo />
        <span className="title-cut text-[17px] font-semibold tracking-tight">DevPilot</span>
      </Link>
      <div className="flex flex-col gap-0.5">
        {NAV.map((n) => (
          <NavLink key={n.href} item={n} active={isActive(n.href)} count={"count" in n && n.count ? counts[n.count] : 0} />
        ))}
      </div>
      <div className="mt-auto flex flex-col gap-0.5">
        {NAV_BOTTOM.map((n) => (
          <NavLink key={n.href} item={n} active={isActive(n.href)} count={"count" in n && n.count ? counts[n.count] : 0} />
        ))}
        <div className="mt-3 flex items-center justify-between rounded-lg border border-line-soft px-3 py-2">
          <div className="min-w-0">
            <p className="truncate text-sm text-ink">{data?.owner || "Owner"}</p>
            <p className="text-xs text-faint">Only you can sign in</p>
          </div>
          <button
            onClick={async () => {
              await post("/auth/logout");
              router.replace("/login");
            }}
            className="rounded-md p-1.5 text-muted hover:bg-raised hover:text-ink"
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut size={16} />
          </button>
        </div>
      </div>
    </nav>
  );

  if (!ready) {
    return (
      <div className="grid min-h-screen place-items-center">
        <Logo size={36} className="animate-pulse" />
      </div>
    );
  }

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-[244px] shrink-0 border-r border-line-soft bg-panel/60 lg:block">{nav}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-night/70" onClick={() => setMobileOpen(false)} />
          <motion.aside initial={{ x: -260 }} animate={{ x: 0 }} className="absolute left-0 top-0 h-full w-[260px] border-r border-line bg-panel">
            {nav}
          </motion.aside>
        </div>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-3 border-b border-line-soft px-4 py-3 lg:hidden">
          <button onClick={() => setMobileOpen((o) => !o)} aria-label="Open menu" className="rounded-md p-1.5 text-ink-2 hover:bg-raised">
            {mobileOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
          <Logo size={22} />
          <span className="font-semibold">DevPilot</span>
        </div>
        <main className="mx-auto w-full max-w-[1320px] px-5 py-7 md:px-8 md:py-9">{children}</main>
      </div>
    </div>
  );
}

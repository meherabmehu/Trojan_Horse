"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  ChevronDown,
  Home,
  LayoutDashboard,
  LogOut,
  Map,
  Menu,
  MessageSquare,
  Moon,
  Package,
  Route,
  Settings,
  Sparkles,
  Sun,
  Trash2,
  Truck,
  Users,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Assistant } from "@/components/Assistant";
import { Wordmark } from "@/components/Logo";
import { useRealtime, useRealtimeStatus, disconnectRealtime } from "@/hooks/useRealtime";
import { HOME_FOR, ROLE_LABEL, type Role, type User, api, logout, session } from "@/lib/api";
import { cn, initials, timeAgo } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  icon: React.ElementType;
}

const NAV: Record<Role, NavItem[]> = {
  HOUSE_OWNER: [
    { href: "/my-bin", label: "My Bin", icon: Home },
    { href: "/my-bin/history", label: "History", icon: Activity },
    { href: "/my-bin/report", label: "Report an Issue", icon: MessageSquare },
  ],
  VAN_DRIVER: [
    { href: "/driver", label: "Today's Run", icon: Route },
    { href: "/driver/history", label: "My Trips", icon: Activity },
  ],
  STS_MANAGER: [
    { href: "/station", label: "Control Room", icon: LayoutDashboard },
    { href: "/station/inbound", label: "Inbound Vans", icon: Package },
    { href: "/station/dispatch", label: "Truck Requests", icon: Truck },
    { href: "/station/forecast", label: "Forecast", icon: Sparkles },
  ],
  LANDFILL_MANAGER: [
    { href: "/landfill", label: "Command Centre", icon: LayoutDashboard },
    { href: "/landfill/dispatch", label: "Dispatch", icon: Truck },
    { href: "/landfill/map", label: "Live Map", icon: Map },
    { href: "/landfill/trips", label: "Haul Log", icon: Activity },
  ],
  AREA_HEAD: [
    { href: "/area", label: "Area Overview", icon: LayoutDashboard },
    { href: "/area/fleet", label: "Stations & Vans", icon: Truck },
    { href: "/area/flagged", label: "Flagged Trips", icon: AlertTriangle },
    { href: "/area/complaints", label: "Complaints", icon: MessageSquare },
  ],
  ADMIN: [
    { href: "/admin", label: "City Dashboard", icon: LayoutDashboard },
    { href: "/admin/ask", label: "Ask the Data", icon: Sparkles },
    { href: "/admin/registry", label: "Registry", icon: Building2 },
    { href: "/admin/people", label: "People", icon: Users },
    { href: "/admin/anomalies", label: "Anomaly Centre", icon: AlertTriangle },
    { href: "/admin/custody", label: "Custody Audit", icon: Trash2 },
    { href: "/admin/analytics", label: "Analytics", icon: BarChart3 },
  ],
};

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [dark, setDark] = useState(false);

  useEffect(() => {
    const u = session.user;
    if (!u) {
      router.replace("/login");
      return;
    }
    setUser(u);
    setReady(true);
    setDark(document.documentElement.classList.contains("dark"));
  }, [router]);

  useEffect(() => setNavOpen(false), [pathname]);

  const toggleTheme = useCallback(() => {
    const next = !document.documentElement.classList.contains("dark");
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("nirmol.theme", next ? "dark" : "light");
    setDark(next);
  }, []);

  const signOut = useCallback(async () => {
    disconnectRealtime();
    await logout();
    router.replace("/login");
  }, [router]);

  if (!ready || !user) {
    return (
      <div className="grid min-h-screen place-items-center">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
          <p className="text-xs text-muted">Loading your workspace…</p>
        </div>
      </div>
    );
  }

  const items = NAV[user.role] ?? [];

  return (
    <div className="flex min-h-screen">
      {/* ---------------------------------------------------- sidebar */}
      <AnimatePresence>
        {navOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setNavOpen(false)}
            className="fixed inset-0 z-40 bg-ink-950/50 backdrop-blur-sm lg:hidden"
          />
        )}
      </AnimatePresence>

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r surface transition-transform duration-300 ease-spring lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
          navOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex h-16 items-center justify-between border-b px-4">
          <Link href={HOME_FOR[user.role]} aria-label="Nirmol home">
            <Wordmark />
          </Link>
          <button
            onClick={() => setNavOpen(false)}
            className="rounded-lg p-1.5 text-muted lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="scroll-thin flex-1 space-y-0.5 overflow-y-auto p-3" aria-label="Main">
          {items.map((item) => {
            const active =
              pathname === item.href ||
              (item.href !== HOME_FOR[user.role] && pathname.startsWith(`${item.href}/`));
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors",
                  active
                    ? "bg-brand-50 font-semibold text-brand-700 dark:bg-brand-500/10 dark:text-brand-300"
                    : "text-muted hover:surface-2 hover:text-[rgb(var(--text))]",
                )}
              >
                {active && (
                  <motion.span
                    layoutId="nav-active"
                    className="absolute left-0 h-6 w-1 rounded-r-full bg-brand-500"
                    transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
                  />
                )}
                <item.icon className="h-[18px] w-[18px] shrink-0" />
                <span className="truncate">{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="border-t p-3">
          <ConnectionPill />
          <div className="mt-2 flex items-center gap-2.5 rounded-xl surface-2 px-3 py-2.5">
            <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-brand-600 text-[11px] font-bold text-white">
              {initials(user.full_name)}
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-semibold">{user.full_name}</p>
              <p className="truncate text-[10px] text-muted">{ROLE_LABEL[user.role]}</p>
            </div>
          </div>
        </div>
      </aside>

      {/* ------------------------------------------------------- main */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b surface/80 px-4 backdrop-blur-xl sm:px-6">
          <button
            onClick={() => setNavOpen(true)}
            className="rounded-lg p-2 text-muted transition hover:surface-2 lg:hidden"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>

          <div className="min-w-0 flex-1">
            <h1 className="truncate text-sm font-bold tracking-tight">
              {items.find((i) => pathname === i.href)?.label ?? "Nirmol"}
            </h1>
          </div>

          <NotificationBell />

          <button
            onClick={toggleTheme}
            className="rounded-lg p-2 text-muted transition hover:surface-2 hover:text-[rgb(var(--text))]"
            aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
          >
            {dark ? <Sun className="h-[18px] w-[18px]" /> : <Moon className="h-[18px] w-[18px]" />}
          </button>

          <button
            onClick={signOut}
            className="rounded-lg p-2 text-muted transition hover:surface-2 hover:text-signal-critical"
            aria-label="Sign out"
          >
            <LogOut className="h-[18px] w-[18px]" />
          </button>
        </header>

        <main id="main" className="flex-1 p-4 sm:p-6">
          {children}
        </main>
      </div>

      <Assistant role={user.role} />
    </div>
  );
}

/* ------------------------------------------------------------ sub-widgets */

function ConnectionPill() {
  const status = useRealtimeStatus();
  const map = {
    connected: { label: "Live", cls: "text-brand-600 dark:text-brand-400", Icon: Wifi },
    connecting: { label: "Connecting", cls: "text-muted", Icon: Wifi },
    reconnecting: { label: "Reconnecting", cls: "text-signal-medium", Icon: WifiOff },
    disconnected: { label: "Offline", cls: "text-signal-critical", Icon: WifiOff },
  }[status];

  return (
    <div className="flex items-center gap-2 px-3 py-1.5 text-[11px] font-semibold">
      <span className="relative flex h-2 w-2">
        {status === "connected" && (
          <span className="absolute inline-flex h-full w-full animate-pulse-ring rounded-full bg-brand-500" />
        )}
        <span
          className={cn(
            "relative h-2 w-2 rounded-full",
            status === "connected"
              ? "bg-brand-500"
              : status === "disconnected"
                ? "bg-signal-critical"
                : "bg-signal-medium",
          )}
        />
      </span>
      <span className={map.cls}>{map.label}</span>
    </div>
  );
}

interface Notice {
  id: string;
  title: string;
  body?: string | null;
  is_read: boolean;
  created_at: string;
  severity: string;
}

function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Notice[]>([]);
  const [unread, setUnread] = useState(0);

  const load = useCallback(async () => {
    try {
      const data = await api.get<Notice[]>("/notifications?limit=25");
      setItems(data);
      setUnread(data.filter((n) => !n.is_read).length);
    } catch {
      /* the bell is non-critical */
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 90_000);
    return () => clearInterval(id);
  }, [load]);

  useRealtime(["notification.new"], () => load());

  const markRead = async () => {
    try {
      await api.post("/notifications/read");
      setUnread(0);
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })));
    } catch {
      /* ignore */
    }
  };

  return (
    <div className="relative">
      <button
        onClick={() => {
          setOpen((o) => !o);
          if (!open && unread) markRead();
        }}
        className="relative rounded-lg p-2 text-muted transition hover:surface-2 hover:text-[rgb(var(--text))]"
        aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}
      >
        <Bell className="h-[18px] w-[18px]" />
        {unread > 0 && (
          <span className="absolute right-1 top-1 grid h-4 min-w-4 place-items-center rounded-full bg-signal-critical px-1 text-[9px] font-bold text-white">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      <AnimatePresence>
        {open && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
            <motion.div
              initial={{ opacity: 0, y: -6, scale: 0.97 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -6, scale: 0.97 }}
              transition={{ duration: 0.18 }}
              className="absolute right-0 z-50 mt-2 w-[min(22rem,calc(100vw-2rem))] card shadow-lift"
            >
              <div className="border-b px-4 py-3">
                <p className="text-sm font-bold">Notifications</p>
              </div>
              <div className="scroll-thin max-h-80 overflow-y-auto">
                {items.length === 0 ? (
                  <p className="px-4 py-8 text-center text-xs text-muted">
                    Nothing yet. Updates appear here the moment they happen.
                  </p>
                ) : (
                  items.map((n) => (
                    <div key={n.id} className="border-b px-4 py-3 last:border-0">
                      <div className="flex items-start gap-2">
                        {!n.is_read && (
                          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" />
                        )}
                        <div className="min-w-0">
                          <p className="text-xs font-semibold">{n.title}</p>
                          {n.body && <p className="mt-0.5 text-xs text-muted">{n.body}</p>}
                          <p className="mt-1 text-[10px] text-muted">{timeAgo(n.created_at)}</p>
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </div>
  );
}

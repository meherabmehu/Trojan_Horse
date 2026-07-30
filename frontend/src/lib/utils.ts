import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/* ------------------------------------------------------------- formatting */

export function kg(value: number | null | undefined, digits = 1): string {
  const n = Number(value ?? 0);
  if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toFixed(2)} kt`;
  if (Math.abs(n) >= 1000) return `${(n / 1000).toFixed(digits)} t`;
  return `${n.toFixed(digits)} kg`;
}

export function num(value: number | null | undefined, digits = 0): string {
  return Number(value ?? 0).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function pct(value: number | null | undefined, digits = 0): string {
  return `${Number(value ?? 0).toFixed(digits)}%`;
}

export function bdt(value: number | null | undefined): string {
  const n = Number(value ?? 0);
  if (n >= 100000) return `৳${(n / 100000).toFixed(2)}L`;
  if (n >= 1000) return `৳${(n / 1000).toFixed(1)}k`;
  return `৳${n.toFixed(0)}`;
}

export function litres(value: number | null | undefined): string {
  const n = Number(value ?? 0);
  return n >= 1000 ? `${(n / 1000).toFixed(2)}k L` : `${n.toFixed(1)} L`;
}

export function duration(minutes: number | null | undefined): string {
  const m = Math.max(0, Math.round(Number(minutes ?? 0)));
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  const rest = m % 60;
  if (h < 24) return rest ? `${h}h ${rest}m` : `${h}h`;
  const d = Math.floor(h / 24);
  return `${d}d ${h % 24}h`;
}

export function hours(value: number | null | undefined): string {
  const h = Number(value ?? 0);
  if (h < 1) return `${Math.round(h * 60)} min`;
  return `${h.toFixed(1)} h`;
}

export function timeAgo(iso: string | Date | null | undefined): string {
  if (!iso) return "—";
  const then = typeof iso === "string" ? new Date(ensureUtc(iso)) : iso;
  const seconds = Math.floor((Date.now() - then.getTime()) / 1000);
  if (seconds < 45) return "just now";
  if (seconds < 90) return "a minute ago";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const h = Math.floor(minutes / 60);
  if (h < 24) return `${h}h ago`;
  const d = Math.floor(h / 24);
  if (d < 30) return `${d}d ago`;
  return then.toLocaleDateString();
}

export function clockTime(iso: string | Date | null | undefined): string {
  if (!iso) return "—";
  const d = typeof iso === "string" ? new Date(ensureUtc(iso)) : iso;
  return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function dateLabel(iso: string | Date | null | undefined): string {
  if (!iso) return "—";
  const d = typeof iso === "string" ? new Date(ensureUtc(iso)) : iso;
  return d.toLocaleDateString([], { day: "numeric", month: "short" });
}

/** The API emits UTC; some serialisers omit the trailing Z. */
function ensureUtc(iso: string): string {
  return /[Z+]|-\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
}

/* ---------------------------------------------------------------- severity */

export type Severity = "INFO" | "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export const severityStyle: Record<Severity, string> = {
  INFO: "bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25",
  LOW: "bg-teal-50 text-teal-700 ring-teal-600/20 dark:bg-teal-500/10 dark:text-teal-300 dark:ring-teal-400/25",
  MEDIUM:
    "bg-amber-50 text-amber-800 ring-amber-600/25 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/25",
  HIGH: "bg-orange-50 text-orange-800 ring-orange-600/25 dark:bg-orange-500/10 dark:text-orange-300 dark:ring-orange-400/25",
  CRITICAL:
    "bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25",
};

/** Colour a fill percentage: green when healthy, red when about to overflow. */
export function fillTone(pct: number): { bar: string; text: string; ring: string } {
  if (pct >= 95)
    return { bar: "bg-signal-critical", text: "text-signal-critical", ring: "ring-red-500/25" };
  if (pct >= 80)
    return { bar: "bg-signal-high", text: "text-signal-high", ring: "ring-orange-500/25" };
  if (pct >= 60)
    return { bar: "bg-signal-medium", text: "text-signal-medium", ring: "ring-amber-500/25" };
  return { bar: "bg-brand-500", text: "text-brand-600", ring: "ring-brand-500/25" };
}

export const statusStyle: Record<string, string> = {
  IDLE: "bg-ink-100 text-ink-700 ring-ink-500/20 dark:bg-ink-500/10 dark:text-ink-300 dark:ring-ink-400/20",
  COLLECTING:
    "bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25",
  RETURNING:
    "bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25",
  UNLOADING:
    "bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25",
  MAINTENANCE:
    "bg-ink-100 text-ink-600 ring-ink-500/20 dark:bg-ink-500/10 dark:text-ink-400 dark:ring-ink-400/20",
  DISPATCHED:
    "bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25",
  AT_STS:
    "bg-amber-50 text-amber-800 ring-amber-600/25 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/25",
  LOADING:
    "bg-amber-50 text-amber-800 ring-amber-600/25 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/25",
  LOADED:
    "bg-amber-50 text-amber-800 ring-amber-600/25 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/25",
  MOVING:
    "bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25",
  DEPARTED_STS:
    "bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25",
  AT_LANDFILL:
    "bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25",
  RECEIVED:
    "bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25",
  COMPLETED:
    "bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25",
  CONFIRMED:
    "bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25",
  FLAGGED:
    "bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25",
  PENDING:
    "bg-amber-50 text-amber-800 ring-amber-600/25 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/25",
  CLAIMED:
    "bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25",
  ACTIVE:
    "bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25",
  AWAITING_CONFIRMATION:
    "bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25",
  CANCELLED:
    "bg-ink-100 text-ink-600 ring-ink-500/20 dark:bg-ink-500/10 dark:text-ink-400 dark:ring-ink-400/20",
  EXPIRED:
    "bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25",
};

export const priorityStyle: Record<string, string> = {
  LOW: "bg-ink-100 text-ink-600 ring-ink-500/20 dark:bg-ink-500/10 dark:text-ink-400 dark:ring-ink-400/20",
  NORMAL:
    "bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25",
  HIGH: "bg-orange-50 text-orange-800 ring-orange-600/25 dark:bg-orange-500/10 dark:text-orange-300 dark:ring-orange-400/25",
  URGENT:
    "bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25",
};

export function humanise(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .replace(/_/g, " ")
    .toLowerCase()
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function initials(name: string): string {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");
}

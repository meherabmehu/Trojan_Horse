"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  CheckCircle2,
  Info,
  Loader2,
  X,
  XCircle,
} from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { cn, fillTone, humanise, priorityStyle, severityStyle, statusStyle } from "@/lib/utils";

/* ------------------------------------------------------------------- Card */

export function Card({
  className,
  children,
  hover = false,
  ...props
}: React.HTMLAttributes<HTMLDivElement> & { hover?: boolean }) {
  return (
    <div className={cn("card", hover && "card-hover", className)} {...props}>
      {children}
    </div>
  );
}

export function CardHeader({
  title,
  subtitle,
  action,
  icon,
  className,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  action?: React.ReactNode;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex items-start justify-between gap-4 border-b px-5 py-4", className)}>
      <div className="flex min-w-0 items-start gap-3">
        {icon && (
          <div className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600 dark:bg-brand-500/10 dark:text-brand-400">
            {icon}
          </div>
        )}
        <div className="min-w-0">
          <h3 className="truncate text-sm font-bold tracking-tight">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ Chips */

export function Chip({
  children,
  className,
  dot = false,
}: {
  children: React.ReactNode;
  className?: string;
  dot?: boolean;
}) {
  return (
    <span className={cn("chip", className)}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

export function StatusChip({ status, pulse = false }: { status: string; pulse?: boolean }) {
  const style = statusStyle[status] ?? statusStyle.IDLE;
  const live = pulse && ["COLLECTING", "MOVING", "ACTIVE", "DISPATCHED", "LOADING"].includes(status);
  return (
    <span className={cn("chip", style)}>
      <span className="relative flex h-1.5 w-1.5">
        {live && (
          <span className="absolute inline-flex h-full w-full animate-pulse-ring rounded-full bg-current" />
        )}
        <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-current" />
      </span>
      {humanise(status)}
    </span>
  );
}

export function SeverityChip({ severity }: { severity: string }) {
  const key = (severity?.toUpperCase() ?? "INFO") as keyof typeof severityStyle;
  return <Chip className={severityStyle[key] ?? severityStyle.INFO}>{humanise(severity)}</Chip>;
}

export function PriorityChip({ priority }: { priority: string }) {
  return (
    <Chip className={priorityStyle[priority] ?? priorityStyle.NORMAL} dot={priority === "URGENT"}>
      {humanise(priority)}
    </Chip>
  );
}

/* -------------------------------------------------------------- Stat cards */

export function Stat({
  label,
  value,
  hint,
  icon,
  tone = "default",
  delta,
  className,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  icon?: React.ReactNode;
  tone?: "default" | "brand" | "warning" | "danger";
  delta?: { value: number; better: "higher" | "lower" };
  className?: string;
}) {
  const tones = {
    default: "text-[rgb(var(--text))]",
    brand: "text-brand-600 dark:text-brand-400",
    warning: "text-signal-medium",
    danger: "text-signal-critical",
  };

  const good = delta
    ? delta.better === "lower"
      ? delta.value < 0
      : delta.value > 0
    : undefined;

  return (
    <div className={cn("card card-hover p-5", className)}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">{label}</p>
        {icon && <span className="shrink-0 text-muted">{icon}</span>}
      </div>
      <p className={cn("mt-2 text-2xl font-bold tabular-nums tracking-tight animate-count-up", tones[tone])}>
        {value}
      </p>
      <div className="mt-1.5 flex items-center gap-2">
        {delta !== undefined && (
          <span
            className={cn(
              "text-xs font-bold tabular-nums",
              good ? "text-brand-600 dark:text-brand-400" : "text-signal-critical",
            )}
          >
            {delta.value > 0 ? "+" : ""}
            {delta.value.toFixed(1)}%
          </span>
        )}
        {hint && <p className="truncate text-xs text-muted">{hint}</p>}
      </div>
    </div>
  );
}

/* ----------------------------------------------------------------- Gauges */

export function FillBar({
  value,
  className,
  showLabel = false,
  height = "h-2",
}: {
  value: number;
  className?: string;
  showLabel?: boolean;
  height?: string;
}) {
  const tone = fillTone(value);
  return (
    <div className={cn("flex items-center gap-2", className)}>
      <div className={cn("relative flex-1 overflow-hidden rounded-full surface-2", height)}>
        <motion.div
          className={cn("h-full rounded-full", tone.bar)}
          initial={{ width: 0 }}
          animate={{ width: `${Math.min(100, Math.max(0, value))}%` }}
          transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
        />
      </div>
      {showLabel && (
        <span className={cn("w-11 shrink-0 text-right text-xs font-bold tabular-nums", tone.text)}>
          {value.toFixed(0)}%
        </span>
      )}
    </div>
  );
}

export function Gauge({
  value,
  size = 132,
  label,
  sublabel,
}: {
  value: number;
  size?: number;
  label?: string;
  sublabel?: string;
}) {
  const clamped = Math.min(100, Math.max(0, value));
  const stroke = 11;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const tone = fillTone(clamped);

  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          strokeWidth={stroke}
          className="stroke-[rgb(var(--surface-2))]"
        />
        <motion.circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          strokeWidth={stroke}
          strokeLinecap="round"
          className={cn("transition-colors", tone.text)}
          stroke="currentColor"
          strokeDasharray={c}
          initial={{ strokeDashoffset: c }}
          animate={{ strokeDashoffset: c - (clamped / 100) * c }}
          transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1] }}
        />
      </svg>
      <div className="absolute grid place-items-center text-center">
        <span className={cn("text-2xl font-bold tabular-nums", tone.text)}>
          {clamped.toFixed(0)}
          <span className="text-base">%</span>
        </span>
        {label && <span className="mt-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted">{label}</span>}
        {sublabel && <span className="text-[10px] text-muted">{sublabel}</span>}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- Feedback */

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("h-4 w-4 animate-spin", className)} aria-hidden />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("skeleton h-4 w-full", className)} />;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: React.ReactNode;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="grid place-items-center px-6 py-14 text-center">
      {icon && (
        <div className="mb-3 grid h-12 w-12 place-items-center rounded-2xl surface-2 text-muted">
          {icon}
        </div>
      )}
      <p className="text-sm font-semibold">{title}</p>
      {description && <p className="mt-1 max-w-sm text-xs text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="grid place-items-center px-6 py-12 text-center">
      <XCircle className="mb-2 h-8 w-8 text-signal-critical" aria-hidden />
      <p className="text-sm font-semibold">Could not load this panel</p>
      <p className="mt-1 max-w-sm text-xs text-muted">{message}</p>
      {retry && (
        <button onClick={retry} className="btn-secondary btn-sm mt-4">
          Try again
        </button>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ Toasts */

type ToastKind = "success" | "error" | "info" | "warning";
interface Toast {
  id: number;
  kind: ToastKind;
  title: string;
  body?: string;
}

const ToastContext = createContext<{
  push: (t: Omit<Toast, "id">) => void;
}>({ push: () => {} });

export const useToast = () => useContext(ToastContext);

const TOAST_ICON: Record<ToastKind, React.ReactNode> = {
  success: <CheckCircle2 className="h-4 w-4 text-brand-600" />,
  error: <XCircle className="h-4 w-4 text-signal-critical" />,
  warning: <AlertTriangle className="h-4 w-4 text-signal-medium" />,
  info: <Info className="h-4 w-4 text-signal-info" />,
};

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev.slice(-3), { ...t, id }]);
    setTimeout(() => setToasts((prev) => prev.filter((x) => x.id !== id)), 5200);
  }, []);

  const value = useMemo(() => ({ push }), [push]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        className="pointer-events-none fixed bottom-4 right-4 z-[100] flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2"
        role="status"
        aria-live="polite"
      >
        <AnimatePresence initial={false}>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              layout
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, x: 24, scale: 0.96 }}
              transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
              className="pointer-events-auto card flex items-start gap-3 p-3.5 shadow-lift"
            >
              <span className="mt-0.5 shrink-0">{TOAST_ICON[t.kind]}</span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">{t.title}</p>
                {t.body && <p className="mt-0.5 text-xs text-muted">{t.body}</p>}
              </div>
              <button
                onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
                className="shrink-0 rounded-md p-0.5 text-muted transition hover:text-[rgb(var(--text))]"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  );
}

/* ------------------------------------------------------------------ Modal */

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "md",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  size?: "sm" | "md" | "lg";
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) {
      document.addEventListener("keydown", onKey);
      document.body.style.overflow = "hidden";
    }
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);

  const widths = { sm: "max-w-sm", md: "max-w-lg", lg: "max-w-3xl" };

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[90] grid place-items-center p-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="absolute inset-0 bg-ink-950/50 backdrop-blur-sm"
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={title}
            initial={{ opacity: 0, scale: 0.96, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: 8 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            className={cn(
              "relative z-10 max-h-[88vh] w-full overflow-hidden card shadow-lift",
              widths[size],
            )}
          >
            <div className="flex items-start justify-between gap-4 border-b px-5 py-4">
              <div>
                <h2 className="text-base font-bold tracking-tight">{title}</h2>
                {description && <p className="mt-0.5 text-xs text-muted">{description}</p>}
              </div>
              <button
                onClick={onClose}
                className="rounded-lg p-1 text-muted transition hover:surface-2 hover:text-[rgb(var(--text))]"
                aria-label="Close dialog"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="scroll-thin max-h-[60vh] overflow-y-auto px-5 py-4">{children}</div>
            {footer && <div className="flex justify-end gap-2 border-t px-5 py-3.5">{footer}</div>}
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}

/* ------------------------------------------------------------------- Tabs */

export function Tabs({
  tabs,
  active,
  onChange,
}: {
  tabs: { id: string; label: string; count?: number }[];
  active: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="scroll-thin flex gap-1 overflow-x-auto rounded-xl surface-2 p-1" role="tablist">
      {tabs.map((t) => (
        <button
          key={t.id}
          role="tab"
          aria-selected={active === t.id}
          onClick={() => onChange(t.id)}
          className={cn(
            "relative whitespace-nowrap rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors",
            active === t.id ? "text-brand-700 dark:text-brand-300" : "text-muted hover:text-[rgb(var(--text))]",
          )}
        >
          {active === t.id && (
            <motion.span
              layoutId="tab-pill"
              className="absolute inset-0 rounded-lg surface shadow-sm"
              transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            />
          )}
          <span className="relative flex items-center gap-1.5">
            {t.label}
            {t.count !== undefined && t.count > 0 && (
              <span className="rounded-full bg-brand-100 px-1.5 py-0.5 text-[10px] font-bold text-brand-700 dark:bg-brand-500/20 dark:text-brand-300">
                {t.count}
              </span>
            )}
          </span>
        </button>
      ))}
    </div>
  );
}

/* -------------------------------------------------------------- AI badge */

export function AiBadge({ source, className }: { source?: string; className?: string }) {
  const live = source && source !== "fallback";
  return (
    <span
      title={
        live
          ? `Generated by ${source}`
          : "Deterministic mode — add an AI key to enable generated narratives"
      }
      className={cn(
        "chip text-[10px]",
        live
          ? "bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25"
          : "bg-ink-100 text-ink-600 ring-ink-500/20 dark:bg-ink-500/10 dark:text-ink-400 dark:ring-ink-400/20",
        className,
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", live ? "bg-purple-500" : "bg-ink-400")} />
      {live ? "AI" : "Rule-based"}
    </span>
  );
}

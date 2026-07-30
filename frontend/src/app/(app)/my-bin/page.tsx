"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  Clock,
  Leaf,
  MapPin,
  PackageCheck,
  Recycle,
  Scale,
  Trash2,
  TrendingUp,
  Truck,
} from "lucide-react";
import { useCallback, useState } from "react";

import {
  Card,
  CardHeader,
  Chip,
  EmptyState,
  Modal,
  PriorityChip,
  Skeleton,
  Spinner,
  Stat,
  StatusChip,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { api } from "@/lib/api";
import { clockTime, dateLabel, humanise, kg, timeAgo } from "@/lib/utils";

interface Summary {
  houses: {
    id: string;
    house_code: string;
    address: string;
    lat: number;
    lng: number;
    avg_daily_kg: number;
  }[];
  active_request: {
    id: string;
    status: string;
    priority: string;
    est_kg: number;
    requested_at: string;
    wait_hours: number;
    claimed_by_van_id: string | null;
  } | null;
  recent: { id: string; logged_kg: number; category: string; collected_at: string }[];
  stats: { total_kg: number; collections: number; avg_wait_hours: number };
}

const CATEGORIES = [
  { id: "ORGANIC", label: "Kitchen / organic", icon: Leaf, hint: "Food scraps, garden waste" },
  { id: "RECYCLABLE", label: "Recyclable", icon: Recycle, hint: "Paper, plastic, glass, metal" },
  { id: "MIXED", label: "Mixed household", icon: Trash2, hint: "General waste" },
  { id: "E_WASTE", label: "Electronic", icon: Scale, hint: "Cables, devices, bulbs" },
  { id: "HAZARDOUS", label: "Hazardous", icon: Scale, hint: "Batteries, chemicals, medicine" },
];

export default function MyBinPage() {
  const { data, loading, error, refresh } = useApi<Summary>("/houses/mine/summary", {
    pollMs: 120_000,
  });
  const [open, setOpen] = useState(false);
  const toast = useToast();

  useRealtime(["pickup.confirmed", "request.created", "request.completed"], () => refresh());

  const cancel = useMutation(async (id: string) => {
    await api.post(`/pickup-requests/${id}/cancel`);
    toast.push({ kind: "info", title: "Request cancelled" });
    refresh();
  });

  if (loading && !data) return <SummarySkeleton />;

  if (error && !data) {
    return (
      <Card>
        <EmptyState
          icon={<Trash2 className="h-5 w-5" />}
          title="Could not load your bin"
          description={error}
          action={
            <button onClick={refresh} className="btn-secondary btn-sm">
              Try again
            </button>
          }
        />
      </Card>
    );
  }

  const house = data?.houses?.[0];
  const active = data?.active_request;

  if (!house) {
    return (
      <Card>
        <EmptyState
          icon={<MapPin className="h-5 w-5" />}
          title="No household registered yet"
          description="Your address has not been linked to this account. Contact your area office and they will connect it for you."
        />
      </Card>
    );
  }

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      {/* ------------------------------------------------ hero / action */}
      <Card className="relative overflow-hidden">
        <div className="absolute -right-16 -top-16 h-56 w-56 rounded-full bg-brand-500/[0.07] blur-2xl" />
        <div className="relative flex flex-col gap-6 p-6 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Chip className="bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25">
                {house.house_code}
              </Chip>
            </div>
            <h2 className="mt-2.5 text-xl font-extrabold tracking-tight">
              {active ? "Your pickup is on the way" : "Ready when you are"}
            </h2>
            <p className="mt-1 flex items-start gap-1.5 text-sm text-muted">
              <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span className="line-clamp-2">{house.address}</span>
            </p>
          </div>

          {!active && (
            <button onClick={() => setOpen(true)} className="btn-primary shrink-0 px-5 py-3">
              <Trash2 className="h-4 w-4" />
              Request pickup
            </button>
          )}
        </div>

        {/* Live status of the active request */}
        <AnimatePresence>
          {active && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0 }}
              className="relative overflow-hidden border-t"
            >
              <div className="p-6">
                <RequestTimeline request={active} />
                <div className="mt-5 flex flex-wrap items-center gap-2">
                  <StatusChip status={active.status} pulse />
                  <PriorityChip priority={active.priority} />
                  <Chip className="surface-2 text-muted ring-transparent">
                    <Clock className="h-3 w-3" />
                    Waiting {active.wait_hours < 1
                      ? `${Math.round(active.wait_hours * 60)} min`
                      : `${active.wait_hours.toFixed(1)} h`}
                  </Chip>
                  <Chip className="surface-2 text-muted ring-transparent">
                    ~{kg(active.est_kg)} expected
                  </Chip>
                  {active.status === "PENDING" && (
                    <button
                      onClick={() => cancel.mutate(active.id)}
                      disabled={cancel.pending}
                      className="btn-ghost btn-sm ml-auto"
                    >
                      {cancel.pending ? <Spinner className="h-3 w-3" /> : "Cancel request"}
                    </button>
                  )}
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </Card>

      {/* ------------------------------------------------------- stats */}
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat
          label="Collected all time"
          value={kg(data?.stats.total_kg)}
          hint={`across ${data?.stats.collections ?? 0} pickups`}
          icon={<PackageCheck className="h-4 w-4" />}
          tone="brand"
        />
        <Stat
          label="Typical wait"
          value={
            data?.stats.avg_wait_hours
              ? `${data.stats.avg_wait_hours.toFixed(1)} h`
              : "—"
          }
          hint="from request to collection"
          icon={<Clock className="h-4 w-4" />}
        />
        <Stat
          label="Household average"
          value={kg(house.avg_daily_kg)}
          hint="per day"
          icon={<TrendingUp className="h-4 w-4" />}
        />
      </div>

      {/* ------------------------------------------------- recent list */}
      <Card>
        <CardHeader
          title="Recent collections"
          subtitle="Every pickup from your household, confirmed by the driver"
          icon={<Truck className="h-4 w-4" />}
        />
        {data?.recent?.length ? (
          <ul className="divide-y">
            {data.recent.map((c) => (
              <li key={c.id} className="flex items-center gap-3 px-5 py-3.5">
                <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600 dark:bg-brand-500/10 dark:text-brand-400">
                  <PackageCheck className="h-4 w-4" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold">{kg(c.logged_kg)} collected</p>
                  <p className="text-xs text-muted">
                    {humanise(c.category)} · {dateLabel(c.collected_at)} at{" "}
                    {clockTime(c.collected_at)}
                  </p>
                </div>
                <span className="shrink-0 text-xs text-muted">{timeAgo(c.collected_at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<PackageCheck className="h-5 w-5" />}
            title="No collections yet"
            description="Once a van collects from your house, every pickup will be listed here with its exact weight and time."
          />
        )}
      </Card>

      <RequestModal
        open={open}
        onClose={() => setOpen(false)}
        houseId={house.id}
        suggestedKg={house.avg_daily_kg}
        onDone={() => {
          setOpen(false);
          refresh();
        }}
      />
    </div>
  );
}

/* ------------------------------------------------------------- timeline */

function RequestTimeline({ request }: { request: Summary["active_request"] }) {
  if (!request) return null;
  const claimed = Boolean(request.claimed_by_van_id) || request.status === "CLAIMED";

  const steps = [
    { label: "Request sent", done: true, at: clockTime(request.requested_at) },
    { label: "Driver assigned", done: claimed, at: claimed ? "In progress" : "Waiting" },
    { label: "Collected", done: false, at: "—" },
  ];

  return (
    <ol className="flex items-start gap-1">
      {steps.map((s, i) => (
        <li key={s.label} className="flex flex-1 flex-col items-center gap-2 text-center">
          <div className="flex w-full items-center">
            <span
              className={`h-0.5 flex-1 ${i === 0 ? "bg-transparent" : steps[i - 1].done ? "bg-brand-500" : "bg-[rgb(var(--border))]"}`}
            />
            <span
              className={`relative grid h-7 w-7 shrink-0 place-items-center rounded-full text-[10px] font-bold ${
                s.done
                  ? "bg-brand-600 text-white"
                  : "surface-2 text-muted ring-1 ring-inset ring-[rgb(var(--border))]"
              }`}
            >
              {s.done ? "✓" : i + 1}
              {!s.done && i > 0 && steps[i - 1].done && (
                <span className="absolute inset-0 animate-pulse-ring rounded-full bg-brand-500/40" />
              )}
            </span>
            <span
              className={`h-0.5 flex-1 ${i === steps.length - 1 ? "bg-transparent" : s.done ? "bg-brand-500" : "bg-[rgb(var(--border))]"}`}
            />
          </div>
          <div>
            <p className={`text-[11px] font-semibold ${s.done ? "" : "text-muted"}`}>{s.label}</p>
            <p className="text-[10px] text-muted">{s.at}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

/* ---------------------------------------------------------------- modal */

function RequestModal({
  open,
  onClose,
  houseId,
  suggestedKg,
  onDone,
}: {
  open: boolean;
  onClose: () => void;
  houseId: string;
  suggestedKg: number;
  onDone: () => void;
}) {
  const [estKg, setEstKg] = useState(String(Math.round(suggestedKg)));
  const [category, setCategory] = useState("MIXED");
  const [note, setNote] = useState("");
  const toast = useToast();

  const submit = useMutation(async () => {
    await api.post("/pickup-requests", {
      house_id: houseId,
      est_kg: Number(estKg) || 0,
      category,
      note: note.trim() || null,
    });
    toast.push({
      kind: "success",
      title: "Request sent",
      body: "Every driver in your area can see it now.",
    });
    onDone();
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Request a pickup"
      description="Tell us roughly how much you have — drivers use this to plan their route."
      footer={
        <>
          <button onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <button
            onClick={() => submit.mutate()}
            disabled={submit.pending}
            className="btn-primary"
          >
            {submit.pending ? <Spinner /> : "Send request"}
          </button>
        </>
      }
    >
      <div className="space-y-5">
        <div>
          <label htmlFor="kg" className="label">
            Approximate weight
          </label>
          <div className="flex items-center gap-3">
            <input
              id="kg"
              type="range"
              min={1}
              max={60}
              value={estKg}
              onChange={(e) => setEstKg(e.target.value)}
              className="h-2 flex-1 cursor-pointer appearance-none rounded-full bg-[rgb(var(--surface-2))] accent-brand-600"
            />
            <span className="w-16 shrink-0 rounded-lg surface-2 py-1.5 text-center text-sm font-bold tabular-nums">
              {estKg} kg
            </span>
          </div>
          <p className="mt-1.5 text-[11px] text-muted">
            A rough estimate is fine — the driver records the exact weight on collection.
          </p>
        </div>

        <div>
          <span className="label">Type of waste</span>
          <div className="grid gap-2 sm:grid-cols-2">
            {CATEGORIES.map((c) => (
              <button
                key={c.id}
                onClick={() => setCategory(c.id)}
                className={`flex items-start gap-2.5 rounded-xl border p-3 text-left transition ${
                  category === c.id
                    ? "border-brand-500 bg-brand-50 dark:bg-brand-500/10"
                    : "hover:surface-2"
                }`}
              >
                <c.icon
                  className={`mt-0.5 h-4 w-4 shrink-0 ${category === c.id ? "text-brand-600 dark:text-brand-400" : "text-muted"}`}
                />
                <span className="min-w-0">
                  <span className="block text-xs font-semibold">{c.label}</span>
                  <span className="block text-[10px] text-muted">{c.hint}</span>
                </span>
              </button>
            ))}
          </div>
        </div>

        <div>
          <label htmlFor="note" className="label">
            Note for the driver <span className="font-normal normal-case">(optional)</span>
          </label>
          <textarea
            id="note"
            rows={2}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="input resize-none"
            placeholder="e.g. Bags are behind the blue gate"
            maxLength={500}
          />
        </div>

        {submit.error && (
          <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            {submit.error.message}
          </p>
        )}
      </div>
    </Modal>
  );
}

function SummarySkeleton() {
  return (
    <div className="mx-auto max-w-5xl space-y-5">
      <Card className="p-6">
        <Skeleton className="h-4 w-24" />
        <Skeleton className="mt-3 h-7 w-64" />
        <Skeleton className="mt-2 h-4 w-80" />
      </Card>
      <div className="grid gap-4 sm:grid-cols-3">
        {[0, 1, 2].map((i) => (
          <Card key={i} className="p-5">
            <Skeleton className="h-3 w-20" />
            <Skeleton className="mt-3 h-7 w-24" />
          </Card>
        ))}
      </div>
      <Card className="p-5">
        <Skeleton className="h-4 w-40" />
        <div className="mt-4 space-y-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-10" />
          ))}
        </div>
      </Card>
    </div>
  );
}

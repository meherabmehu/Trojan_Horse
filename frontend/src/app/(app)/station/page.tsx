"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowDownToLine,
  Clock,
  Home,
  PackageCheck,
  Sparkles,
  Truck,
  Warehouse,
} from "lucide-react";
import { useCallback, useState } from "react";

import {
  AiBadge,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  FillBar,
  Gauge,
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
import { cn, duration, kg, pct, timeAgo } from "@/lib/utils";

interface Station {
  id: string;
  name: string;
  code: string;
  capacity_kg: number;
  current_load_kg: number;
  fill_pct: number;
  available_kg: number;
  fill_threshold_pct: number;
  waiting_houses: number;
  vans_collecting: number;
  vans_returning: number;
  vans_idle: number;
  incoming_kg: number;
  open_truck_request: boolean;
  projected_minutes: number | null;
  last_emptied_at: string | null;
}

interface VanRow {
  id: string;
  reg_number: string;
  driver_name: string | null;
  capacity_kg: number;
  current_load_kg: number;
  load_pct: number;
  status: string;
  trips_today: number;
  trips_remaining: number;
  trip_collected_kg: number;
}

interface WaitingRow {
  request_id: string;
  house_code: string;
  address: string;
  est_kg: number;
  priority: string;
  wait_hours: number;
  overdue: boolean;
}

interface Dashboard {
  station: Station;
  vans: VanRow[];
  waiting: WaitingRow[];
}

interface Forecast {
  fill_pct: number;
  inflow_rate_kg_h: number;
  minutes_to_full: number | null;
  minutes_to_threshold: number | null;
  confidence: number;
  confidence_band_minutes: number;
  narrative: string;
  ai_source: string;
  advice: string;
}

interface AwaitingTrip {
  id: string;
  van_reg: string | null;
  driver_name: string | null;
  collected_kg: number;
  stops: number;
  returned_at: string | null;
}

export default function StationPage() {
  const board = useApi<Dashboard>("/sts/dashboard", { pollMs: 45_000 });
  const forecast = useApi<Forecast>("/sts/forecast", { pollMs: 180_000 });
  const awaiting = useApi<AwaitingTrip[]>("/van-trips/awaiting", { pollMs: 45_000 });
  const [confirming, setConfirming] = useState<AwaitingTrip | null>(null);
  const toast = useToast();

  const refreshAll = useCallback(() => {
    board.refresh();
    awaiting.refresh();
  }, [board, awaiting]);

  useRealtime(
    [
      "sts.load_changed",
      "van.load_changed",
      "van.returned",
      "van.trip_started",
      "trip.confirmed",
      "request.created",
      "request.completed",
      "truck.dispatched",
      "sts.threshold_reached",
    ],
    refreshAll,
  );

  const requestTruck = useMutation(async () => {
    await api.post("/truck-requests", {});
    toast.push({
      kind: "success",
      title: "Truck requested",
      body: "The landfill manager has been notified and can dispatch now.",
    });
    board.refresh();
  });

  if (board.loading && !board.data) return <StationSkeleton />;

  const s = board.data?.station;
  if (!s) {
    return (
      <Card>
        <EmptyState
          icon={<Warehouse className="h-5 w-5" />}
          title="No station assigned"
          description="Your account is not linked to a transfer station yet. Ask your area head to assign one."
        />
      </Card>
    );
  }

  const nearFull = s.fill_pct >= s.fill_threshold_pct;

  return (
    <div className="space-y-5">
      {/* -------------------------------------------- urgency banner */}
      <AnimatePresence>
        {nearFull && !s.open_truck_request && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            className="flex flex-col gap-3 rounded-2xl border border-orange-300 bg-orange-50 p-4 dark:border-orange-500/30 dark:bg-orange-500/10 sm:flex-row sm:items-center"
          >
            <AlertTriangle className="h-5 w-5 shrink-0 text-signal-high" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-bold text-orange-900 dark:text-orange-200">
                {s.code} is {pct(s.fill_pct)} full — past its {pct(s.fill_threshold_pct)} dispatch
                threshold
              </p>
              <p className="mt-0.5 text-xs text-orange-800/80 dark:text-orange-300/80">
                {forecast.data?.minutes_to_full
                  ? `Projected to reach capacity in about ${duration(forecast.data.minutes_to_full)}.`
                  : "Request a haul before vans start being turned away."}
              </p>
            </div>
            <button
              onClick={() => requestTruck.mutate()}
              disabled={requestTruck.pending}
              className="btn-primary btn-sm shrink-0"
            >
              {requestTruck.pending ? <Spinner className="h-3 w-3" /> : <><Truck className="h-3.5 w-3.5" /> Request a truck</>}
            </button>
          </motion.div>
        )}
      </AnimatePresence>

      {/* ------------------------------------------------- top row */}
      <div className="grid gap-4 lg:grid-cols-[auto_1fr]">
        <Card className="flex flex-col items-center justify-center gap-3 p-6">
          <Gauge value={s.fill_pct} label={s.code} sublabel={`${kg(s.available_kg)} free`} />
          <div className="text-center">
            <p className="text-sm font-bold">{kg(s.current_load_kg)}</p>
            <p className="text-xs text-muted">of {kg(s.capacity_kg, 0)} capacity</p>
          </div>
          {s.open_truck_request && (
            <Chip className="bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25">
              <Truck className="h-3 w-3" /> Truck requested
            </Chip>
          )}
        </Card>

        <div className="grid gap-4 sm:grid-cols-2">
          <Stat
            label="Houses waiting"
            value={s.waiting_houses}
            hint="pending pickup requests"
            icon={<Home className="h-4 w-4" />}
            tone={s.waiting_houses > 20 ? "warning" : "default"}
          />
          <Stat
            label="Vans collecting"
            value={s.vans_collecting}
            hint={`${s.vans_returning} returning · ${s.vans_idle} idle`}
            icon={<Truck className="h-4 w-4" />}
            tone="brand"
          />
          <Stat
            label="Inbound load"
            value={kg(s.incoming_kg)}
            hint="on vans heading here"
            icon={<ArrowDownToLine className="h-4 w-4" />}
          />
          <Stat
            label="Last emptied"
            value={s.last_emptied_at ? timeAgo(s.last_emptied_at) : "—"}
            hint="most recent haul"
            icon={<Clock className="h-4 w-4" />}
          />
        </div>
      </div>

      {/* ----------------------------------------------- forecast */}
      {forecast.data && (
        <Card>
          <CardHeader
            title="Fill forecast"
            subtitle={`${forecast.data.inflow_rate_kg_h.toFixed(0)} kg/h inflow · ${pct(forecast.data.confidence * 100)} confidence`}
            icon={<Sparkles className="h-4 w-4" />}
            action={<AiBadge source={forecast.data.ai_source} />}
          />
          <div className="p-5">
            <p className="text-sm leading-relaxed">{forecast.data.narrative}</p>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <ForecastPill
                label="Reaches dispatch threshold"
                value={
                  forecast.data.minutes_to_threshold === null
                    ? "Beyond 12 h"
                    : forecast.data.minutes_to_threshold === 0
                      ? "Already past it"
                      : `in ${duration(forecast.data.minutes_to_threshold)}`
                }
                urgent={
                  forecast.data.minutes_to_threshold !== null &&
                  forecast.data.minutes_to_threshold <= 90
                }
              />
              <ForecastPill
                label="Reaches full capacity"
                value={
                  forecast.data.minutes_to_full === null
                    ? "Beyond 12 h"
                    : `in ${duration(forecast.data.minutes_to_full)} ±${forecast.data.confidence_band_minutes}m`
                }
                urgent={
                  forecast.data.minutes_to_full !== null && forecast.data.minutes_to_full <= 120
                }
              />
            </div>
          </div>
        </Card>
      )}

      {/* --------------------------------------------- inbound vans */}
      {awaiting.data && awaiting.data.length > 0 && (
        <Card className="border-purple-300 dark:border-purple-500/30">
          <CardHeader
            title="Waiting for your confirmation"
            subtitle="Weigh each load and record what the station actually received"
            icon={<PackageCheck className="h-4 w-4" />}
            action={
              <Chip className="bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25">
                {awaiting.data.length}
              </Chip>
            }
          />
          <ul className="divide-y">
            {awaiting.data.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-bold">{t.van_reg}</p>
                  <p className="text-xs text-muted">
                    {t.driver_name ?? "Unassigned"} · {t.stops} stop{t.stops === 1 ? "" : "s"} ·
                    declared {kg(t.collected_kg)} · arrived {timeAgo(t.returned_at)}
                  </p>
                </div>
                <button onClick={() => setConfirming(t)} className="btn-primary btn-sm shrink-0">
                  Weigh &amp; confirm
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}

      {/* ---------------------------------------- van board + waiting */}
      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader
            title="Van board"
            subtitle="Who is out, who is coming back, and how much each carries"
            icon={<Truck className="h-4 w-4" />}
          />
          {board.data?.vans?.length ? (
            <ul className="divide-y">
              {board.data.vans.map((v) => (
                <li key={v.id} className="px-5 py-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">{v.reg_number}</p>
                      <p className="truncate text-xs text-muted">
                        {v.driver_name ?? "No driver assigned"}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <span className="text-[10px] font-semibold text-muted">
                        {v.trips_today}/2
                      </span>
                      <StatusChip status={v.status} pulse />
                    </div>
                  </div>
                  <div className="mt-2 flex items-center gap-2">
                    <FillBar value={v.load_pct} className="flex-1" />
                    <span className="w-24 shrink-0 text-right text-[11px] font-semibold tabular-nums text-muted">
                      {kg(v.current_load_kg)} / {kg(v.capacity_kg, 0)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<Truck className="h-5 w-5" />}
              title="No vans assigned"
              description="Ask your area head to assign collection vans to this station."
            />
          )}
        </Card>

        <Card>
          <CardHeader
            title="Households waiting"
            subtitle="Longest wait first — these are the people counting on us"
            icon={<Home className="h-4 w-4" />}
          />
          {board.data?.waiting?.length ? (
            <ul className="scroll-thin max-h-[26rem] divide-y overflow-y-auto">
              {board.data.waiting.map((w) => (
                <li key={w.request_id} className="flex items-start gap-3 px-5 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-semibold">{w.house_code}</span>
                      <PriorityChip priority={w.priority} />
                      {w.overdue && (
                        <Chip className="bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25">
                          Overdue
                        </Chip>
                      )}
                    </div>
                    <p className="mt-0.5 line-clamp-1 text-xs text-muted">{w.address}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-xs font-bold tabular-nums">{kg(w.est_kg)}</p>
                    <p
                      className={cn(
                        "text-[10px] tabular-nums",
                        w.overdue ? "font-semibold text-signal-critical" : "text-muted",
                      )}
                    >
                      {w.wait_hours.toFixed(1)} h
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<PackageCheck className="h-5 w-5" />}
              title="Nobody is waiting"
              description="Every household in this catchment has been served."
            />
          )}
        </Card>
      </div>

      {confirming && (
        <ConfirmModal
          trip={confirming}
          onClose={() => setConfirming(null)}
          onDone={() => {
            setConfirming(null);
            refreshAll();
          }}
        />
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- pieces */

function ForecastPill({
  label,
  value,
  urgent,
}: {
  label: string;
  value: string;
  urgent: boolean;
}) {
  return (
    <div
      className={cn(
        "rounded-xl px-3.5 py-3",
        urgent ? "bg-orange-50 dark:bg-orange-500/10" : "surface-2",
      )}
    >
      <p className="text-[10px] font-semibold uppercase tracking-wide text-muted">{label}</p>
      <p className={cn("mt-1 text-sm font-bold", urgent && "text-signal-high")}>{value}</p>
    </div>
  );
}

function ConfirmModal({
  trip,
  onClose,
  onDone,
}: {
  trip: AwaitingTrip;
  onClose: () => void;
  onDone: () => void;
}) {
  const [weight, setWeight] = useState(trip.collected_kg.toFixed(1));
  const [note, setNote] = useState("");
  const toast = useToast();

  const confirmed = Number(weight) || 0;
  const declared = trip.collected_kg;
  const diff = confirmed - declared;
  const diffPct = declared > 0 ? Math.abs(diff / declared) * 100 : 0;
  const willFlag = diffPct > 5;

  const submit = useMutation(async () => {
    const res = await api.post<{ flagged: boolean }>(`/van-trips/${trip.id}/confirm`, {
      confirmed_kg: confirmed,
      flag: false,
      note: note.trim() || null,
    });
    toast.push({
      kind: res.flagged ? "warning" : "success",
      title: res.flagged ? "Confirmed and flagged for review" : "Load confirmed",
      body: res.flagged
        ? `A ${diffPct.toFixed(1)}% variance was recorded and sent to the area head.`
        : `${kg(confirmed)} added to the station.`,
    });
    onDone();
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={`Confirm load · ${trip.van_reg}`}
      description="Record the weight the station scale actually shows."
      footer={
        <>
          <button onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <button
            onClick={() => submit.mutate()}
            disabled={submit.pending}
            className={willFlag ? "btn-danger" : "btn-primary"}
          >
            {submit.pending ? <Spinner /> : willFlag ? "Confirm & flag" : "Confirm"}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-xl surface-2 p-3.5">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Driver declared
            </p>
            <p className="mt-1 text-lg font-bold tabular-nums">{kg(declared)}</p>
          </div>
          <div
            className={cn(
              "rounded-xl p-3.5",
              willFlag ? "bg-red-50 dark:bg-red-500/10" : "bg-brand-50 dark:bg-brand-500/10",
            )}
          >
            <p className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Difference
            </p>
            <p
              className={cn(
                "mt-1 text-lg font-bold tabular-nums",
                willFlag ? "text-signal-critical" : "text-brand-600 dark:text-brand-400",
              )}
            >
              {diff >= 0 ? "+" : ""}
              {diff.toFixed(1)} kg
            </p>
          </div>
        </div>

        <div>
          <label htmlFor="confirmed" className="label">
            Station scale reading
          </label>
          <div className="relative">
            <input
              id="confirmed"
              type="number"
              inputMode="decimal"
              min={0}
              step={0.1}
              value={weight}
              onChange={(e) => setWeight(e.target.value)}
              autoFocus
              className="input py-4 text-center text-3xl font-extrabold tabular-nums"
            />
            <span className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2 text-sm font-semibold text-muted">
              kg
            </span>
          </div>
        </div>

        {willFlag && (
          <p className="flex items-start gap-2 rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            This {diffPct.toFixed(1)}% variance exceeds the 5% tolerance. Confirming will raise a
            review for the area head — it is a data-quality signal, not an accusation.
          </p>
        )}

        <div>
          <label htmlFor="note" className="label">
            Note <span className="font-normal normal-case">(optional)</span>
          </label>
          <textarea
            id="note"
            rows={2}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="input resize-none"
            placeholder="e.g. Scale recalibrated this morning"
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

function StationSkeleton() {
  return (
    <div className="space-y-5">
      <div className="grid gap-4 lg:grid-cols-[auto_1fr]">
        <Card className="grid h-56 w-full place-items-center p-6 lg:w-64">
          <Skeleton className="h-32 w-32 rounded-full" />
        </Card>
        <div className="grid gap-4 sm:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <Card key={i} className="p-5">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="mt-3 h-7 w-16" />
            </Card>
          ))}
        </div>
      </div>
      <Card className="p-5">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="mt-4 h-16" />
      </Card>
    </div>
  );
}

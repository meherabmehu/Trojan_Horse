"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Fuel,
  Gauge as GaugeIcon,
  Sparkles,
  Trophy,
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
import { cn, duration, hours, kg, litres, pct, timeAgo } from "@/lib/utils";

interface StationRow {
  id: string;
  name: string;
  code: string;
  fill_pct: number;
  fill_threshold_pct: number;
  current_load_kg: number;
  capacity_kg: number;
  last_emptied_at: string | null;
  pending_request: boolean;
  inflow_rate_kg_h: number;
  projected_minutes: number | null;
  advice: string;
  urgency: number;
  severity: string;
}

interface TruckRow {
  id: string;
  reg_number: string;
  driver_name: string | null;
  capacity_kg: number;
  current_load_kg: number;
  load_pct: number;
  status: string;
  hours_driven_today: number;
  hours_remaining: number;
  active_trip_id: string | null;
}

interface RequestRow {
  id: string;
  sts_id: string;
  sts_code: string | null;
  sts_name: string | null;
  pending_kg: number;
  sts_fill_pct: number;
  priority: string;
  status: string;
  waiting_minutes: number;
  auto_generated: boolean;
}

export default function LandfillPage() {
  const stations = useApi<StationRow[]>("/landfill/stations", { pollMs: 60_000 });
  const fleet = useApi<TruckRow[]>("/landfill/fleet", { pollMs: 45_000 });
  const requests = useApi<RequestRow[]>("/truck-requests?status=PENDING", { pollMs: 45_000 });
  const [dispatching, setDispatching] = useState<RequestRow | null>(null);

  const refreshAll = useCallback(() => {
    stations.refresh();
    fleet.refresh();
    requests.refresh();
  }, [stations, fleet, requests]);

  useRealtime(
    [
      "truck_request.created",
      "truck.dispatched",
      "truck.completed",
      "truck.loaded",
      "truck.received",
      "sts.load_changed",
      "sts.threshold_reached",
    ],
    refreshAll,
  );

  if (stations.loading && !stations.data) return <LandfillSkeleton />;

  const trucks = fleet.data ?? [];
  const idle = trucks.filter((t) => t.status === "IDLE");
  const onRoad = trucks.filter((t) => !["IDLE", "MAINTENANCE"].includes(t.status));
  const open = requests.data ?? [];
  const critical = (stations.data ?? []).filter((s) => s.severity === "CRITICAL");

  return (
    <div className="space-y-5">
      {/* --------------------------------------------------- top stats */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="Open requests"
          value={open.length}
          hint={open.length ? "stations waiting for a truck" : "nothing pending"}
          icon={<Truck className="h-4 w-4" />}
          tone={open.length > 0 ? "warning" : "default"}
        />
        <Stat
          label="Trucks available"
          value={idle.length}
          hint={`${onRoad.length} on the road · ${trucks.length} in fleet`}
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="brand"
        />
        <Stat
          label="Stations critical"
          value={critical.length}
          hint="at or near capacity"
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={critical.length > 0 ? "danger" : "default"}
        />
        <Stat
          label="Driving hours left"
          value={hours(trucks.reduce((sum, t) => sum + t.hours_remaining, 0))}
          hint="across the whole fleet today"
          icon={<Clock className="h-4 w-4" />}
        />
      </div>

      {/* ------------------------------------------------ open requests */}
      <Card>
        <CardHeader
          title="Stations requesting a truck"
          subtitle="Highest priority first — the system will rank the fleet for each one"
          icon={<Truck className="h-4 w-4" />}
          action={open.length ? <Chip className="bg-orange-50 text-orange-800 ring-orange-600/25 dark:bg-orange-500/10 dark:text-orange-300 dark:ring-orange-400/25">{open.length} waiting</Chip> : null}
        />
        {open.length === 0 ? (
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" />}
            title="No open requests"
            description="Every station is below its dispatch threshold. Watch the board below for the next one approaching."
          />
        ) : (
          <ul className="divide-y">
            <AnimatePresence initial={false}>
              {open.map((r) => (
                <motion.li
                  key={r.id}
                  layout
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, height: 0 }}
                  className="flex flex-wrap items-center gap-3 px-5 py-4"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-bold">{r.sts_code}</span>
                      <PriorityChip priority={r.priority} />
                      {r.auto_generated && (
                        <Chip className="bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25">
                          <Sparkles className="h-3 w-3" /> Auto
                        </Chip>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-muted">
                      {r.sts_name} · {kg(r.pending_kg)} to haul · {pct(r.sts_fill_pct)} full ·
                      waiting {duration(r.waiting_minutes)}
                    </p>
                  </div>
                  <button onClick={() => setDispatching(r)} className="btn-primary btn-sm shrink-0">
                    <Sparkles className="h-3.5 w-3.5" />
                    Choose a truck
                  </button>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        )}
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        {/* ------------------------------------------ station board */}
        <Card>
          <CardHeader
            title="City stations"
            subtitle="Ranked by urgency — fill level, forecast and pending requests"
            icon={<Warehouse className="h-4 w-4" />}
          />
          <ul className="scroll-thin max-h-[32rem] divide-y overflow-y-auto">
            {(stations.data ?? []).map((s) => (
              <li key={s.id} className="px-5 py-3.5">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-bold">{s.code}</span>
                      {s.pending_request && (
                        <Chip className="bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25">
                          Requested
                        </Chip>
                      )}
                      {s.severity === "CRITICAL" && (
                        <Chip className="bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25">
                          Critical
                        </Chip>
                      )}
                    </div>
                    <p className="truncate text-xs text-muted">{s.name}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-xs font-bold tabular-nums">{kg(s.current_load_kg)}</p>
                    <p className="text-[10px] text-muted">
                      emptied {s.last_emptied_at ? timeAgo(s.last_emptied_at) : "never"}
                    </p>
                  </div>
                </div>
                <FillBar value={s.fill_pct} showLabel className="mt-2" />
                {s.projected_minutes !== null && s.projected_minutes <= 240 && (
                  <p className="mt-1.5 flex items-center gap-1.5 text-[11px] text-signal-high">
                    <Sparkles className="h-3 w-3" />
                    Projected full in {duration(s.projected_minutes)}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </Card>

        {/* ------------------------------------------------- fleet */}
        <Card>
          <CardHeader
            title="Fleet"
            subtitle="Load, state and how much of the 8-hour limit each truck has left"
            icon={<Truck className="h-4 w-4" />}
          />
          <ul className="scroll-thin max-h-[32rem] divide-y overflow-y-auto">
            {trucks.map((t) => {
              const hoursPct = (t.hours_driven_today / 8) * 100;
              return (
                <li key={t.id} className="px-5 py-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">{t.reg_number}</p>
                      <p className="truncate text-xs text-muted">
                        {t.driver_name ?? "No driver"} · {kg(t.capacity_kg, 0)} payload
                      </p>
                    </div>
                    <StatusChip status={t.status} pulse />
                  </div>

                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    <div>
                      <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
                        Load
                      </p>
                      <FillBar value={t.load_pct} showLabel />
                    </div>
                    <div>
                      <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
                        Hours used
                      </p>
                      <div className="flex items-center gap-2">
                        <div className="relative h-2 flex-1 overflow-hidden rounded-full surface-2">
                          <div
                            className={cn(
                              "h-full rounded-full transition-all",
                              hoursPct >= 90
                                ? "bg-signal-critical"
                                : hoursPct >= 70
                                  ? "bg-signal-medium"
                                  : "bg-brand-500",
                            )}
                            style={{ width: `${Math.min(100, hoursPct)}%` }}
                          />
                        </div>
                        <span className="w-16 shrink-0 text-right text-[11px] font-bold tabular-nums text-muted">
                          {t.hours_driven_today.toFixed(1)}/8h
                        </span>
                      </div>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      </div>

      {dispatching && (
        <DispatchModal
          request={dispatching}
          onClose={() => setDispatching(null)}
          onDone={() => {
            setDispatching(null);
            refreshAll();
          }}
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------- dispatch modal */

interface Suggestion {
  truck_id: string;
  reg_number: string;
  capacity_kg: number;
  hours_remaining: number;
  distance_km: number;
  est_duration_hours: number;
  est_fuel_litres: number;
  fuel_per_tonne: number;
  payload_kg: number;
  utilisation_pct: number;
  score: number;
  rank: number;
  recommended: boolean;
  reasons: string[];
}

interface SuggestResponse {
  pending_kg: number;
  candidates: Suggestion[];
  rejected: { reg_number: string; reason: string }[];
  narrative: string | null;
  ai_source: string;
}

function DispatchModal({
  request,
  onClose,
  onDone,
}: {
  request: RequestRow;
  onClose: () => void;
  onDone: () => void;
}) {
  const { data, loading, error } = useApi<SuggestResponse>(
    `/dispatch/suggest?request_id=${request.id}`,
  );
  const [picked, setPicked] = useState<string | null>(null);
  const toast = useToast();

  const dispatch = useMutation(async (truckId: string) => {
    await api.post("/dispatch", { truck_id: truckId, truck_request_id: request.id });
    toast.push({
      kind: "success",
      title: "Truck dispatched",
      body: `${request.sts_code} has been notified of the incoming vehicle.`,
    });
    onDone();
  });

  const selected = picked ?? data?.candidates?.[0]?.truck_id ?? null;

  return (
    <Modal
      open
      onClose={onClose}
      size="lg"
      title={`Dispatch a truck to ${request.sts_code}`}
      description={`${kg(request.pending_kg)} awaiting haulage · station is ${pct(request.sts_fill_pct)} full`}
      footer={
        <>
          <button onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <button
            onClick={() => selected && dispatch.mutate(selected)}
            disabled={!selected || dispatch.pending}
            className="btn-primary"
          >
            {dispatch.pending ? <Spinner /> : "Dispatch this truck"}
          </button>
        </>
      }
    >
      {loading && (
        <div className="space-y-3">
          <Skeleton className="h-14" />
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      )}

      {error && (
        <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
          {error}
        </p>
      )}

      {data && (
        <div className="space-y-4">
          {data.narrative && (
            <div className="rounded-xl bg-purple-50 p-4 dark:bg-purple-500/10">
              <div className="mb-1.5 flex items-center gap-2">
                <Sparkles className="h-3.5 w-3.5 text-purple-600 dark:text-purple-400" />
                <span className="text-xs font-bold text-purple-900 dark:text-purple-200">
                  System recommendation
                </span>
                <AiBadge source={data.ai_source} className="ml-auto" />
              </div>
              <p className="text-xs leading-relaxed text-purple-900/80 dark:text-purple-200/80">
                {data.narrative}
              </p>
            </div>
          )}

          {data.candidates.length === 0 ? (
            <EmptyState
              icon={<AlertTriangle className="h-5 w-5" />}
              title="No truck can serve this station right now"
              description="Every vehicle failed the payload, availability or driving-hour checks. Wait for one to return, or reduce the load to be hauled."
            />
          ) : (
            <div className="space-y-2.5">
              {data.candidates.map((c) => (
                <button
                  key={c.truck_id}
                  onClick={() => setPicked(c.truck_id)}
                  className={cn(
                    "w-full rounded-2xl border p-4 text-left transition",
                    selected === c.truck_id
                      ? "border-brand-500 bg-brand-50 ring-2 ring-brand-500/20 dark:bg-brand-500/10"
                      : "hover:border-brand-300 hover:surface-2",
                  )}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <span
                        className={cn(
                          "grid h-7 w-7 shrink-0 place-items-center rounded-lg text-xs font-extrabold",
                          c.rank === 1 ? "bg-brand-600 text-white" : "surface-2 text-muted",
                        )}
                      >
                        {c.rank}
                      </span>
                      <div>
                        <p className="text-sm font-bold">{c.reg_number}</p>
                        <p className="text-[11px] text-muted">
                          {kg(c.capacity_kg, 0)} payload · {(c.distance_km / 2).toFixed(1)} km away
                        </p>
                      </div>
                    </div>
                    {c.recommended && (
                      <Chip className="bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25">
                        <Trophy className="h-3 w-3" /> Best choice
                      </Chip>
                    )}
                  </div>

                  <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
                    <Metric
                      icon={<Fuel className="h-3 w-3" />}
                      label="Fuel / tonne"
                      value={`${c.fuel_per_tonne.toFixed(2)} L`}
                    />
                    <Metric
                      icon={<GaugeIcon className="h-3 w-3" />}
                      label="Leaves at"
                      value={pct(c.utilisation_pct)}
                    />
                    <Metric
                      icon={<Clock className="h-3 w-3" />}
                      label="Hours left"
                      value={`${c.hours_remaining.toFixed(1)} h`}
                    />
                    <Metric
                      icon={<Truck className="h-3 w-3" />}
                      label="Round trip"
                      value={`${hours(c.est_duration_hours)}`}
                    />
                  </div>

                  <ul className="mt-3 space-y-1">
                    {c.reasons.map((r, i) => (
                      <li key={i} className="flex items-start gap-1.5 text-[11px] text-muted">
                        <span className="mt-1 h-1 w-1 shrink-0 rounded-full bg-current" />
                        {r}
                      </li>
                    ))}
                  </ul>

                  <p className="mt-2.5 text-[10px] text-muted">
                    Estimated burn {litres(c.est_fuel_litres)} · carries {kg(c.payload_kg)}
                  </p>
                </button>
              ))}
            </div>
          )}

          {data.rejected.length > 0 && (
            <details className="rounded-xl surface-2 px-4 py-3">
              <summary className="cursor-pointer text-xs font-semibold text-muted">
                {data.rejected.length} truck{data.rejected.length === 1 ? "" : "s"} were excluded
              </summary>
              <ul className="mt-2.5 space-y-1.5">
                {data.rejected.map((r) => (
                  <li key={r.reg_number} className="text-[11px] text-muted">
                    <span className="font-semibold">{r.reg_number}</span> — {r.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}

          <p className="text-center text-[11px] text-muted">
            The system ranks and explains. You make the final call.
          </p>

          {dispatch.error && (
            <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
              {dispatch.error.message}
            </p>
          )}
        </div>
      )}
    </Modal>
  );
}

function Metric({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-lg surface-2 px-2.5 py-2">
      <p className="flex items-center gap-1 text-[9px] font-semibold uppercase tracking-wide text-muted">
        {icon}
        {label}
      </p>
      <p className="mt-0.5 text-xs font-bold tabular-nums">{value}</p>
    </div>
  );
}

function LandfillSkeleton() {
  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Card key={i} className="p-5">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="mt-3 h-7 w-16" />
          </Card>
        ))}
      </div>
      <Card className="p-5">
        <Skeleton className="h-4 w-52" />
        <div className="mt-4 space-y-3">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-14" />
          ))}
        </div>
      </Card>
    </div>
  );
}

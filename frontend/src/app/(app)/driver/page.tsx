"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Gauge,
  MapPin,
  Navigation,
  Play,
  Route as RouteIcon,
  Scale,
  Sparkles,
  Truck,
  Undo2,
} from "lucide-react";
import { useCallback, useState } from "react";

import {
  Card,
  CardHeader,
  Chip,
  EmptyState,
  FillBar,
  Modal,
  PriorityChip,
  Skeleton,
  Spinner,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { api } from "@/lib/api";
import { cn, duration, kg, timeAgo } from "@/lib/utils";

interface QueueItem {
  id: string;
  house_id: string;
  house_code: string;
  address: string;
  lat: number;
  lng: number;
  est_kg: number;
  priority: string;
  wait_hours: number;
  distance_km: number;
  eta_minutes: number;
  sequence: number;
  reason: string;
}

interface QueueResponse {
  items: QueueItem[];
  meta: {
    total_km: number;
    total_minutes: number;
    total_kg: number;
    improvement_pct: number;
    deferred: number;
    available_kg: number;
  };
  van: {
    id: string;
    reg_number: string;
    capacity_kg: number;
    current_load_kg: number;
    available_kg: number;
    load_pct: number;
    status: string;
    trips_today: number;
    trips_remaining: number;
  };
}

interface Trip {
  id: string;
  trip_number: number;
  status: string;
  collected_kg: number;
  stops: number;
  started_at: string;
}

export default function DriverPage() {
  const queue = useApi<QueueResponse>("/driver/queue", { pollMs: 60_000 });
  const trip = useApi<Trip | null>("/driver/current-trip", { pollMs: 60_000 });
  const [target, setTarget] = useState<QueueItem | null>(null);
  const toast = useToast();

  const refreshAll = useCallback(() => {
    queue.refresh();
    trip.refresh();
  }, [queue, trip]);

  useRealtime(["request.created", "request.completed", "request.cancelled", "trip.confirmed"], refreshAll);

  const start = useMutation(async () => {
    await api.post("/van-trips/start", {});
    toast.push({ kind: "success", title: "Trip started", body: "Drive safely." });
    refreshAll();
  });

  const goBack = useMutation(async (tripId: string) => {
    await api.post(`/van-trips/${tripId}/return`);
    toast.push({
      kind: "info",
      title: "Heading back to the station",
      body: "The manager will weigh your load on arrival.",
    });
    refreshAll();
  });

  if (queue.loading && !queue.data) return <DriverSkeleton />;

  const van = queue.data?.van;
  const meta = queue.data?.meta;
  const items = queue.data?.items ?? [];
  const active = trip.data;

  return (
    <div className="mx-auto max-w-3xl space-y-4 pb-24">
      {/* ------------------------------------------------- van status */}
      {van && (
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b px-5 py-4">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl bg-brand-600 text-white">
                <Truck className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-bold tracking-tight">{van.reg_number}</p>
                <p className="text-xs text-muted">
                  Trip {van.trips_today} of 2 today
                </p>
              </div>
            </div>
            <TripPips used={van.trips_today} />
          </div>

          <div className="p-5">
            <div className="flex items-end justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">
                  Carrying
                </p>
                <p className="mt-1 text-2xl font-extrabold tabular-nums">
                  {kg(van.current_load_kg)}
                  <span className="ml-1.5 text-sm font-semibold text-muted">
                    of {kg(van.capacity_kg, 0)}
                  </span>
                </p>
              </div>
              <div className="text-right">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">
                  Space left
                </p>
                <p className="mt-1 text-xl font-bold tabular-nums text-brand-600 dark:text-brand-400">
                  {kg(van.available_kg)}
                </p>
              </div>
            </div>
            <FillBar value={van.load_pct} className="mt-3" height="h-2.5" />

            {van.load_pct >= 90 && (
              <div className="mt-3 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>
                  Almost full. Head back to the station to unload before collecting more.
                </span>
              </div>
            )}
          </div>
        </Card>
      )}

      {/* --------------------------------------------- trip controls */}
      {!active && van && (
        <Card className="p-5">
          {van.trips_remaining > 0 ? (
            <>
              <p className="text-sm font-bold">Ready to start trip {van.trips_today + 1}?</p>
              <p className="mt-1 text-xs text-muted">
                {items.length} household{items.length === 1 ? "" : "s"} are waiting in your area.
              </p>
              <button
                onClick={() => start.mutate()}
                disabled={start.pending}
                className="btn-primary mt-4 w-full py-3.5"
              >
                {start.pending ? <Spinner /> : <><Play className="h-4 w-4" /> Start trip</>}
              </button>
              {start.error && (
                <p className="mt-3 rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
                  {start.error.message}
                </p>
              )}
            </>
          ) : (
            <div className="flex items-start gap-3">
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-brand-600" />
              <div>
                <p className="text-sm font-bold">Both trips completed</p>
                <p className="mt-1 text-xs text-muted">
                  You have used your two trips for today. Remaining pickups will be assigned to
                  another van.
                </p>
              </div>
            </div>
          )}
        </Card>
      )}

      {active && (
        <Card className="border-brand-300 p-5 dark:border-brand-500/40">
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-pulse-ring rounded-full bg-brand-500" />
                  <span className="relative h-2 w-2 rounded-full bg-brand-500" />
                </span>
                <p className="text-sm font-bold">Trip {active.trip_number} in progress</p>
              </div>
              <p className="mt-1 text-xs text-muted">
                {active.stops} stop{active.stops === 1 ? "" : "s"} · {kg(active.collected_kg)}{" "}
                collected · started {timeAgo(active.started_at)}
              </p>
            </div>
            <button
              onClick={() => goBack.mutate(active.id)}
              disabled={goBack.pending}
              className="btn-secondary btn-sm shrink-0"
            >
              {goBack.pending ? <Spinner className="h-3 w-3" /> : <><Undo2 className="h-3.5 w-3.5" /> Return</>}
            </button>
          </div>
        </Card>
      )}

      {/* --------------------------------------------- optimised route */}
      <Card>
        <CardHeader
          title="Your pickup queue"
          subtitle={
            meta && items.length
              ? `${meta.total_km.toFixed(1)} km · about ${duration(meta.total_minutes)} · ${kg(meta.total_kg)} expected`
              : "Ordered by urgency and distance"
          }
          icon={<RouteIcon className="h-4 w-4" />}
          action={
            meta && meta.improvement_pct > 0 ? (
              <Chip className="bg-purple-50 text-purple-700 ring-purple-600/20 dark:bg-purple-500/10 dark:text-purple-300 dark:ring-purple-400/25">
                <Sparkles className="h-3 w-3" />
                {meta.improvement_pct.toFixed(0)}% shorter
              </Chip>
            ) : null
          }
        />

        {items.length === 0 ? (
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" />}
            title="No pickups waiting"
            description="Every household in your area has been served. New requests will appear here the moment they are raised."
          />
        ) : (
          <ul className="divide-y">
            <AnimatePresence initial={false}>
              {items.map((item) => (
                <motion.li
                  key={item.id}
                  layout
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, height: 0 }}
                  className="p-4"
                >
                  <div className="flex items-start gap-3">
                    <div
                      className={cn(
                        "grid h-8 w-8 shrink-0 place-items-center rounded-lg text-xs font-extrabold",
                        item.sequence === 1
                          ? "bg-brand-600 text-white"
                          : "surface-2 text-muted",
                      )}
                    >
                      {item.sequence}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-bold">{item.house_code}</span>
                        <PriorityChip priority={item.priority} />
                        {item.wait_hours >= 12 && (
                          <Chip className="bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25">
                            Overdue
                          </Chip>
                        )}
                      </div>
                      <p className="mt-1 flex items-start gap-1.5 text-xs text-muted">
                        <MapPin className="mt-0.5 h-3 w-3 shrink-0" />
                        <span className="line-clamp-2">{item.address}</span>
                      </p>
                      <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
                        <span className="font-semibold text-brand-600 dark:text-brand-400">
                          ~{kg(item.est_kg)}
                        </span>
                        <span>{item.distance_km.toFixed(1)} km</span>
                        <span>{duration(item.eta_minutes)} away</span>
                        <span>waited {item.wait_hours.toFixed(1)} h</span>
                      </p>
                      <p className="mt-1.5 flex items-start gap-1.5 rounded-lg surface-2 px-2.5 py-1.5 text-[11px] text-muted">
                        <Sparkles className="mt-0.5 h-3 w-3 shrink-0 text-purple-500" />
                        {item.reason}
                      </p>
                    </div>
                  </div>

                  <div className="mt-3 flex gap-2">
                    <a
                      href={`https://www.openstreetmap.org/directions?to=${item.lat}%2C${item.lng}`}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="btn-secondary btn-sm flex-1"
                    >
                      <Navigation className="h-3.5 w-3.5" />
                      Navigate
                    </a>
                    <button
                      onClick={() => setTarget(item)}
                      disabled={!active}
                      title={active ? undefined : "Start your trip first"}
                      className="btn-primary btn-sm flex-1"
                    >
                      <Scale className="h-3.5 w-3.5" />
                      Log collection
                    </button>
                  </div>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        )}
      </Card>

      {target && active && (
        <CollectModal
          item={target}
          tripId={active.id}
          availableKg={van?.available_kg ?? 0}
          onClose={() => setTarget(null)}
          onDone={() => {
            setTarget(null);
            refreshAll();
          }}
        />
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- pieces */

function TripPips({ used }: { used: number }) {
  return (
    <div className="flex gap-1.5" aria-label={`${used} of 2 trips used today`}>
      {[0, 1].map((i) => (
        <span
          key={i}
          className={cn(
            "h-2 w-7 rounded-full transition-colors",
            i < used ? "bg-brand-500" : "surface-2 ring-1 ring-inset ring-[rgb(var(--border))]",
          )}
        />
      ))}
    </div>
  );
}

function CollectModal({
  item,
  tripId,
  availableKg,
  onClose,
  onDone,
}: {
  item: QueueItem;
  tripId: string;
  availableKg: number;
  onClose: () => void;
  onDone: () => void;
}) {
  const [weight, setWeight] = useState(item.est_kg.toFixed(1));
  const toast = useToast();
  const value = Number(weight) || 0;
  const wouldOverflow = value > availableKg;

  const submit = useMutation(async () => {
    const res = await api.post<{ van_load_kg: number; remaining_capacity_kg: number }>(
      `/van-trips/${tripId}/collect`,
      {
        house_id: item.house_id,
        logged_kg: value,
        request_id: item.id,
        lat: item.lat,
        lng: item.lng,
      },
    );
    toast.push({
      kind: "success",
      title: `${kg(value)} collected from ${item.house_code}`,
      body: `${kg(res.remaining_capacity_kg)} of space left. The resident has been notified.`,
    });
    onDone();
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={`Log collection · ${item.house_code}`}
      description="Enter the weight you actually collected."
      footer={
        <>
          <button onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <button
            onClick={() => submit.mutate()}
            disabled={submit.pending || value <= 0 || wouldOverflow}
            className="btn-primary"
          >
            {submit.pending ? <Spinner /> : <>Confirm <ArrowRight className="h-4 w-4" /></>}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <div>
          <label htmlFor="weight" className="label">
            Weight collected
          </label>
          <div className="relative">
            <input
              id="weight"
              type="number"
              inputMode="decimal"
              min={0.1}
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

        <div className="flex gap-2">
          {[-2, -1, +1, +2].map((d) => (
            <button
              key={d}
              onClick={() => setWeight(Math.max(0.1, value + d).toFixed(1))}
              className="btn-secondary btn-sm flex-1"
            >
              {d > 0 ? `+${d}` : d}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 rounded-xl surface-2 px-3.5 py-2.5 text-xs">
          <Gauge className="h-3.5 w-3.5 shrink-0 text-muted" />
          <span className="text-muted">Space available</span>
          <span className="ml-auto font-bold tabular-nums">{kg(availableKg)}</span>
        </div>

        {wouldOverflow && (
          <p className="flex items-start gap-2 rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            That exceeds your remaining capacity by {kg(value - availableKg)}. Return to the
            station to unload first.
          </p>
        )}

        {submit.error && (
          <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            {submit.error.message}
          </p>
        )}
      </div>
    </Modal>
  );
}

function DriverSkeleton() {
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Card className="p-5">
        <Skeleton className="h-5 w-32" />
        <Skeleton className="mt-4 h-8 w-40" />
        <Skeleton className="mt-3 h-2.5" />
      </Card>
      <Card className="p-5">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="mt-4 h-11" />
      </Card>
      <Card className="p-5">
        <Skeleton className="h-4 w-36" />
        <div className="mt-4 space-y-4">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      </Card>
    </div>
  );
}

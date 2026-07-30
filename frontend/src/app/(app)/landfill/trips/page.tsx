"use client";

import { Activity, AlertTriangle, Fuel } from "lucide-react";
import { useCallback } from "react";

import {
  Card,
  CardHeader,
  Chip,
  EmptyState,
  Skeleton,
  Spinner,
  StatusChip,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { api } from "@/lib/api";
import { hours, kg, litres, timeAgo } from "@/lib/utils";

interface Trip {
  id: string;
  truck_reg: string | null;
  sts_code: string | null;
  status: string;
  loaded_kg: number;
  received_kg: number | null;
  variance_kg: number | null;
  is_flagged: boolean;
  fuel_litres: number;
  predicted_fuel_litres: number;
  duration_hours: number;
  dispatched_at: string;
  progress_pct: number;
}

const NEXT: Record<string, { label: string; endpoint: string; amount?: boolean }> = {
  DISPATCHED: { label: "Log arrival at STS", endpoint: "arrive-sts" },
  AT_STS: { label: "Log amount loaded", endpoint: "load", amount: true },
  LOADED: { label: "Log departure", endpoint: "depart-sts" },
  DEPARTED_STS: { label: "Log landfill entry", endpoint: "landfill-entry" },
  AT_LANDFILL: { label: "Log amount received", endpoint: "receive", amount: true },
  RECEIVED: { label: "Log exit — close chain", endpoint: "exit" },
};

export default function HaulLog() {
  const trips = useApi<Trip[]>("/truck-trips?limit=60", { pollMs: 45_000 });
  const toast = useToast();

  const refresh = useCallback(() => trips.refresh(), [trips]);
  useRealtime(
    ["truck.dispatched", "truck.arrived_sts", "truck.loaded", "truck.departed_sts",
     "truck.entered_landfill", "truck.received", "truck.completed"],
    refresh,
  );

  const advance = useMutation(async (trip: Trip) => {
    const step = NEXT[trip.status];
    if (!step) return;
    const amount = step.amount
      ? trip.status === "AT_STS"
        ? Number(prompt("Amount loaded (kg)", "3000") ?? 0)
        : Number(prompt("Amount received (kg)", String(trip.loaded_kg)) ?? 0)
      : undefined;
    if (step.amount && (!amount || amount <= 0)) return;
    await api.post(
      `/truck-trips/${trip.id}/${step.endpoint}`,
      step.amount ? { amount_kg: amount } : undefined,
    );
    toast.push({ kind: "success", title: `${step.label} recorded` });
    refresh();
  });

  return (
    <Card>
      <CardHeader
        title="Haul log"
        subtitle="Every STS-to-landfill trip with its six logged stages, fuel and duration"
        icon={<Activity className="h-4 w-4" />}
      />
      {trips.loading && !trips.data ? (
        <div className="space-y-2 p-5">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      ) : trips.data?.length ? (
        <ul className="divide-y">
          {trips.data.map((t) => {
            const step = NEXT[t.status];
            return (
              <li key={t.id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-bold">{t.truck_reg}</span>
                  <span className="text-xs text-muted">→ {t.sts_code}</span>
                  <StatusChip status={t.status} pulse />
                  {t.is_flagged && (
                    <Chip className="bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25">
                      <AlertTriangle className="h-3 w-3" /> Variance
                    </Chip>
                  )}
                  <span className="ml-auto text-[11px] text-muted">{timeAgo(t.dispatched_at)}</span>
                </div>

                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
                  <span>Loaded {kg(t.loaded_kg)}</span>
                  {t.received_kg !== null && <span>Received {kg(t.received_kg)}</span>}
                  {t.variance_kg !== null && t.variance_kg !== 0 && (
                    <span className={t.is_flagged ? "font-semibold text-signal-critical" : ""}>
                      Variance {t.variance_kg > 0 ? "+" : ""}
                      {t.variance_kg.toFixed(0)} kg
                    </span>
                  )}
                  {t.fuel_litres > 0 && (
                    <span className="flex items-center gap-1">
                      <Fuel className="h-3 w-3" />
                      {litres(t.fuel_litres)}
                      {t.predicted_fuel_litres > 0 &&
                        ` (predicted ${litres(t.predicted_fuel_litres)})`}
                    </span>
                  )}
                  {t.duration_hours > 0 && <span>{hours(t.duration_hours)}</span>}
                </div>

                {step && (
                  <button
                    onClick={() => advance.mutate(t)}
                    disabled={advance.pending}
                    className="btn-secondary btn-sm mt-3"
                  >
                    {advance.pending ? <Spinner className="h-3 w-3" /> : step.label}
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <EmptyState icon={<Activity className="h-5 w-5" />} title="No hauls recorded yet" />
      )}
    </Card>
  );
}

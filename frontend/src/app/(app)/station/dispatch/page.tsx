"use client";

import { CheckCircle2, Truck } from "lucide-react";
import { useCallback } from "react";

import {
  Card,
  CardHeader,
  EmptyState,
  PriorityChip,
  Skeleton,
  Spinner,
  StatusChip,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { api } from "@/lib/api";
import { duration, kg, pct, timeAgo } from "@/lib/utils";

interface Request {
  id: string;
  pending_kg: number;
  sts_fill_pct: number;
  priority: string;
  status: string;
  waiting_minutes: number;
  requested_at: string;
}

interface Trip {
  id: string;
  truck_reg: string | null;
  status: string;
  loaded_kg: number;
  received_kg: number | null;
  dispatched_at: string;
  arrived_sts_at: string | null;
}

const NEXT_ACTION: Record<string, { label: string; endpoint: string; needsAmount: boolean }> = {
  DISPATCHED: { label: "Log arrival", endpoint: "arrive-sts", needsAmount: false },
  AT_STS: { label: "Log amount loaded", endpoint: "load", needsAmount: true },
  LOADED: { label: "Log departure", endpoint: "depart-sts", needsAmount: false },
};

export default function StationDispatchPage() {
  const requests = useApi<Request[]>("/truck-requests?limit=30", { pollMs: 45_000 });
  const trips = useApi<Trip[]>("/truck-trips?active_only=true", { pollMs: 45_000 });
  const toast = useToast();

  const refreshAll = useCallback(() => {
    requests.refresh();
    trips.refresh();
  }, [requests, trips]);

  useRealtime(
    ["truck_request.created", "truck.dispatched", "truck.arrived_sts", "truck.loaded", "truck.departed_sts"],
    refreshAll,
  );

  const raise = useMutation(async () => {
    await api.post("/truck-requests", {});
    toast.push({ kind: "success", title: "Truck requested" });
    refreshAll();
  });

  const advance = useMutation(async (tripId: string, status: string, loadKg: number) => {
    const action = NEXT_ACTION[status];
    if (!action) return;
    await api.post(
      `/truck-trips/${tripId}/${action.endpoint}`,
      action.needsAmount ? { amount_kg: loadKg } : undefined,
    );
    toast.push({ kind: "success", title: `${action.label} recorded` });
    refreshAll();
  });

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title="Truck requests"
          subtitle="Ask the landfill for a haul when this station is filling up"
          icon={<Truck className="h-4 w-4" />}
          action={
            <button onClick={() => raise.mutate()} disabled={raise.pending} className="btn-primary btn-sm">
              {raise.pending ? <Spinner className="h-3 w-3" /> : "Request a truck"}
            </button>
          }
        />
        {raise.error && (
          <p className="mx-5 mt-4 rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            {raise.error.message}
          </p>
        )}
        {requests.loading && !requests.data ? (
          <div className="space-y-2 p-5">
            {[0, 1].map((i) => (
              <Skeleton key={i} className="h-14" />
            ))}
          </div>
        ) : requests.data?.length ? (
          <ul className="divide-y">
            {requests.data.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-sm font-semibold">{kg(r.pending_kg)} to haul</span>
                    <PriorityChip priority={r.priority} />
                    <StatusChip status={r.status} />
                  </div>
                  <p className="mt-0.5 text-xs text-muted">
                    Station was {pct(r.sts_fill_pct)} full · raised {timeAgo(r.requested_at)}
                    {r.status === "PENDING" && ` · waiting ${duration(r.waiting_minutes)}`}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" />}
            title="No open requests"
            description="Raise one when the station approaches its dispatch threshold."
          />
        )}
      </Card>

      <Card>
        <CardHeader
          title="Trucks at your station"
          subtitle="Log arrival, the amount loaded, and departure for each haul"
          icon={<Truck className="h-4 w-4" />}
        />
        {trips.data?.length ? (
          <ul className="divide-y">
            {trips.data.map((t) => {
              const action = NEXT_ACTION[t.status];
              return (
                <li key={t.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-bold">{t.truck_reg}</span>
                      <StatusChip status={t.status} pulse />
                    </div>
                    <p className="mt-0.5 text-xs text-muted">
                      Dispatched {timeAgo(t.dispatched_at)}
                      {t.arrived_sts_at && ` · arrived ${timeAgo(t.arrived_sts_at)}`}
                      {t.loaded_kg > 0 && ` · carrying ${kg(t.loaded_kg)}`}
                    </p>
                  </div>
                  {action && (
                    <button
                      onClick={() => advance.mutate(t.id, t.status, 3000)}
                      disabled={advance.pending}
                      className="btn-primary btn-sm shrink-0"
                    >
                      {advance.pending ? <Spinner className="h-3 w-3" /> : action.label}
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        ) : (
          <EmptyState
            icon={<Truck className="h-5 w-5" />}
            title="No trucks en route"
            description="Once the landfill dispatches a vehicle it will appear here for logging."
          />
        )}
      </Card>
    </div>
  );
}

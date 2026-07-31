"use client";

import { AlertTriangle, CheckCircle2 } from "lucide-react";

import { Card, CardHeader, Chip, EmptyState, Skeleton, StatusChip } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { kg, timeAgo } from "@/lib/utils";

interface Trip {
  id: string;
  van_reg: string | null;
  driver_name: string | null;
  status: string;
  collected_kg: number;
  confirmed_kg: number | null;
  variance_kg: number | null;
  is_flagged: boolean;
  flag_reason: string | null;
  confirmed_at: string | null;
}

export default function FlaggedPage() {
  const trips = useApi<Trip[]>("/van-trips?status=FLAGGED&limit=60", { pollMs: 90_000 });
  useRealtime(["anomaly.detected", "trip.confirmed"], () => trips.refresh());

  return (
    <div className="space-y-5">
      <Card className="p-5">
        <div className="flex items-start gap-3">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-amber-50 text-signal-medium dark:bg-amber-500/10">
            <AlertTriangle className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold">Flagged trips</h2>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-muted">
              A trip is flagged when the weight the driver logged at the doorstep differs from the
              station scale by more than the 5% tolerance. It is a data-quality signal, not an
              accusation — most are scale drift or spillage. Review each one with the people
              involved.
            </p>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader title="Awaiting review" subtitle="Ordered by most recent" />
        {trips.loading && !trips.data ? (
          <div className="space-y-2 p-5">
            {[0, 1].map((i) => (
              <Skeleton key={i} className="h-20" />
            ))}
          </div>
        ) : trips.data?.length ? (
          <ul className="divide-y">
            {trips.data.map((t) => (
              <li key={t.id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-bold">{t.van_reg}</span>
                  <span className="text-xs text-muted">{t.driver_name}</span>
                  <StatusChip status={t.status} />
                  <span className="ml-auto text-[11px] text-muted">{timeAgo(t.confirmed_at)}</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  <Chip className="surface-2 text-muted ring-transparent">
                    Declared <span className="font-bold">{kg(t.collected_kg)}</span>
                  </Chip>
                  <Chip className="surface-2 text-muted ring-transparent">
                    Station <span className="font-bold">{kg(t.confirmed_kg)}</span>
                  </Chip>
                  <Chip className="bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25">
                    {t.variance_kg && t.variance_kg > 0 ? "+" : ""}
                    {t.variance_kg?.toFixed(1)} kg
                  </Chip>
                </div>
                {t.flag_reason && <p className="mt-2 text-xs text-muted">{t.flag_reason}</p>}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" />}
            title="No flagged trips"
            description="Every reconciliation in your area is within tolerance."
          />
        )}
      </Card>
    </div>
  );
}

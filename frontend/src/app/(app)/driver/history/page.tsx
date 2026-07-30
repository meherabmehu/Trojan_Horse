"use client";

import { Activity, AlertTriangle } from "lucide-react";

import { Card, CardHeader, Chip, EmptyState, Skeleton, Stat, StatusChip } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { dateLabel, kg, num } from "@/lib/utils";

interface Trip {
  id: string;
  trip_number: number;
  status: string;
  collected_kg: number;
  confirmed_kg: number | null;
  variance_kg: number | null;
  is_flagged: boolean;
  flag_reason: string | null;
  distance_km: number;
  stops: number;
  started_at: string;
}

export default function DriverHistory() {
  const { data, loading } = useApi<Trip[]>("/van-trips?limit=60");

  const trips = data ?? [];
  const total = trips.reduce((s, t) => s + (t.confirmed_kg ?? t.collected_kg), 0);
  const flagged = trips.filter((t) => t.is_flagged).length;
  const distance = trips.reduce((s, t) => s + t.distance_km, 0);

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Total collected" value={kg(total)} hint={`${trips.length} trips`} tone="brand" />
        <Stat label="Distance driven" value={`${num(distance, 1)} km`} hint="across all trips" />
        <Stat
          label="Flagged trips"
          value={num(flagged)}
          hint={flagged ? "weight variance reviews" : "a clean record"}
          tone={flagged > 0 ? "warning" : "brand"}
        />
      </div>

      <Card>
        <CardHeader
          title="Your trips"
          subtitle="Every run you have completed, with the station's confirmation"
          icon={<Activity className="h-4 w-4" />}
        />
        {loading ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : trips.length ? (
          <ul className="divide-y">
            {trips.map((t) => (
              <li key={t.id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-bold">
                    {dateLabel(t.started_at)} · trip {t.trip_number}
                  </span>
                  <StatusChip status={t.status} />
                  <span className="ml-auto text-xs font-semibold tabular-nums">
                    {kg(t.confirmed_kg ?? t.collected_kg)}
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted">
                  {t.stops} stop{t.stops === 1 ? "" : "s"} · {t.distance_km.toFixed(1)} km ·
                  declared {kg(t.collected_kg)}
                  {t.confirmed_kg !== null && ` · station recorded ${kg(t.confirmed_kg)}`}
                </p>
                {t.is_flagged && t.flag_reason && (
                  <p className="mt-2 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2 text-[11px] text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
                    <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                    {t.flag_reason}
                  </p>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon={<Activity className="h-5 w-5" />} title="No trips yet" />
        )}
      </Card>
    </div>
  );
}

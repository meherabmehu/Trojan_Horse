"use client";

import { PackageCheck } from "lucide-react";

import { Card, CardHeader, EmptyState, Skeleton, StatusChip } from "@/components/ui";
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
  stops: number;
  started_at: string;
  confirmed_at: string | null;
}

export default function InboundPage() {
  const trips = useApi<Trip[]>("/van-trips?limit=60", { pollMs: 60_000 });
  useRealtime(["van.returned", "trip.confirmed", "van.trip_started"], () => trips.refresh());

  return (
    <Card>
      <CardHeader
        title="Van trips"
        subtitle="Every run into this station, with its declared and confirmed weight"
        icon={<PackageCheck className="h-4 w-4" />}
      />
      {trips.loading && !trips.data ? (
        <div className="space-y-2 p-5">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-12" />
          ))}
        </div>
      ) : trips.data?.length ? (
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="surface-2">
              <tr>
                {["Van", "Driver", "Stops", "Declared", "Confirmed", "Variance", "Status", "When"].map(
                  (h) => (
                    <th
                      key={h}
                      className="whitespace-nowrap px-4 py-2.5 text-left text-[10px] font-bold uppercase tracking-wide text-muted"
                    >
                      {h}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody className="divide-y">
              {trips.data.map((t) => (
                <tr key={t.id} className="transition hover:surface-2">
                  <td className="whitespace-nowrap px-4 py-3 text-xs font-bold">{t.van_reg}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs">{t.driver_name ?? "—"}</td>
                  <td className="px-4 py-3 text-xs tabular-nums">{t.stops}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs tabular-nums">
                    {kg(t.collected_kg)}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs tabular-nums">
                    {t.confirmed_kg !== null ? kg(t.confirmed_kg) : "—"}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs tabular-nums">
                    {t.variance_kg !== null ? (
                      <span className={t.is_flagged ? "font-bold text-signal-critical" : "text-muted"}>
                        {t.variance_kg > 0 ? "+" : ""}
                        {t.variance_kg.toFixed(1)} kg
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <StatusChip status={t.status} />
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-[11px] text-muted">
                    {timeAgo(t.confirmed_at ?? t.started_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState icon={<PackageCheck className="h-5 w-5" />} title="No trips recorded yet" />
      )}
    </Card>
  );
}

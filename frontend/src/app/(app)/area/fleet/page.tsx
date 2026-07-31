"use client";

import { Truck, Warehouse } from "lucide-react";

import { Card, CardHeader, EmptyState, FillBar, Skeleton, StatusChip } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { kg, timeAgo } from "@/lib/utils";

interface Station {
  id: string;
  code: string;
  name: string;
  fill_pct: number;
  current_load_kg: number;
  capacity_kg: number;
  last_emptied_at: string | null;
}

interface Van {
  id: string;
  reg_number: string;
  driver_name: string | null;
  capacity_kg: number;
  current_load_kg: number;
  load_pct: number;
  status: string;
  trips_today: number;
  trips_remaining: number;
}

export default function AreaFleetPage() {
  const stations = useApi<Station[]>("/sts", { pollMs: 60_000 });
  const vans = useApi<Van[]>("/vans", { pollMs: 45_000 });

  useRealtime(["sts.load_changed", "van.load_changed", "van.trip_started"], () => {
    stations.refresh();
    vans.refresh();
  });

  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Card>
        <CardHeader
          title="Stations in your area"
          subtitle="Live fill level for each transfer station"
          icon={<Warehouse className="h-4 w-4" />}
        />
        {stations.loading && !stations.data ? (
          <div className="space-y-2 p-5">
            {[0, 1].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : stations.data?.length ? (
          <ul className="divide-y">
            {stations.data.map((s) => (
              <li key={s.id} className="px-5 py-3.5">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-bold">{s.code}</p>
                    <p className="truncate text-xs text-muted">{s.name}</p>
                  </div>
                  <p className="shrink-0 text-[11px] text-muted">
                    emptied {s.last_emptied_at ? timeAgo(s.last_emptied_at) : "never"}
                  </p>
                </div>
                <FillBar value={s.fill_pct} showLabel className="mt-2" />
                <p className="mt-1 text-[11px] text-muted">
                  {kg(s.current_load_kg)} of {kg(s.capacity_kg, 0)}
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon={<Warehouse className="h-5 w-5" />} title="No stations assigned" />
        )}
      </Card>

      <Card>
        <CardHeader
          title="Vans"
          subtitle="Load, status and daily trip usage"
          icon={<Truck className="h-4 w-4" />}
        />
        {vans.data?.length ? (
          <ul className="scroll-thin max-h-[36rem] divide-y overflow-y-auto">
            {vans.data.map((v) => (
              <li key={v.id} className="px-5 py-3.5">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold">{v.reg_number}</p>
                    <p className="truncate text-xs text-muted">{v.driver_name ?? "Unassigned"}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <span
                      className={`text-[10px] font-bold ${v.trips_remaining === 0 ? "text-signal-medium" : "text-muted"}`}
                    >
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
          <EmptyState icon={<Truck className="h-5 w-5" />} title="No vans assigned" />
        )}
      </Card>
    </div>
  );
}

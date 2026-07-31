"use client";

import {
  AlertTriangle,
  Clock,
  Home,
  MessageSquare,
  Recycle,
  Truck,
  Warehouse,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ColumnChart, TrendChart } from "@/components/charts";
import {
  Card,
  CardHeader,
  Chip,
  EmptyState,
  FillBar,
  Skeleton,
  Stat,
  Tabs,
} from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { dateLabel, kg, num, pct, timeAgo } from "@/lib/utils";

interface Summary {
  total_waste_tonnes: number;
  collections: number;
  avg_wait_hours: number;
  pending_requests: number;
  overdue_requests: number;
  flagged_trips: number;
  open_anomalies: number;
  active_vans: number;
  stations: number;
  stations_near_full: number;
}

interface StationRow {
  id: string;
  code: string;
  name: string;
  fill_pct: number;
  current_load_kg: number;
  capacity_kg: number;
  pending_request: boolean;
  last_emptied_at: string | null;
}

interface Point {
  day: string;
  kg: number;
  avg_wait_hours: number;
}

interface DriverRow {
  driver_id: string;
  name: string;
  trust_score: number;
  trips: number;
  kg: number;
  flagged: number;
}

const WINDOWS = [
  { id: "7", label: "7 days" },
  { id: "30", label: "30 days" },
  { id: "90", label: "90 days" },
];

export default function AreaPage() {
  const [days, setDays] = useState("30");
  const summary = useApi<Summary>(`/analytics/summary?days=${days}`, { deps: [days], pollMs: 90_000 });
  const trend = useApi<Point[]>(`/analytics/timeseries?days=${days}`, { deps: [days] });
  const stations = useApi<StationRow[]>("/sts/all", { pollMs: 60_000 });
  const drivers = useApi<DriverRow[]>(`/analytics/drivers?days=${days}`, { deps: [days] });

  useRealtime(["sts.load_changed", "trip.confirmed", "anomaly.detected"], () => {
    summary.refresh();
    stations.refresh();
  });

  const s = summary.data;

  return (
    <div className="space-y-5">
      <Tabs tabs={WINDOWS} active={days} onChange={setDays} />

      {s ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Stat
            label="Collected"
            value={`${num(s.total_waste_tonnes, 1)} t`}
            hint={`${num(s.collections)} pickups`}
            icon={<Recycle className="h-4 w-4" />}
            tone="brand"
          />
          <Stat
            label="Average wait"
            value={`${s.avg_wait_hours.toFixed(1)} h`}
            hint={`${num(s.pending_requests)} pending`}
            icon={<Clock className="h-4 w-4" />}
            tone={s.overdue_requests > 0 ? "warning" : "default"}
          />
          <Stat
            label="Overdue pickups"
            value={num(s.overdue_requests)}
            hint="past the 12-hour target"
            icon={<AlertTriangle className="h-4 w-4" />}
            tone={s.overdue_requests > 0 ? "danger" : "default"}
          />
          <Stat
            label="Flagged trips"
            value={num(s.flagged_trips)}
            hint={`${num(s.open_anomalies)} open anomalies`}
            icon={<AlertTriangle className="h-4 w-4" />}
            tone={s.flagged_trips > 0 ? "warning" : "default"}
          />
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Card key={i} className="p-5">
              <Skeleton className="h-3 w-20" />
              <Skeleton className="mt-3 h-7 w-16" />
            </Card>
          ))}
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader
            title="Collection trend"
            subtitle="Daily volume in your area"
            icon={<Recycle className="h-4 w-4" />}
          />
          <div className="p-5 pt-3">
            {trend.data?.length ? (
              <TrendChart
                data={trend.data.map((p) => ({ ...p, label: dateLabel(p.day) }))}
                xKey="label"
                series={[{ key: "kg", name: "Collected" }]}
                unit="kg"
              />
            ) : (
              <Skeleton className="h-56" />
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Stations"
            subtitle="Fill level right now"
            icon={<Warehouse className="h-4 w-4" />}
          />
          {stations.data?.length ? (
            <ul className="divide-y">
              {stations.data.map((st) => (
                <li key={st.id} className="px-5 py-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold">{st.code}</span>
                    {st.pending_request && (
                      <Chip className="bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25">
                        Truck requested
                      </Chip>
                    )}
                  </div>
                  <FillBar value={st.fill_pct} showLabel className="mt-2" />
                  <p className="mt-1 text-[11px] text-muted">
                    {kg(st.current_load_kg)} of {kg(st.capacity_kg, 0)} · emptied{" "}
                    {st.last_emptied_at ? timeAgo(st.last_emptied_at) : "never"}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState icon={<Warehouse className="h-5 w-5" />} title="No stations in your area" />
          )}
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Driver performance"
          subtitle="Volume collected and reconciliation record over the window"
          icon={<Truck className="h-4 w-4" />}
          action={
            <Link href="/area/flagged" className="btn-ghost btn-sm">
              Review flagged trips
            </Link>
          }
        />
        {drivers.data?.length ? (
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="surface-2">
                <tr>
                  {["Driver", "Trips", "Collected", "Flagged", "Trust"].map((h, i) => (
                    <th
                      key={h}
                      className={`px-5 py-2.5 text-[10px] font-bold uppercase tracking-wide text-muted ${i === 0 ? "text-left" : "text-right"}`}
                    >
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y">
                {drivers.data.map((d) => (
                  <tr key={d.driver_id}>
                    <td className="px-5 py-3 text-xs font-semibold">{d.name}</td>
                    <td className="px-5 py-3 text-right text-xs tabular-nums">{d.trips}</td>
                    <td className="px-5 py-3 text-right text-xs tabular-nums">{kg(d.kg)}</td>
                    <td className="px-5 py-3 text-right text-xs tabular-nums">
                      {d.flagged > 0 ? (
                        <span className="font-bold text-signal-critical">{d.flagged}</span>
                      ) : (
                        <span className="text-muted">0</span>
                      )}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <span
                        className={`text-xs font-bold tabular-nums ${d.trust_score >= 95 ? "text-brand-600 dark:text-brand-400" : d.trust_score >= 85 ? "text-signal-medium" : "text-signal-critical"}`}
                      >
                        {pct(d.trust_score)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            icon={<Truck className="h-5 w-5" />}
            title="No driver activity in this window"
          />
        )}
      </Card>
    </div>
  );
}

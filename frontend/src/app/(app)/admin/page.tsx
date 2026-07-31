"use client";

import {
  Activity,
  AlertTriangle,
  Clock,
  Fuel,
  Gauge,
  Home,
  Recycle,
  Sparkles,
  TrendingDown,
  Truck,
  Warehouse,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ColumnChart, TrendChart } from "@/components/charts";
import {
  AiBadge,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  Skeleton,
  Stat,
  Tabs,
} from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { bdt, cn, dateLabel, kg, litres, num, pct } from "@/lib/utils";

interface Summary {
  window_days: number;
  total_waste_kg: number;
  total_waste_tonnes: number;
  collections: number;
  avg_wait_hours: number;
  pending_requests: number;
  overdue_requests: number;
  truck_trips: number;
  leakage_kg: number;
  leakage_pct: number;
  fuel_litres: number;
  fuel_cost_bdt: number;
  fuel_per_tonne: number;
  truck_utilisation_pct: number;
  flagged_trips: number;
  open_anomalies: number;
  active_vans: number;
  stations: number;
  stations_near_full: number;
  avg_sts_fill_pct: number;
}

interface Point {
  day: string;
  kg: number;
  collections: number;
  avg_wait_hours: number;
}

interface AreaRow {
  area_id: string;
  name: string;
  code: string;
  kg: number;
  collections: number;
}

interface Impact {
  metrics: {
    label: string;
    unit: string;
    baseline: number | null;
    current: number;
    delta_pct: number;
    better: "higher" | "lower";
    basis: string;
  }[];
  note: string;
}

interface Briefing {
  briefing: string;
  ai_source: string;
}

const WINDOWS = [
  { id: "7", label: "7 days" },
  { id: "30", label: "30 days" },
  { id: "90", label: "90 days" },
];

export default function AdminDashboard() {
  const [days, setDays] = useState("30");

  const summary = useApi<Summary>(`/analytics/summary?days=${days}`, {
    pollMs: 90_000,
    deps: [days],
  });
  const trend = useApi<Point[]>(`/analytics/timeseries?days=${days}`, { deps: [days] });
  const areas = useApi<AreaRow[]>(`/analytics/areas?days=${days}`, { deps: [days] });
  const impact = useApi<Impact>(`/analytics/impact?days=${days}`, { deps: [days] });
  const briefing = useApi<Briefing>("/ai/briefing");

  useRealtime(["sts.load_changed", "trip.confirmed", "truck.completed"], () => summary.refresh());

  const s = summary.data;

  return (
    <div className="space-y-5">
      {/* ------------------------------------------------- briefing */}
      <Card className="relative overflow-hidden border-brand-200 dark:border-brand-500/25">
        <div className="absolute -right-20 -top-20 h-56 w-56 rounded-full bg-brand-500/[0.06] blur-2xl" />
        <div className="relative flex items-start gap-3 p-5">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-600 text-white">
            <Sparkles className="h-4 w-4" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <p className="text-xs font-bold uppercase tracking-wide text-muted">
                Today&apos;s briefing
              </p>
              {briefing.data && <AiBadge source={briefing.data.ai_source} />}
            </div>
            {briefing.loading ? (
              <Skeleton className="mt-2 h-10" />
            ) : (
              <p className="mt-1.5 text-sm leading-relaxed">
                {briefing.data?.briefing ?? "No briefing available yet."}
              </p>
            )}
          </div>
        </div>
      </Card>

      {/* -------------------------------------------------- controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs tabs={WINDOWS} active={days} onChange={setDays} />
        <Link href="/admin/ask" className="btn-secondary btn-sm">
          <Sparkles className="h-3.5 w-3.5" />
          Ask the data
        </Link>
      </div>

      {/* ----------------------------------------------------- KPIs */}
      {summary.loading && !s ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Card key={i} className="p-5">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="mt-3 h-7 w-20" />
            </Card>
          ))}
        </div>
      ) : s ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat
              label="Waste collected"
              value={`${num(s.total_waste_tonnes, 1)} t`}
              hint={`${num(s.collections)} collections`}
              icon={<Recycle className="h-4 w-4" />}
              tone="brand"
            />
            <Stat
              label="Average citizen wait"
              value={`${s.avg_wait_hours.toFixed(1)} h`}
              hint={`${num(s.pending_requests)} pending · ${num(s.overdue_requests)} overdue`}
              icon={<Clock className="h-4 w-4" />}
              tone={s.overdue_requests > 0 ? "warning" : "default"}
            />
            <Stat
              label="Fuel consumed"
              value={litres(s.fuel_litres)}
              hint={`${bdt(s.fuel_cost_bdt)} · ${s.fuel_per_tonne.toFixed(2)} L per tonne`}
              icon={<Fuel className="h-4 w-4" />}
            />
            <Stat
              label="Unaccounted waste"
              value={kg(s.leakage_kg)}
              hint={`${pct(s.leakage_pct, 2)} of everything hauled`}
              icon={<TrendingDown className="h-4 w-4" />}
              tone={s.leakage_pct > 3 ? "danger" : "brand"}
            />
            <Stat
              label="Truck utilisation"
              value={pct(s.truck_utilisation_pct)}
              hint={`${num(s.truck_trips)} hauls completed`}
              icon={<Truck className="h-4 w-4" />}
            />
            <Stat
              label="Stations"
              value={`${s.stations_near_full} / ${s.stations}`}
              hint={`near full · ${pct(s.avg_sts_fill_pct)} average fill`}
              icon={<Warehouse className="h-4 w-4" />}
              tone={s.stations_near_full > 0 ? "warning" : "default"}
            />
            <Stat
              label="Vans active now"
              value={num(s.active_vans)}
              hint="out collecting or returning"
              icon={<Activity className="h-4 w-4" />}
            />
            <Stat
              label="Open anomalies"
              value={num(s.open_anomalies)}
              hint={`${num(s.flagged_trips)} flagged trips in window`}
              icon={<AlertTriangle className="h-4 w-4" />}
              tone={s.open_anomalies > 0 ? "danger" : "default"}
            />
          </div>

          {/* ------------------------------------------------ charts */}
          <div className="grid gap-5 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader
                title="Collection volume"
                subtitle={`Daily tonnage across the city over the last ${days} days`}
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
                title="By area"
                subtitle="Total collected per ward"
                icon={<Home className="h-4 w-4" />}
              />
              <div className="p-5 pt-3">
                {areas.data?.length ? (
                  <ColumnChart
                    data={areas.data.map((a) => ({ name: a.code, kg: Math.round(a.kg) }))}
                    xKey="name"
                    yKey="kg"
                    unit="kg"
                    horizontal
                  />
                ) : (
                  <Skeleton className="h-56" />
                )}
              </div>
            </Card>
          </div>

          <Card>
            <CardHeader
              title="Citizen wait time"
              subtitle="Average hours between a request and its collection"
              icon={<Clock className="h-4 w-4" />}
            />
            <div className="p-5 pt-3">
              {trend.data?.length ? (
                <TrendChart
                  data={trend.data.map((p) => ({ ...p, label: dateLabel(p.day) }))}
                  xKey="label"
                  series={[{ key: "avg_wait_hours", name: "Average wait", color: "#3b82f6" }]}
                  height={220}
                  unit="h"
                />
              ) : (
                <Skeleton className="h-48" />
              )}
            </div>
          </Card>

          {/* ------------------------------------------------ impact */}
          {impact.data?.metrics?.length ? (
            <Card>
              <CardHeader
                title="Measured impact"
                subtitle="Computed from recorded rows — never estimated. Metrics without a baseline simply did not exist before Nirmol."
                icon={<Gauge className="h-4 w-4" />}
              />
              <div className="grid gap-px surface-2 sm:grid-cols-2 xl:grid-cols-4">
                {impact.data.metrics.map((m) => {
                  const measurable = m.baseline !== null;
                  const good = m.better === "lower" ? m.delta_pct < 0 : m.delta_pct > 0;
                  return (
                    <div key={m.label} className="surface p-5">
                      <p className="text-xs font-semibold uppercase tracking-wide text-muted">
                        {m.label}
                      </p>
                      <div className="mt-2 flex items-baseline gap-2">
                        <span className="text-2xl font-extrabold tabular-nums">
                          {num(m.current, m.unit === "%" || m.unit === "hours" ? 1 : 0)}
                        </span>
                        <span className="text-xs text-muted">{m.unit}</span>
                        {measurable && (
                          <Chip
                            className={cn(
                              "ml-auto",
                              good
                                ? "bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25"
                                : "bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25",
                            )}
                          >
                            {m.delta_pct > 0 ? "+" : ""}
                            {m.delta_pct.toFixed(1)}%
                          </Chip>
                        )}
                      </div>
                      {measurable ? (
                        <p className="mt-1.5 text-[11px] text-muted">
                          Legacy policy: {num(m.baseline, 1)} {m.unit}
                        </p>
                      ) : (
                        <p className="mt-1.5 text-[11px] text-muted">No prior baseline</p>
                      )}
                      <p className="mt-1 text-[10px] leading-relaxed text-muted">{m.basis}</p>
                    </div>
                  );
                })}
              </div>
              <p className="border-t px-5 py-3 text-[11px] leading-relaxed text-muted">
                {impact.data.note}
              </p>
            </Card>
          ) : null}
        </>
      ) : (
        <Card>
          <EmptyState
            icon={<Activity className="h-5 w-5" />}
            title="No data yet"
            description={summary.error ?? "Seed the database to populate the dashboard."}
          />
        </Card>
      )}
    </div>
  );
}

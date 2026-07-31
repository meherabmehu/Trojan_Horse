"use client";

import { BarChart3, Clock, Fuel, Truck } from "lucide-react";
import { useState } from "react";

import { ColumnChart, DonutChart, LineTrend } from "@/components/charts";
import { Card, CardHeader, EmptyState, Skeleton, Tabs } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { dateLabel, kg, num, pct } from "@/lib/utils";

interface Point { day: string; kg: number; collections: number; avg_wait_hours: number }
interface AreaRow { area_id: string; name: string; code: string; kg: number; collections: number }
interface HourRow { hour: number; collections: number; kg: number }
interface DriverRow { driver_id: string; name: string; trust_score: number; trips: number; kg: number; flagged: number }

const WINDOWS = [
  { id: "7", label: "7 days" },
  { id: "30", label: "30 days" },
  { id: "90", label: "90 days" },
];

export default function AnalyticsPage() {
  const [days, setDays] = useState("30");
  const trend = useApi<Point[]>(`/analytics/timeseries?days=${days}`, { deps: [days] });
  const areas = useApi<AreaRow[]>(`/analytics/areas?days=${days}`, { deps: [days] });
  const hourly = useApi<HourRow[]>("/analytics/hourly?days=14");
  const drivers = useApi<DriverRow[]>(`/analytics/drivers?days=${days}`, { deps: [days] });

  return (
    <div className="space-y-5">
      <Tabs tabs={WINDOWS} active={days} onChange={setDays} />

      <Card>
        <CardHeader
          title="Volume and demand"
          subtitle="Daily collected weight against the number of pickups"
          icon={<BarChart3 className="h-4 w-4" />}
        />
        <div className="p-5 pt-3">
          {trend.data?.length ? (
            <LineTrend
              data={trend.data.map((p) => ({ ...p, label: dateLabel(p.day) }))}
              xKey="label"
              series={[
                { key: "kg", name: "Kilograms" },
                { key: "collections", name: "Collections", color: "#3b82f6" },
              ]}
              height={300}
            />
          ) : (
            <Skeleton className="h-64" />
          )}
        </div>
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader
            title="Wait time trend"
            subtitle="How long residents wait, day by day"
            icon={<Clock className="h-4 w-4" />}
          />
          <div className="p-5 pt-3">
            {trend.data?.length ? (
              <LineTrend
                data={trend.data.map((p) => ({ ...p, label: dateLabel(p.day) }))}
                xKey="label"
                series={[{ key: "avg_wait_hours", name: "Hours waited", color: "#f59e0b" }]}
                height={250}
                unit="h"
              />
            ) : (
              <Skeleton className="h-56" />
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Busiest hours"
            subtitle="When collections actually happen, over the last 14 days"
            icon={<Clock className="h-4 w-4" />}
          />
          <div className="p-5 pt-3">
            {hourly.data?.length ? (
              <ColumnChart
                data={hourly.data.map((h) => ({
                  label: `${String(h.hour).padStart(2, "0")}:00`,
                  value: h.collections,
                }))}
                xKey="label"
                yKey="value"
                height={250}
                color="#1cb56c"
              />
            ) : (
              <Skeleton className="h-56" />
            )}
          </div>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader
            title="Share by area"
            subtitle="Which wards generate the most waste"
            icon={<Fuel className="h-4 w-4" />}
          />
          <div className="p-5 pt-3">
            {areas.data?.length ? (
              <DonutChart
                data={areas.data.map((a) => ({ label: a.code, value: Math.round(a.kg) }))}
                height={280}
              />
            ) : (
              <Skeleton className="h-64" />
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Driver leaderboard"
            subtitle="Volume moved and reconciliation record"
            icon={<Truck className="h-4 w-4" />}
          />
          {drivers.data?.length ? (
            <div className="scroll-thin max-h-72 overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 surface-2">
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
                      <td className="px-5 py-2.5 text-xs font-medium">{d.name}</td>
                      <td className="px-5 py-2.5 text-right text-xs tabular-nums">{d.trips}</td>
                      <td className="px-5 py-2.5 text-right text-xs tabular-nums">{kg(d.kg)}</td>
                      <td className="px-5 py-2.5 text-right text-xs tabular-nums">
                        {d.flagged > 0 ? (
                          <span className="font-bold text-signal-critical">{d.flagged}</span>
                        ) : (
                          <span className="text-muted">0</span>
                        )}
                      </td>
                      <td className="px-5 py-2.5 text-right text-xs font-bold tabular-nums">
                        {pct(d.trust_score)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState icon={<Truck className="h-5 w-5" />} title="No driver activity" />
          )}
        </Card>
      </div>
    </div>
  );
}

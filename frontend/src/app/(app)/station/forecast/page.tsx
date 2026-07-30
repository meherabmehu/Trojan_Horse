"use client";

import { Sparkles, TrendingUp } from "lucide-react";

import { TrendChart } from "@/components/charts";
import { AiBadge, Card, CardHeader, Gauge, Skeleton, Stat } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { clockTime, duration, kg, pct } from "@/lib/utils";

interface Forecast {
  code: string;
  name: string;
  current_load_kg: number;
  capacity_kg: number;
  fill_pct: number;
  threshold_pct: number;
  inflow_rate_kg_h: number;
  trend_kg_h2: number;
  minutes_to_full: number | null;
  minutes_to_threshold: number | null;
  confidence: number;
  confidence_band_minutes: number;
  method: string;
  advice: string;
  narrative: string;
  ai_source: string;
  horizon: { minutes: number; load_kg: number; fill_pct: number; at: string }[];
}

export default function ForecastPage() {
  const { data, loading } = useApi<Forecast>("/sts/forecast", { pollMs: 120_000 });

  if (loading && !data) {
    return (
      <Card className="p-5">
        <Skeleton className="h-5 w-56" />
        <Skeleton className="mt-5 h-64" />
      </Card>
    );
  }
  if (!data) return null;

  const chart = data.horizon.map((h) => ({
    label: clockTime(h.at),
    load: Math.round(h.load_kg),
    threshold: Math.round((data.capacity_kg * data.threshold_pct) / 100),
    capacity: Math.round(data.capacity_kg),
  }));

  return (
    <div className="space-y-5">
      <div className="grid gap-4 lg:grid-cols-[auto_1fr]">
        <Card className="grid place-items-center p-6">
          <Gauge value={data.fill_pct} size={150} label={data.code} />
        </Card>
        <div className="grid gap-4 sm:grid-cols-2">
          <Stat
            label="Inflow rate"
            value={`${data.inflow_rate_kg_h.toFixed(0)} kg/h`}
            hint={`trend ${data.trend_kg_h2 >= 0 ? "+" : ""}${data.trend_kg_h2.toFixed(1)} kg/h²`}
            icon={<TrendingUp className="h-4 w-4" />}
          />
          <Stat
            label="Forecast confidence"
            value={pct(data.confidence * 100)}
            hint={data.method}
          />
          <Stat
            label="Hits dispatch threshold"
            value={
              data.minutes_to_threshold === null
                ? "Beyond 12 h"
                : data.minutes_to_threshold === 0
                  ? "Already past"
                  : duration(data.minutes_to_threshold)
            }
            hint={`threshold is ${pct(data.threshold_pct)}`}
            tone={
              data.minutes_to_threshold !== null && data.minutes_to_threshold <= 90
                ? "warning"
                : "default"
            }
          />
          <Stat
            label="Reaches capacity"
            value={data.minutes_to_full === null ? "Beyond 12 h" : duration(data.minutes_to_full)}
            hint={
              data.minutes_to_full === null
                ? "not projected within the horizon"
                : `±${data.confidence_band_minutes} min`
            }
            tone={data.minutes_to_full !== null && data.minutes_to_full <= 120 ? "danger" : "default"}
          />
        </div>
      </div>

      <Card>
        <CardHeader
          title="Projected fill curve"
          subtitle="Twelve hours ahead, based on the recent inflow pattern at this station"
          icon={<Sparkles className="h-4 w-4" />}
          action={<AiBadge source={data.ai_source} />}
        />
        <div className="border-b bg-purple-50/50 px-5 py-4 dark:bg-purple-500/5">
          <p className="text-sm leading-relaxed">{data.narrative}</p>
        </div>
        <div className="p-5 pt-3">
          <TrendChart
            data={chart}
            xKey="label"
            series={[
              { key: "load", name: "Projected load" },
              { key: "threshold", name: "Dispatch threshold", color: "#f59e0b" },
              { key: "capacity", name: "Capacity", color: "#ef4444" },
            ]}
            height={300}
            unit="kg"
          />
          <p className="mt-3 text-[11px] text-muted">
            Currently holding {kg(data.current_load_kg)} of {kg(data.capacity_kg, 0)}. The
            projection uses Holt&apos;s linear smoothing over the recorded hourly inflow, weighted
            towards the most recent observations.
          </p>
        </div>
      </Card>
    </div>
  );
}

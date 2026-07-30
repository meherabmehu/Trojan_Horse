"use client";

import { Activity, PackageCheck } from "lucide-react";

import { ColumnChart } from "@/components/charts";
import { Card, CardHeader, Chip, EmptyState, Skeleton, Stat } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { clockTime, dateLabel, humanise, kg, num } from "@/lib/utils";

interface Collection {
  id: string;
  logged_kg: number;
  category: string;
  collected_at: string;
  house_code: string | null;
}

export default function HistoryPage() {
  const { data, loading } = useApi<Collection[]>("/collections?limit=120");

  const rows = data ?? [];
  const total = rows.reduce((s, c) => s + c.logged_kg, 0);

  // Aggregate by day for the chart.
  const byDay = new Map<string, number>();
  rows.forEach((c) => {
    const key = dateLabel(c.collected_at);
    byDay.set(key, (byDay.get(key) ?? 0) + c.logged_kg);
  });
  const chart = Array.from(byDay.entries())
    .slice(0, 21)
    .reverse()
    .map(([label, value]) => ({ label, value: Math.round(value * 10) / 10 }));

  // Aggregate by category.
  const byCat = new Map<string, number>();
  rows.forEach((c) => byCat.set(c.category, (byCat.get(c.category) ?? 0) + c.logged_kg));

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Total collected" value={kg(total)} hint="all recorded pickups" tone="brand" />
        <Stat label="Pickups" value={num(rows.length)} hint="times a van has visited" />
        <Stat
          label="Average per pickup"
          value={rows.length ? kg(total / rows.length) : "—"}
          hint="typical bag weight"
        />
      </div>

      {chart.length > 1 && (
        <Card>
          <CardHeader
            title="Your waste over time"
            subtitle="Daily totals from your household"
            icon={<Activity className="h-4 w-4" />}
          />
          <div className="p-5 pt-3">
            <ColumnChart data={chart} xKey="label" yKey="value" unit="kg" color="#1cb56c" />
          </div>
        </Card>
      )}

      {byCat.size > 0 && (
        <Card>
          <CardHeader title="By waste type" subtitle="What your household produces most" />
          <div className="flex flex-wrap gap-2 p-5">
            {Array.from(byCat.entries())
              .sort((a, b) => b[1] - a[1])
              .map(([cat, value]) => (
                <Chip key={cat} className="surface-2 text-muted ring-transparent">
                  {humanise(cat)}
                  <span className="font-bold text-[rgb(var(--text))]">{kg(value)}</span>
                </Chip>
              ))}
          </div>
        </Card>
      )}

      <Card>
        <CardHeader
          title="Every collection"
          subtitle="Each entry was recorded by the driver at your door"
          icon={<PackageCheck className="h-4 w-4" />}
        />
        {loading ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-11" />
            ))}
          </div>
        ) : rows.length ? (
          <ul className="scroll-thin max-h-[32rem] divide-y overflow-y-auto">
            {rows.map((c) => (
              <li key={c.id} className="flex items-center gap-3 px-5 py-3">
                <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600 dark:bg-brand-500/10 dark:text-brand-400">
                  <PackageCheck className="h-3.5 w-3.5" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold">{kg(c.logged_kg)}</p>
                  <p className="text-xs text-muted">{humanise(c.category)}</p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-xs font-medium">{dateLabel(c.collected_at)}</p>
                  <p className="text-[10px] text-muted">{clockTime(c.collected_at)}</p>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<PackageCheck className="h-5 w-5" />}
            title="No collections recorded yet"
            description="Your history will build up as vans collect from your household."
          />
        )}
      </Card>
    </div>
  );
}

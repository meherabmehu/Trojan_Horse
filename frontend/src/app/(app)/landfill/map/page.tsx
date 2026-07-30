"use client";

import dynamic from "next/dynamic";
import { Map as MapIcon } from "lucide-react";

import { Card, CardHeader, Skeleton } from "@/components/ui";

/**
 * Leaflet touches `window` on import, so the map is loaded client-side only.
 */
const LiveMap = dynamic(() => import("@/components/LiveMap").then((m) => m.LiveMap), {
  ssr: false,
  loading: () => <Skeleton className="h-[70vh] w-full rounded-2xl" />,
});

export default function MapPage() {
  return (
    <div className="space-y-4">
      <Card className="overflow-hidden">
        <CardHeader
          title="Live operations map"
          subtitle="Estimated truck positions, station fill levels and landfill sites — updates as events arrive"
          icon={<MapIcon className="h-4 w-4" />}
        />
        <div className="p-4">
          <LiveMap />
        </div>
      </Card>
    </div>
  );
}

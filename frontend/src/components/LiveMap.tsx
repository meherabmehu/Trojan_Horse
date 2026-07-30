"use client";

import L from "leaflet";
import { useMemo } from "react";
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer } from "react-leaflet";

import { EmptyState, Skeleton } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { fillTone, humanise, kg, pct } from "@/lib/utils";

import "leaflet/dist/leaflet.css";

interface MapData {
  trucks: {
    trip_id: string;
    truck_id: string;
    reg_number: string;
    status: string;
    lat: number;
    lng: number;
    progress: number;
    loaded_kg: number;
    capacity_kg: number;
    sts_code: string;
    destination: string;
  }[];
  stations: {
    id: string;
    code: string;
    name: string;
    lat: number;
    lng: number;
    fill_pct: number;
  }[];
  landfills: { id: string; code: string; name: string; lat: number; lng: number; fill_pct: number }[];
}

/** Inline SVG markers avoid shipping Leaflet's default image assets. */
function truckIcon(colour: string) {
  return L.divIcon({
    className: "",
    html: `<div style="
        width:30px;height:30px;border-radius:9px;background:${colour};
        display:grid;place-items:center;box-shadow:0 3px 10px rgba(0,0,0,.32);
        border:2px solid #fff;">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#fff"
             stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
          <path d="M10 17h4V5H2v12h3"/><path d="M20 17h2v-3.34a4 4 0 0 0-1.17-2.83L19 9h-5v8h1"/>
          <circle cx="7.5" cy="17.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/>
        </svg>
      </div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
  });
}

function siteIcon(colour: string, letter: string) {
  return L.divIcon({
    className: "",
    html: `<div style="
        width:26px;height:26px;border-radius:8px;background:${colour};
        display:grid;place-items:center;box-shadow:0 2px 8px rgba(0,0,0,.28);
        border:2px solid #fff;color:#fff;font:700 11px/1 system-ui;">${letter}</div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });
}

const NEW_DHAKA: [number, number] = [23.78, 90.4];

export function LiveMap() {
  const { data, loading, error, refresh } = useApi<MapData>("/landfill/map", { pollMs: 30_000 });

  useRealtime(
    ["truck.dispatched", "truck.arrived_sts", "truck.departed_sts", "truck.completed", "sts.load_changed"],
    () => refresh(),
  );

  const center = useMemo<[number, number]>(() => {
    const pts = [...(data?.stations ?? []), ...(data?.landfills ?? [])];
    if (!pts.length) return NEW_DHAKA;
    return [
      pts.reduce((s, p) => s + p.lat, 0) / pts.length,
      pts.reduce((s, p) => s + p.lng, 0) / pts.length,
    ];
  }, [data]);

  if (loading && !data) return <Skeleton className="h-[70vh] w-full rounded-2xl" />;
  if (error && !data) return <EmptyState title="Map unavailable" description={error} />;

  const stationById = new Map((data?.stations ?? []).map((s) => [s.code, s]));

  return (
    <div className="space-y-3">
      <div className="overflow-hidden rounded-2xl border" style={{ height: "70vh" }}>
        <MapContainer
          center={center}
          zoom={12}
          scrollWheelZoom
          style={{ height: "100%", width: "100%" }}
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />

          {/* Transfer stations, coloured by how full they are. */}
          {(data?.stations ?? []).map((s) => {
            const tone =
              s.fill_pct >= 95
                ? "#ef4444"
                : s.fill_pct >= 80
                  ? "#f97316"
                  : s.fill_pct >= 60
                    ? "#f59e0b"
                    : "#1cb56c";
            return (
              <Marker key={s.id} position={[s.lat, s.lng]} icon={siteIcon(tone, "S")}>
                <Popup>
                  <div className="min-w-40">
                    <p className="text-sm font-bold">{s.code}</p>
                    <p className="text-xs text-ink-500">{s.name}</p>
                    <p className="mt-1.5 text-xs">
                      Fill level: <strong>{pct(s.fill_pct)}</strong>
                    </p>
                  </div>
                </Popup>
              </Marker>
            );
          })}

          {/* Landfills. */}
          {(data?.landfills ?? []).map((lf) => (
            <Marker key={lf.id} position={[lf.lat, lf.lng]} icon={siteIcon("#6366f1", "L")}>
              <Popup>
                <div className="min-w-40">
                  <p className="text-sm font-bold">{lf.code}</p>
                  <p className="text-xs text-ink-500">{lf.name}</p>
                  <p className="mt-1.5 text-xs">
                    Capacity used: <strong>{pct(lf.fill_pct)}</strong>
                  </p>
                </div>
              </Popup>
            </Marker>
          ))}

          {/* Trucks in motion, with a line to where they are heading. */}
          {(data?.trucks ?? []).map((t) => {
            const target =
              t.destination === "STS"
                ? stationById.get(t.sts_code)
                : (data?.landfills ?? [])[0];
            return (
              <div key={t.trip_id}>
                {target && (
                  <Polyline
                    positions={[
                      [t.lat, t.lng],
                      [target.lat, target.lng],
                    ]}
                    pathOptions={{ color: "#3b82f6", weight: 2, dashArray: "5 7", opacity: 0.55 }}
                  />
                )}
                <CircleMarker
                  center={[t.lat, t.lng]}
                  radius={16}
                  pathOptions={{ color: "#3b82f6", fillOpacity: 0.1, weight: 1 }}
                />
                <Marker position={[t.lat, t.lng]} icon={truckIcon("#3b82f6")}>
                  <Popup>
                    <div className="min-w-44">
                      <p className="text-sm font-bold">{t.reg_number}</p>
                      <p className="text-xs text-ink-500">{humanise(t.status)}</p>
                      <p className="mt-1.5 text-xs">
                        Carrying <strong>{kg(t.loaded_kg)}</strong> of {kg(t.capacity_kg, 0)}
                      </p>
                      <p className="text-xs">
                        Heading to <strong>{t.destination === "STS" ? t.sts_code : "landfill"}</strong>
                      </p>
                      <p className="mt-1 text-xs text-ink-500">
                        {Math.round(t.progress * 100)}% through the haul
                      </p>
                    </div>
                  </Popup>
                </Marker>
              </div>
            );
          })}
        </MapContainer>
      </div>

      <div className="flex flex-wrap items-center gap-4 text-[11px] text-muted">
        <Legend colour="#1cb56c" label="Station under 60%" />
        <Legend colour="#f59e0b" label="60–80%" />
        <Legend colour="#f97316" label="80–95%" />
        <Legend colour="#ef4444" label="Over 95%" />
        <Legend colour="#6366f1" label="Landfill" />
        <Legend colour="#3b82f6" label="Truck in transit" />
        <span className="ml-auto">
          {data?.trucks.length ?? 0} truck{data?.trucks.length === 1 ? "" : "s"} on the road ·
          positions are dead-reckoned from logged dispatch times
        </span>
      </div>
    </div>
  );
}

function Legend({ colour, label }: { colour: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className="h-2.5 w-2.5 rounded" style={{ background: colour }} />
      {label}
    </span>
  );
}

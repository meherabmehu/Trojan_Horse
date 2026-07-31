"use client";

import { Building2, Home, Plus, Trash2, Truck, Warehouse } from "lucide-react";
import { useCallback, useState } from "react";

import {
  Card,
  CardHeader,
  Chip,
  EmptyState,
  FillBar,
  Modal,
  Skeleton,
  Spinner,
  StatusChip,
  Tabs,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { kg, num, pct } from "@/lib/utils";

interface Area {
  id: string;
  name: string;
  code: string;
  population: number;
  house_count: number;
  sts_count: number;
  van_count: number;
  pending_requests: number;
}
interface Station {
  id: string;
  code: string;
  name: string;
  area_id: string;
  capacity_kg: number;
  current_load_kg: number;
  fill_pct: number;
  fill_threshold_pct: number;
}
interface Van {
  id: string;
  reg_number: string;
  sts_id: string;
  capacity_kg: number;
  status: string;
  trips_today: number;
  driver_name: string | null;
}
interface Landfill {
  id: string;
  code: string;
  name: string;
  capacity_tonnes: number;
  current_tonnes: number;
  fill_pct: number;
}
interface TruckRow {
  id: string;
  reg_number: string;
  landfill_id: string;
  capacity_kg: number;
  status: string;
  hours_driven_today: number;
  hours_remaining: number;
  driver_name: string | null;
}

const TABS = [
  { id: "areas", label: "Areas" },
  { id: "stations", label: "Stations" },
  { id: "vans", label: "Vans" },
  { id: "landfills", label: "Landfills" },
  { id: "trucks", label: "Trucks" },
];

export default function RegistryPage() {
  const [tab, setTab] = useState("areas");
  const [creating, setCreating] = useState(false);

  const areas = useApi<Area[]>("/areas");
  const stations = useApi<Station[]>("/sts");
  const vans = useApi<Van[]>("/vans");
  const landfills = useApi<Landfill[]>("/landfills");
  const trucks = useApi<TruckRow[]>("/trucks");

  const refreshAll = useCallback(() => {
    areas.refresh();
    stations.refresh();
    vans.refresh();
    landfills.refresh();
    trucks.refresh();
  }, [areas, stations, vans, landfills, trucks]);

  const counts = {
    areas: areas.data?.length,
    stations: stations.data?.length,
    vans: vans.data?.length,
    landfills: landfills.data?.length,
    trucks: trucks.data?.length,
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs
          tabs={TABS.map((t) => ({ ...t, count: counts[t.id as keyof typeof counts] }))}
          active={tab}
          onChange={setTab}
        />
        {(tab === "vans" || tab === "trucks" || tab === "stations") && (
          <button onClick={() => setCreating(true)} className="btn-primary btn-sm">
            <Plus className="h-3.5 w-3.5" />
            Add {tab.slice(0, -1)}
          </button>
        )}
      </div>

      {tab === "areas" && (
        <Card>
          <CardHeader
            title="Areas"
            subtitle="Administrative wards of New Dhaka"
            icon={<Building2 className="h-4 w-4" />}
          />
          <Table
            loading={areas.loading}
            empty={!areas.data?.length}
            head={["Code", "Name", "Population", "Houses", "Stations", "Vans", "Pending"]}
            rows={(areas.data ?? []).map((a) => [
              <span key="c" className="font-bold">{a.code}</span>,
              a.name,
              num(a.population),
              num(a.house_count),
              num(a.sts_count),
              num(a.van_count),
              a.pending_requests > 0 ? (
                <span key="p" className="font-bold text-signal-medium">{a.pending_requests}</span>
              ) : (
                "0"
              ),
            ])}
          />
        </Card>
      )}

      {tab === "stations" && (
        <Card>
          <CardHeader
            title="Transfer stations"
            subtitle="Every STS with its live fill level and dispatch threshold"
            icon={<Warehouse className="h-4 w-4" />}
          />
          {stations.loading ? (
            <TableSkeleton />
          ) : stations.data?.length ? (
            <ul className="divide-y">
              {stations.data.map((s) => (
                <li key={s.id} className="px-5 py-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-sm font-bold">{s.code}</p>
                      <p className="truncate text-xs text-muted">{s.name}</p>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className="text-xs font-semibold tabular-nums">
                        {kg(s.current_load_kg)} / {kg(s.capacity_kg, 0)}
                      </p>
                      <p className="text-[10px] text-muted">
                        alerts at {pct(s.fill_threshold_pct)}
                      </p>
                    </div>
                  </div>
                  <FillBar value={s.fill_pct} showLabel className="mt-2" />
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState icon={<Warehouse className="h-5 w-5" />} title="No stations yet" />
          )}
        </Card>
      )}

      {tab === "vans" && (
        <Card>
          <CardHeader
            title="Collection vans"
            subtitle="Every van belongs to exactly one transfer station"
            icon={<Truck className="h-4 w-4" />}
          />
          <Table
            loading={vans.loading}
            empty={!vans.data?.length}
            head={["Registration", "Driver", "Capacity", "Status", "Trips today"]}
            rows={(vans.data ?? []).map((v) => [
              <span key="r" className="font-bold">{v.reg_number}</span>,
              v.driver_name ?? <span key="d" className="text-muted">Unassigned</span>,
              kg(v.capacity_kg, 0),
              <StatusChip key="s" status={v.status} />,
              <span key="t" className={v.trips_today >= 2 ? "font-bold text-signal-medium" : ""}>
                {v.trips_today} / 2
              </span>,
            ])}
          />
        </Card>
      )}

      {tab === "landfills" && (
        <Card>
          <CardHeader
            title="Landfills"
            subtitle="Final disposal sites and their remaining capacity"
            icon={<Trash2 className="h-4 w-4" />}
          />
          {landfills.loading ? (
            <TableSkeleton />
          ) : (
            <ul className="divide-y">
              {(landfills.data ?? []).map((lf) => (
                <li key={lf.id} className="px-5 py-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-bold">{lf.code}</p>
                      <p className="text-xs text-muted">{lf.name}</p>
                    </div>
                    <p className="shrink-0 text-xs font-semibold tabular-nums">
                      {num(lf.current_tonnes)} / {num(lf.capacity_tonnes)} t
                    </p>
                  </div>
                  <FillBar value={lf.fill_pct} showLabel className="mt-2" />
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {tab === "trucks" && (
        <Card>
          <CardHeader
            title="Haulage trucks"
            subtitle="Every truck belongs to exactly one landfill and may drive at most 8 hours a day"
            icon={<Truck className="h-4 w-4" />}
          />
          <Table
            loading={trucks.loading}
            empty={!trucks.data?.length}
            head={["Registration", "Driver", "Payload", "Status", "Hours today"]}
            rows={(trucks.data ?? []).map((t) => [
              <span key="r" className="font-bold">{t.reg_number}</span>,
              t.driver_name ?? <span key="d" className="text-muted">Unassigned</span>,
              kg(t.capacity_kg, 0),
              <StatusChip key="s" status={t.status} />,
              <span
                key="h"
                className={t.hours_remaining < 1 ? "font-bold text-signal-critical" : ""}
              >
                {t.hours_driven_today.toFixed(1)} / 8 h
              </span>,
            ])}
          />
        </Card>
      )}

      {creating && (
        <CreateModal
          kind={tab as "vans" | "trucks" | "stations"}
          areas={areas.data ?? []}
          stations={stations.data ?? []}
          landfills={landfills.data ?? []}
          onClose={() => setCreating(false)}
          onDone={() => {
            setCreating(false);
            refreshAll();
          }}
        />
      )}
    </div>
  );
}

/* --------------------------------------------------------------- helpers */

function Table({
  head,
  rows,
  loading,
  empty,
}: {
  head: string[];
  rows: React.ReactNode[][];
  loading: boolean;
  empty: boolean;
}) {
  if (loading) return <TableSkeleton />;
  if (empty) return <EmptyState title="Nothing here yet" />;
  return (
    <div className="scroll-thin overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="surface-2">
          <tr>
            {head.map((h, i) => (
              <th
                key={h}
                className={`whitespace-nowrap px-5 py-2.5 text-[10px] font-bold uppercase tracking-wide text-muted ${i === 0 ? "text-left" : "text-left"}`}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r, i) => (
            <tr key={i} className="transition hover:surface-2">
              {r.map((cell, j) => (
                <td key={j} className="whitespace-nowrap px-5 py-3 text-xs">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TableSkeleton() {
  return (
    <div className="space-y-2 p-5">
      {[0, 1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-9" />
      ))}
    </div>
  );
}

function CreateModal({
  kind,
  areas,
  stations,
  landfills,
  onClose,
  onDone,
}: {
  kind: "vans" | "trucks" | "stations";
  areas: Area[];
  stations: Station[];
  landfills: Landfill[];
  onClose: () => void;
  onDone: () => void;
}) {
  const [form, setForm] = useState<Record<string, string>>({});
  const toast = useToast();
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const submit = useMutation(async () => {
    if (kind === "vans") {
      await api.post("/vans", {
        reg_number: form.reg_number,
        sts_id: form.sts_id,
        capacity_kg: Number(form.capacity_kg),
      });
    } else if (kind === "trucks") {
      await api.post("/trucks", {
        reg_number: form.reg_number,
        landfill_id: form.landfill_id,
        capacity_kg: Number(form.capacity_kg),
      });
    } else {
      await api.post("/sts", {
        name: form.name,
        code: form.code,
        area_id: form.area_id,
        capacity_kg: Number(form.capacity_kg),
        lat: Number(form.lat),
        lng: Number(form.lng),
      });
    }
    toast.push({ kind: "success", title: "Created" });
    onDone();
  });

  const label = kind.slice(0, -1);

  return (
    <Modal
      open
      onClose={onClose}
      title={`Add a ${label}`}
      description={
        kind === "vans"
          ? "A van must belong to a valid transfer station — the system enforces this."
          : kind === "trucks"
            ? "A truck must belong to an existing landfill — the system enforces this."
            : "Stations sit inside an area and have a fixed capacity."
      }
      footer={
        <>
          <button onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <button onClick={() => submit.mutate()} disabled={submit.pending} className="btn-primary">
            {submit.pending ? <Spinner /> : `Create ${label}`}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        {kind === "stations" ? (
          <>
            <Field label="Name" value={form.name ?? ""} onChange={(v) => set("name", v)} />
            <Field label="Code" value={form.code ?? ""} onChange={(v) => set("code", v)} placeholder="e.g. UTN-S3" />
            <Select
              label="Area"
              value={form.area_id ?? ""}
              onChange={(v) => set("area_id", v)}
              options={areas.map((a) => ({ value: a.id, label: `${a.code} — ${a.name}` }))}
            />
            <div className="grid grid-cols-2 gap-3">
              <Field label="Latitude" value={form.lat ?? ""} onChange={(v) => set("lat", v)} placeholder="23.78" />
              <Field label="Longitude" value={form.lng ?? ""} onChange={(v) => set("lng", v)} placeholder="90.40" />
            </div>
          </>
        ) : (
          <>
            <Field
              label="Registration number"
              value={form.reg_number ?? ""}
              onChange={(v) => set("reg_number", v)}
              placeholder={kind === "vans" ? "DHK-VN-1050" : "DHK-TR-520"}
            />
            {kind === "vans" ? (
              <Select
                label="Transfer station"
                value={form.sts_id ?? ""}
                onChange={(v) => set("sts_id", v)}
                options={stations.map((s) => ({ value: s.id, label: `${s.code} — ${s.name}` }))}
              />
            ) : (
              <Select
                label="Landfill"
                value={form.landfill_id ?? ""}
                onChange={(v) => set("landfill_id", v)}
                options={landfills.map((l) => ({ value: l.id, label: `${l.code} — ${l.name}` }))}
              />
            )}
          </>
        )}

        <Field
          label={kind === "trucks" ? "Payload capacity (kg)" : "Capacity (kg)"}
          value={form.capacity_kg ?? ""}
          onChange={(v) => set("capacity_kg", v)}
          placeholder={kind === "vans" ? "1000" : kind === "trucks" ? "8000" : "10000"}
        />

        {submit.error && (
          <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            {submit.error.message}
          </p>
        )}
      </div>
    </Modal>
  );
}

function Field({
  label,
  value,
  onChange,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  return (
    <div>
      <label className="label">{label}</label>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="input"
      />
    </div>
  );
}

function Select({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <div>
      <label className="label">{label}</label>
      <select value={value} onChange={(e) => onChange(e.target.value)} className="input">
        <option value="">Select…</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

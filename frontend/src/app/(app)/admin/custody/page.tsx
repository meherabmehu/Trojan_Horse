"use client";

import {
  ArrowRight,
  CheckCircle2,
  Fingerprint,
  Link2,
  ShieldCheck,
  ShieldX,
} from "lucide-react";
import { useState } from "react";

import { Card, CardHeader, Chip, EmptyState, Skeleton, Stat } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { clockTime, dateLabel, humanise, kg, num, timeAgo } from "@/lib/utils";

interface ChainRow {
  chain_id: string;
  events: number;
  last_event_at: string;
  total_kg: number;
}

interface Event {
  id: number;
  stage: string;
  actor_name: string | null;
  entity_type: string;
  kg_delta: number;
  payload: Record<string, unknown> | null;
  hash: string;
  prev_hash: string | null;
  occurred_at: string;
}

interface Chain {
  chain_id: string;
  events: Event[];
  intact: boolean;
  broken_at: number | null;
  total_kg_in: number;
  total_kg_out: number;
  leakage_kg: number;
}

const STAGE_LABEL: Record<string, string> = {
  HOUSE_REQUEST: "Resident requested a pickup",
  VAN_COLLECT: "Van collected at the door",
  VAN_ARRIVE_STS: "Van arrived at the station",
  STS_CONFIRM: "Station weighed and confirmed",
  STS_REQUEST_TRUCK: "Station requested a truck",
  TRUCK_DISPATCH: "Landfill dispatched a truck",
  TRUCK_ARRIVE_STS: "Truck arrived at the station",
  TRUCK_LOAD: "Truck loaded",
  TRUCK_DEPART_STS: "Truck departed the station",
  LANDFILL_ENTRY: "Truck entered the landfill",
  LANDFILL_RECEIVE: "Landfill weighed the load in",
  LANDFILL_EXIT: "Truck exited — chain closed",
};

export default function CustodyPage() {
  const recent = useApi<ChainRow[]>("/analytics/custody?limit=30");
  const [selected, setSelected] = useState<string | null>(null);
  const chain = useApi<Chain>(selected ? `/analytics/custody/${selected}` : null, {
    deps: [selected],
  });

  return (
    <div className="space-y-5">
      <Card className="relative overflow-hidden">
        <div className="absolute -right-20 -top-20 h-52 w-52 rounded-full bg-brand-500/[0.06] blur-2xl" />
        <div className="relative flex items-start gap-3 p-5">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-600 text-white">
            <Fingerprint className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold tracking-tight">Chain-of-custody audit</h2>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-muted">
              Every physical hand-off writes an append-only, hash-linked record. Each entry is
              signed against its predecessor, so the whole chain can be replayed and verified —
              and any silent edit becomes immediately visible. This is what turns &ldquo;we think
              the truck came&rdquo; into proof.
            </p>
          </div>
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-[22rem_1fr]">
        <Card>
          <CardHeader
            title="Recent chains"
            subtitle="Most recently active custody records"
            icon={<Link2 className="h-4 w-4" />}
          />
          {recent.loading ? (
            <div className="space-y-2 p-4">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-12" />
              ))}
            </div>
          ) : recent.data?.length ? (
            <ul className="scroll-thin max-h-[34rem] divide-y overflow-y-auto">
              {recent.data.map((c) => (
                <li key={c.chain_id}>
                  <button
                    onClick={() => setSelected(c.chain_id)}
                    className={`w-full px-4 py-3 text-left transition hover:surface-2 ${
                      selected === c.chain_id ? "surface-2" : ""
                    }`}
                  >
                    <p className="truncate font-mono text-[11px] font-semibold">
                      {c.chain_id.slice(0, 18)}…
                    </p>
                    <p className="mt-0.5 text-[11px] text-muted">
                      {c.events} event{c.events === 1 ? "" : "s"} · {kg(c.total_kg)} ·{" "}
                      {timeAgo(c.last_event_at)}
                    </p>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState icon={<Link2 className="h-5 w-5" />} title="No chains recorded yet" />
          )}
        </Card>

        <div className="space-y-4">
          {!selected ? (
            <Card>
              <EmptyState
                icon={<Fingerprint className="h-5 w-5" />}
                title="Select a chain to replay it"
                description="Choose any record on the left to walk through every hand-off from the doorstep to the landfill, with its cryptographic signature."
              />
            </Card>
          ) : chain.loading ? (
            <Card className="p-5">
              <Skeleton className="h-5 w-56" />
              <div className="mt-5 space-y-3">
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-16" />
                ))}
              </div>
            </Card>
          ) : chain.data ? (
            <>
              <div className="grid gap-4 sm:grid-cols-3">
                <Stat
                  label="Integrity"
                  value={chain.data.intact ? "Verified" : "Broken"}
                  hint={
                    chain.data.intact
                      ? "every hash link checks out"
                      : `first mismatch at event ${chain.data.broken_at}`
                  }
                  icon={
                    chain.data.intact ? (
                      <ShieldCheck className="h-4 w-4" />
                    ) : (
                      <ShieldX className="h-4 w-4" />
                    )
                  }
                  tone={chain.data.intact ? "brand" : "danger"}
                />
                <Stat
                  label="Collected at source"
                  value={kg(chain.data.total_kg_in)}
                  hint="logged at the doorstep"
                />
                <Stat
                  label="Delivered to landfill"
                  value={kg(chain.data.total_kg_out)}
                  hint={
                    chain.data.leakage_kg > 0
                      ? `${kg(chain.data.leakage_kg)} unaccounted`
                      : "fully reconciled"
                  }
                  tone={chain.data.leakage_kg > 0.5 ? "warning" : "brand"}
                />
              </div>

              <Card>
                <CardHeader
                  title="Custody timeline"
                  subtitle={`${chain.data.events.length} signed hand-offs`}
                  icon={<Link2 className="h-4 w-4" />}
                  action={
                    <Chip
                      className={
                        chain.data.intact
                          ? "bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25"
                          : "bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25"
                      }
                    >
                      {chain.data.intact ? (
                        <>
                          <CheckCircle2 className="h-3 w-3" /> Chain intact
                        </>
                      ) : (
                        <>
                          <ShieldX className="h-3 w-3" /> Tampering detected
                        </>
                      )}
                    </Chip>
                  }
                />
                <ol className="p-5">
                  {chain.data.events.map((e, i) => (
                    <li key={e.id} className="relative flex gap-4 pb-6 last:pb-0">
                      {i < chain.data!.events.length - 1 && (
                        <span className="absolute left-[15px] top-8 h-full w-px bg-[rgb(var(--border))]" />
                      )}
                      <span className="relative z-10 grid h-8 w-8 shrink-0 place-items-center rounded-full bg-brand-600 text-[11px] font-bold text-white">
                        {i + 1}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-baseline gap-x-2">
                          <p className="text-sm font-semibold">
                            {STAGE_LABEL[e.stage] ?? humanise(e.stage)}
                          </p>
                          {e.kg_delta > 0 && (
                            <span className="text-xs font-bold tabular-nums text-brand-600 dark:text-brand-400">
                              {kg(e.kg_delta)}
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] text-muted">
                          {e.actor_name ?? "System"} · {dateLabel(e.occurred_at)} at{" "}
                          {clockTime(e.occurred_at)}
                        </p>
                        {e.payload && Object.keys(e.payload).length > 0 && (
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            {Object.entries(e.payload)
                              .slice(0, 4)
                              .map(([k, v]) => (
                                <Chip key={k} className="surface-2 text-muted ring-transparent">
                                  <span className="text-[9px] uppercase">{k.replace(/_/g, " ")}</span>
                                  <span className="font-mono text-[10px]">{String(v)}</span>
                                </Chip>
                              ))}
                          </div>
                        )}
                        <p className="mt-1.5 flex items-center gap-1.5 font-mono text-[10px] text-muted">
                          <Fingerprint className="h-3 w-3 shrink-0" />
                          <span className="truncate">{e.hash.slice(0, 32)}…</span>
                        </p>
                        {e.prev_hash && (
                          <p className="mt-0.5 flex items-center gap-1.5 font-mono text-[10px] text-muted">
                            <ArrowRight className="h-3 w-3 shrink-0 rotate-180" />
                            <span className="truncate">links to {e.prev_hash.slice(0, 24)}…</span>
                          </p>
                        )}
                      </div>
                    </li>
                  ))}
                </ol>
              </Card>
            </>
          ) : (
            <Card>
              <EmptyState title="Could not load that chain" description={chain.error ?? ""} />
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

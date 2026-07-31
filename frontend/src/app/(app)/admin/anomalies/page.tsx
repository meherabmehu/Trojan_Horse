"use client";

import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, ShieldCheck, Sparkles } from "lucide-react";
import { useCallback, useState } from "react";

import { DonutChart } from "@/components/charts";
import {
  AiBadge,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  Modal,
  SeverityChip,
  Skeleton,
  Spinner,
  Stat,
  Tabs,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { useRealtime } from "@/hooks/useRealtime";
import { api } from "@/lib/api";
import { humanise, kg, num, timeAgo } from "@/lib/utils";

interface Anomaly {
  id: string;
  type: string;
  severity: string;
  entity_type: string;
  entity_id: string;
  title: string;
  detail: string | null;
  expected_value: number | null;
  observed_value: number | null;
  z_score: number | null;
  ai_explanation: string | null;
  ai_recommendation: string | null;
  ai_source: string | null;
  is_resolved: boolean;
  resolution_note: string | null;
  detected_at: string;
}

interface Stats {
  by_type: { label: string; value: number }[];
  by_severity: { label: string; value: number }[];
  open_total: number;
}

const TABS = [
  { id: "open", label: "Open" },
  { id: "resolved", label: "Resolved" },
  { id: "all", label: "All" },
];

export default function AnomalyCentre() {
  const [tab, setTab] = useState("open");
  const filter = tab === "open" ? "?resolved=false" : tab === "resolved" ? "?resolved=true" : "";
  const list = useApi<Anomaly[]>(`/anomalies${filter}&limit=100`.replace("?&", "?"), {
    deps: [tab],
    pollMs: 90_000,
  });
  const stats = useApi<Stats>("/anomalies/stats", { pollMs: 90_000 });
  const [selected, setSelected] = useState<Anomaly | null>(null);

  const refreshAll = useCallback(() => {
    list.refresh();
    stats.refresh();
  }, [list, stats]);

  useRealtime(["anomaly.detected", "anomaly.resolved"], refreshAll);

  const bySeverity = stats.data?.by_severity ?? [];
  const critical = bySeverity.find((s) => s.label === "CRITICAL")?.value ?? 0;
  const high = bySeverity.find((s) => s.label === "HIGH")?.value ?? 0;

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat
          label="Open anomalies"
          value={num(stats.data?.open_total)}
          hint="awaiting review"
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={(stats.data?.open_total ?? 0) > 0 ? "warning" : "brand"}
        />
        <Stat
          label="Critical"
          value={num(critical)}
          hint="need immediate attention"
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={critical > 0 ? "danger" : "default"}
        />
        <Stat
          label="High severity"
          value={num(high)}
          hint="review within the day"
          icon={<ShieldCheck className="h-4 w-4" />}
          tone={high > 0 ? "warning" : "default"}
        />
      </div>

      {stats.data && stats.data.by_type.length > 0 && (
        <Card>
          <CardHeader
            title="Open anomalies by type"
            subtitle="Where the system is losing confidence in the data"
            icon={<AlertTriangle className="h-4 w-4" />}
          />
          <div className="p-5 pt-3">
            <DonutChart
              data={stats.data.by_type.map((t) => ({ label: humanise(t.label), value: t.value }))}
              height={240}
            />
          </div>
        </Card>
      )}

      <Tabs tabs={TABS} active={tab} onChange={setTab} />

      <Card>
        {list.loading && !list.data ? (
          <div className="space-y-3 p-5">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-20" />
            ))}
          </div>
        ) : list.data?.length ? (
          <ul className="divide-y">
            <AnimatePresence initial={false}>
              {list.data.map((a) => (
                <motion.li
                  key={a.id}
                  layout
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0, height: 0 }}
                >
                  <button
                    onClick={() => setSelected(a)}
                    className="w-full px-5 py-4 text-left transition hover:surface-2"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <SeverityChip severity={a.severity} />
                          <Chip className="surface-2 text-muted ring-transparent">
                            {humanise(a.type)}
                          </Chip>
                          {a.is_resolved && (
                            <Chip className="bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25">
                              <CheckCircle2 className="h-3 w-3" /> Resolved
                            </Chip>
                          )}
                        </div>
                        <p className="mt-1.5 text-sm font-semibold">{a.title}</p>
                        {a.detail && (
                          <p className="mt-0.5 line-clamp-2 text-xs text-muted">{a.detail}</p>
                        )}
                      </div>
                      <span className="shrink-0 text-[11px] text-muted">
                        {timeAgo(a.detected_at)}
                      </span>
                    </div>
                  </button>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        ) : (
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" />}
            title={tab === "open" ? "Nothing needs your attention" : "No records here"}
            description={
              tab === "open"
                ? "Every detected anomaly has been reviewed and closed. The detector keeps watching in the background."
                : "Try a different filter."
            }
          />
        )}
      </Card>

      {selected && (
        <AnomalyModal
          anomaly={selected}
          onClose={() => setSelected(null)}
          onResolved={() => {
            setSelected(null);
            refreshAll();
          }}
        />
      )}
    </div>
  );
}

function AnomalyModal({
  anomaly,
  onClose,
  onResolved,
}: {
  anomaly: Anomaly;
  onClose: () => void;
  onResolved: () => void;
}) {
  const [note, setNote] = useState("");
  const toast = useToast();

  const resolve = useMutation(async () => {
    await api.post(`/anomalies/${anomaly.id}/resolve`, { resolution_note: note.trim() });
    toast.push({ kind: "success", title: "Anomaly closed" });
    onResolved();
  });

  return (
    <Modal
      open
      onClose={onClose}
      size="lg"
      title={anomaly.title}
      description={`${humanise(anomaly.type)} · detected ${timeAgo(anomaly.detected_at)}`}
      footer={
        anomaly.is_resolved ? (
          <button onClick={onClose} className="btn-secondary">
            Close
          </button>
        ) : (
          <>
            <button onClick={onClose} className="btn-secondary">
              Cancel
            </button>
            <button
              onClick={() => resolve.mutate()}
              disabled={resolve.pending || note.trim().length < 3}
              className="btn-primary"
            >
              {resolve.pending ? <Spinner /> : "Mark as resolved"}
            </button>
          </>
        )
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          <SeverityChip severity={anomaly.severity} />
          <Chip className="surface-2 text-muted ring-transparent">
            {humanise(anomaly.entity_type)}
          </Chip>
          {anomaly.z_score !== null && (
            <Chip className="surface-2 text-muted ring-transparent">
              score {anomaly.z_score.toFixed(2)}
            </Chip>
          )}
        </div>

        {(anomaly.expected_value !== null || anomaly.observed_value !== null) && (
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl surface-2 p-3.5">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                Expected
              </p>
              <p className="mt-1 text-lg font-bold tabular-nums">{kg(anomaly.expected_value)}</p>
            </div>
            <div className="rounded-xl bg-red-50 p-3.5 dark:bg-red-500/10">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                Observed
              </p>
              <p className="mt-1 text-lg font-bold tabular-nums text-signal-critical">
                {kg(anomaly.observed_value)}
              </p>
            </div>
          </div>
        )}

        {anomaly.detail && (
          <div>
            <p className="label">What happened</p>
            <p className="text-sm leading-relaxed">{anomaly.detail}</p>
          </div>
        )}

        {anomaly.ai_explanation && (
          <div className="rounded-xl bg-purple-50 p-4 dark:bg-purple-500/10">
            <div className="mb-1.5 flex items-center gap-2">
              <Sparkles className="h-3.5 w-3.5 text-purple-600 dark:text-purple-400" />
              <span className="text-xs font-bold text-purple-900 dark:text-purple-200">
                Analysis
              </span>
              <AiBadge source={anomaly.ai_source ?? "fallback"} className="ml-auto" />
            </div>
            <p className="text-xs leading-relaxed text-purple-900/80 dark:text-purple-200/80">
              {anomaly.ai_explanation}
            </p>
          </div>
        )}

        {anomaly.ai_recommendation && (
          <div className="rounded-xl bg-brand-50 p-4 dark:bg-brand-500/10">
            <p className="mb-1.5 text-xs font-bold text-brand-900 dark:text-brand-200">
              Recommended action
            </p>
            <p className="text-xs leading-relaxed text-brand-900/80 dark:text-brand-200/80">
              {anomaly.ai_recommendation}
            </p>
          </div>
        )}

        {anomaly.is_resolved ? (
          anomaly.resolution_note && (
            <div>
              <p className="label">Resolution</p>
              <p className="text-sm">{anomaly.resolution_note}</p>
            </div>
          )
        ) : (
          <div>
            <label htmlFor="note" className="label">
              How was this resolved?
            </label>
            <textarea
              id="note"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="input resize-none"
              placeholder="e.g. Spoke with the driver; the station scale was recalibrated and re-weighed at 96 kg."
              maxLength={1000}
            />
          </div>
        )}

        {resolve.error && (
          <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            {resolve.error.message}
          </p>
        )}
      </div>
    </Modal>
  );
}

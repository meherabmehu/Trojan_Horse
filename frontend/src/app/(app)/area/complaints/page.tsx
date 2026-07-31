"use client";

import { CheckCircle2, MessageSquare, Sparkles } from "lucide-react";
import { useState } from "react";

import { DonutChart } from "@/components/charts";
import {
  AiBadge,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  Modal,
  PriorityChip,
  Skeleton,
  Spinner,
  Stat,
  Tabs,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { humanise, num, timeAgo } from "@/lib/utils";

interface Complaint {
  id: string;
  category: string;
  status: string;
  priority: string;
  body: string;
  ai_summary: string | null;
  ai_confidence: number | null;
  ai_source: string | null;
  resolution_note: string | null;
  created_at: string;
}

interface Stats {
  by_category: { label: string; value: number }[];
  by_status: { label: string; value: number }[];
  total: number;
}

const TABS = [
  { id: "OPEN", label: "Open" },
  { id: "TRIAGED", label: "Triaged" },
  { id: "IN_PROGRESS", label: "In progress" },
  { id: "RESOLVED", label: "Resolved" },
];

export default function ComplaintsPage() {
  const [tab, setTab] = useState("TRIAGED");
  const list = useApi<Complaint[]>(`/complaints?status=${tab}&limit=60`, { deps: [tab] });
  const stats = useApi<Stats>("/analytics/complaints?days=30");
  const [selected, setSelected] = useState<Complaint | null>(null);

  const open =
    (stats.data?.by_status ?? []).find((s) => s.label === "TRIAGED")?.value ?? 0;
  const resolved =
    (stats.data?.by_status ?? []).find((s) => s.label === "RESOLVED")?.value ?? 0;

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Reports (30 days)" value={num(stats.data?.total)} icon={<MessageSquare className="h-4 w-4" />} />
        <Stat label="Awaiting action" value={num(open)} tone={open > 0 ? "warning" : "brand"} />
        <Stat label="Resolved" value={num(resolved)} tone="brand" />
      </div>

      {stats.data?.by_category?.length ? (
        <Card>
          <CardHeader title="What residents are reporting" subtitle="Last 30 days by category" />
          <div className="p-5 pt-3">
            <DonutChart
              data={stats.data.by_category.map((c) => ({ label: humanise(c.label), value: c.value }))}
              height={240}
            />
          </div>
        </Card>
      ) : null}

      <Tabs tabs={TABS} active={tab} onChange={setTab} />

      <Card>
        {list.loading && !list.data ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-20" />
            ))}
          </div>
        ) : list.data?.length ? (
          <ul className="divide-y">
            {list.data.map((c) => (
              <li key={c.id}>
                <button
                  onClick={() => setSelected(c)}
                  className="w-full px-5 py-4 text-left transition hover:surface-2"
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Chip className="surface-2 text-muted ring-transparent">
                      {humanise(c.category)}
                    </Chip>
                    <PriorityChip priority={c.priority} />
                    {c.ai_source && <AiBadge source={c.ai_source} />}
                    <span className="ml-auto text-[11px] text-muted">{timeAgo(c.created_at)}</span>
                  </div>
                  <p className="mt-2 line-clamp-2 text-sm">{c.ai_summary ?? c.body}</p>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" />}
            title="Nothing in this queue"
            description="No reports currently have this status."
          />
        )}
      </Card>

      {selected && (
        <ResolveModal
          complaint={selected}
          onClose={() => setSelected(null)}
          onDone={() => {
            setSelected(null);
            list.refresh();
            stats.refresh();
          }}
        />
      )}
    </div>
  );
}

function ResolveModal({
  complaint,
  onClose,
  onDone,
}: {
  complaint: Complaint;
  onClose: () => void;
  onDone: () => void;
}) {
  const [note, setNote] = useState("");
  const toast = useToast();

  const resolve = useMutation(async (status: string) => {
    await api.patch(`/complaints/${complaint.id}`, {
      status,
      resolution_note: note.trim() || null,
    });
    toast.push({
      kind: "success",
      title: status === "RESOLVED" ? "Report resolved" : "Status updated",
      body: status === "RESOLVED" ? "The resident has been notified." : undefined,
    });
    onDone();
  });

  const done = ["RESOLVED", "CLOSED"].includes(complaint.status);

  return (
    <Modal
      open
      onClose={onClose}
      title={humanise(complaint.category)}
      description={`Reported ${timeAgo(complaint.created_at)}`}
      footer={
        done ? (
          <button onClick={onClose} className="btn-secondary">Close</button>
        ) : (
          <>
            <button
              onClick={() => resolve.mutate("IN_PROGRESS")}
              disabled={resolve.pending}
              className="btn-secondary"
            >
              Mark in progress
            </button>
            <button
              onClick={() => resolve.mutate("RESOLVED")}
              disabled={resolve.pending}
              className="btn-primary"
            >
              {resolve.pending ? <Spinner /> : "Resolve & notify"}
            </button>
          </>
        )
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          <PriorityChip priority={complaint.priority} />
          <Chip className="surface-2 text-muted ring-transparent">{humanise(complaint.status)}</Chip>
          {complaint.ai_confidence !== null && (
            <Chip className="surface-2 text-muted ring-transparent">
              <Sparkles className="h-3 w-3" />
              {Math.round(complaint.ai_confidence * 100)}% confidence
            </Chip>
          )}
        </div>

        <div>
          <p className="label">What the resident wrote</p>
          <p className="rounded-xl surface-2 p-3.5 text-sm leading-relaxed">{complaint.body}</p>
        </div>

        {complaint.resolution_note ? (
          <div>
            <p className="label">Response sent</p>
            <p className="text-sm">{complaint.resolution_note}</p>
          </div>
        ) : (
          <div>
            <label htmlFor="note" className="label">
              Response to the resident
            </label>
            <textarea
              id="note"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="input resize-none"
              placeholder="e.g. A van was dispatched this morning and the bin has been cleared. We have added your lane to the daily round."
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

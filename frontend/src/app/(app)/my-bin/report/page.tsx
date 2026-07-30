"use client";

import { CheckCircle2, MessageSquare, Send, Sparkles } from "lucide-react";
import { useState } from "react";

import {
  AiBadge,
  Card,
  CardHeader,
  Chip,
  EmptyState,
  PriorityChip,
  Skeleton,
  Spinner,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { humanise, timeAgo } from "@/lib/utils";

interface Complaint {
  id: string;
  category: string;
  status: string;
  priority: string;
  body: string;
  ai_summary: string | null;
  ai_source: string | null;
  resolution_note: string | null;
  created_at: string;
}

const PROMPTS = [
  "The bin on our lane is overflowing",
  "No van has come for several days",
  "The drain outside is blocked with waste",
  "There is a strong smell near the station",
];

export default function ReportPage() {
  const [body, setBody] = useState("");
  const mine = useApi<Complaint[]>("/complaints?limit=30");
  const toast = useToast();

  const submit = useMutation(async () => {
    const res = await api.post<Complaint>("/complaints", { body: body.trim() });
    toast.push({
      kind: "success",
      title: "Report submitted",
      body: `Classified as ${humanise(res.category).toLowerCase()} and sent to your area officer.`,
    });
    setBody("");
    mine.refresh();
  });

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Card>
        <CardHeader
          title="Report an issue"
          subtitle="Describe the problem in your own words — we will route it to the right officer"
          icon={<MessageSquare className="h-4 w-4" />}
        />
        <div className="p-5">
          <textarea
            rows={5}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            className="input resize-none"
            placeholder="For example: The bin at the corner of our lane has been overflowing since Tuesday and the smell is reaching the houses."
            maxLength={2000}
            aria-label="Describe the issue"
          />

          <div className="mt-3 flex flex-wrap gap-1.5">
            {PROMPTS.map((p) => (
              <button
                key={p}
                onClick={() => setBody(p)}
                className="rounded-full border px-3 py-1.5 text-[11px] text-muted transition hover:border-brand-400 hover:text-brand-700 dark:hover:text-brand-300"
              >
                {p}
              </button>
            ))}
          </div>

          <div className="mt-4 flex items-center justify-between gap-3">
            <p className="flex items-start gap-1.5 text-[11px] text-muted">
              <Sparkles className="mt-0.5 h-3 w-3 shrink-0 text-purple-500" />
              Your report is classified automatically and given a priority, so urgent health and
              safety issues reach someone straight away.
            </p>
            <button
              onClick={() => submit.mutate()}
              disabled={submit.pending || body.trim().length < 5}
              className="btn-primary shrink-0"
            >
              {submit.pending ? <Spinner /> : <><Send className="h-4 w-4" /> Submit</>}
            </button>
          </div>

          {submit.error && (
            <p className="mt-3 rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
              {submit.error.message}
            </p>
          )}
        </div>
      </Card>

      <Card>
        <CardHeader title="Your reports" subtitle="Everything you have raised, and where it stands" />
        {mine.loading ? (
          <div className="space-y-2 p-5">
            {[0, 1].map((i) => (
              <Skeleton key={i} className="h-20" />
            ))}
          </div>
        ) : mine.data?.length ? (
          <ul className="divide-y">
            {mine.data.map((c) => (
              <li key={c.id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Chip className="surface-2 text-muted ring-transparent">
                    {humanise(c.category)}
                  </Chip>
                  <PriorityChip priority={c.priority} />
                  {["RESOLVED", "CLOSED"].includes(c.status) ? (
                    <Chip className="bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-300 dark:ring-brand-400/25">
                      <CheckCircle2 className="h-3 w-3" /> Resolved
                    </Chip>
                  ) : (
                    <Chip className="bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/10 dark:text-blue-300 dark:ring-blue-400/25">
                      {humanise(c.status)}
                    </Chip>
                  )}
                  {c.ai_source && <AiBadge source={c.ai_source} />}
                  <span className="ml-auto text-[11px] text-muted">{timeAgo(c.created_at)}</span>
                </div>
                <p className="mt-2 text-sm">{c.body}</p>
                {c.resolution_note && (
                  <p className="mt-2 rounded-xl bg-brand-50 px-3 py-2 text-xs text-brand-900 dark:bg-brand-500/10 dark:text-brand-200">
                    <strong>Response:</strong> {c.resolution_note}
                  </p>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" />}
            title="No reports yet"
            description="If something is wrong on your street, tell us above and we will look into it."
          />
        )}
      </Card>
    </div>
  );
}

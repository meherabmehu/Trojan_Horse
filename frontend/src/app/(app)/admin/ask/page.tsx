"use client";

import { motion } from "framer-motion";
import { ArrowRight, BarChart3, Database, Send, Sparkles } from "lucide-react";
import { useState } from "react";

import { ColumnChart, DonutChart, LineTrend } from "@/components/charts";
import { AiBadge, Card, CardHeader, Chip, EmptyState, Skeleton, Spinner } from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { num } from "@/lib/utils";

interface AskResponse {
  question: string;
  intent: {
    metric: string;
    metric_label: string;
    dimension: string;
    dimension_label: string;
    days: number;
    chart: "bar" | "line" | "pie" | "number" | "table";
    title: string;
    confidence: number;
    parsed_by: string;
  };
  rows: { label: string; value: number }[];
  narrative: string;
  ai_source: string;
}

export default function AskDataPage() {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AskResponse | null>(null);
  const examples = useApi<string[]>("/ai/ask-data/examples");

  const ask = useMutation(async (q: string) => {
    const res = await api.post<AskResponse>("/ai/ask-data", { question: q });
    setResult(res);
    return res;
  });

  const run = (q: string) => {
    const text = q.trim();
    if (!text) return;
    setQuestion(text);
    ask.mutate(text);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      {/* ------------------------------------------------------ hero */}
      <Card className="relative overflow-hidden">
        <div className="absolute -right-24 -top-24 h-64 w-64 rounded-full bg-purple-500/[0.07] blur-3xl" />
        <div className="relative p-6">
          <div className="flex items-center gap-2.5">
            <div className="grid h-9 w-9 place-items-center rounded-xl bg-purple-600 text-white">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-base font-extrabold tracking-tight">Ask the data</h2>
              <p className="text-xs text-muted">
                Plain English in, a real query against live records out.
              </p>
            </div>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              run(question);
            }}
            className="mt-5 flex gap-2"
          >
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Which area collected the most waste last month?"
              className="input py-3"
              aria-label="Your question about the city's waste data"
            />
            <button
              type="submit"
              disabled={ask.pending || !question.trim()}
              className="btn-primary shrink-0 px-5"
            >
              {ask.pending ? <Spinner /> : <><Send className="h-4 w-4" /> Ask</>}
            </button>
          </form>

          <div className="mt-4 flex flex-wrap gap-1.5">
            {(examples.data ?? []).slice(0, 6).map((ex) => (
              <button
                key={ex}
                onClick={() => run(ex)}
                className="rounded-full border px-3 py-1.5 text-[11px] text-muted transition hover:border-purple-400 hover:text-purple-700 dark:hover:text-purple-300"
              >
                {ex}
              </button>
            ))}
          </div>

          <p className="mt-4 flex items-start gap-2 rounded-xl surface-2 px-3.5 py-2.5 text-[11px] text-muted">
            <Database className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              The language model never writes SQL. It selects a metric and a grouping from a fixed
              vocabulary, and our own compiler turns that into a parameterised query — so a prompt
              can never reach data you are not entitled to see.
            </span>
          </p>
        </div>
      </Card>

      {/* ---------------------------------------------------- results */}
      {ask.pending && (
        <Card className="p-6">
          <Skeleton className="h-4 w-64" />
          <Skeleton className="mt-4 h-64" />
        </Card>
      )}

      {ask.error && (
        <Card>
          <EmptyState
            icon={<BarChart3 className="h-5 w-5" />}
            title="Could not answer that"
            description={ask.error.message}
          />
        </Card>
      )}

      {result && !ask.pending && (
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
          className="space-y-5"
        >
          <Card>
            <CardHeader
              title={result.intent.title}
              subtitle={`${result.rows.length} result${result.rows.length === 1 ? "" : "s"} over the last ${result.intent.days} days`}
              icon={<BarChart3 className="h-4 w-4" />}
              action={<AiBadge source={result.ai_source} />}
            />

            <div className="border-b bg-purple-50/50 px-5 py-4 dark:bg-purple-500/5">
              <p className="text-sm leading-relaxed">{result.narrative}</p>
            </div>

            <div className="p-5">
              {result.rows.length === 0 ? (
                <EmptyState
                  icon={<Database className="h-5 w-5" />}
                  title="No matching records"
                  description="Try widening the time window or rephrasing the question."
                />
              ) : result.intent.chart === "number" || result.rows.length === 1 ? (
                <div className="py-6 text-center">
                  <p className="text-5xl font-extrabold tabular-nums text-brand-600 dark:text-brand-400">
                    {num(result.rows[0].value, 1)}
                  </p>
                  <p className="mt-2 text-sm text-muted">{result.intent.metric_label}</p>
                </div>
              ) : result.intent.chart === "line" ? (
                <LineTrend
                  data={result.rows}
                  xKey="label"
                  series={[{ key: "value", name: result.intent.metric_label }]}
                  height={300}
                />
              ) : result.intent.chart === "pie" ? (
                <DonutChart data={result.rows} height={300} />
              ) : (
                <ColumnChart
                  data={result.rows}
                  xKey="label"
                  yKey="value"
                  height={300}
                  horizontal={result.rows.length <= 8}
                />
              )}
            </div>

            {result.rows.length > 1 && (
              <div className="scroll-thin max-h-64 overflow-y-auto border-t">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 surface-2">
                    <tr>
                      <th className="px-5 py-2.5 text-left text-[10px] font-bold uppercase tracking-wide text-muted">
                        {result.intent.dimension_label}
                      </th>
                      <th className="px-5 py-2.5 text-right text-[10px] font-bold uppercase tracking-wide text-muted">
                        {result.intent.metric_label}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {result.rows.map((r, i) => (
                      <tr key={`${r.label}-${i}`}>
                        <td className="px-5 py-2.5 text-xs font-medium">{r.label}</td>
                        <td className="px-5 py-2.5 text-right text-xs font-bold tabular-nums">
                          {num(r.value, 1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {/* Transparency: show exactly how the question was interpreted. */}
          <Card>
            <CardHeader
              title="How this was interpreted"
              subtitle="Full transparency over the query that produced the answer above"
              icon={<Database className="h-4 w-4" />}
            />
            <div className="flex flex-wrap gap-2 p-5">
              <IntentChip label="Metric" value={result.intent.metric} />
              <IntentChip label="Grouped by" value={result.intent.dimension} />
              <IntentChip label="Window" value={`${result.intent.days} days`} />
              <IntentChip label="Chart" value={result.intent.chart} />
              <IntentChip
                label="Parsed by"
                value={result.intent.parsed_by === "fallback" ? "rule-based parser" : result.intent.parsed_by}
              />
              <IntentChip label="Confidence" value={`${Math.round(result.intent.confidence * 100)}%`} />
            </div>
          </Card>
        </motion.div>
      )}

      {!result && !ask.pending && (
        <Card>
          <EmptyState
            icon={<Sparkles className="h-5 w-5" />}
            title="Ask your first question"
            description="Try one of the suggestions above, or type anything about waste volume, wait times, fuel, leakage or anomalies."
            action={
              <button onClick={() => run("Which area collected the most waste last month?")} className="btn-primary btn-sm">
                Try an example <ArrowRight className="h-3.5 w-3.5" />
              </button>
            }
          />
        </Card>
      )}
    </div>
  );
}

function IntentChip({ label, value }: { label: string; value: string }) {
  return (
    <Chip className="surface-2 text-muted ring-transparent">
      <span className="text-[10px] font-bold uppercase tracking-wide">{label}</span>
      <span className="font-mono text-[11px] text-[rgb(var(--text))]">{value}</span>
    </Chip>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BrainCircuit, Play } from "lucide-react";
import { toast } from "sonner";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, EmptyState, PageHeader, Skeleton, Table, Td, Th } from "@/components/ui/primitives";
import { fmtTime } from "@/lib/utils";
import { api } from "@/services/api";
import { can, useAuth } from "@/stores/auth";

type ModelMetrics = {
  precision: number;
  recall: number;
  f1: number;
  false_positive_rate: number;
  pr_auc: number | null;
  event_recall: number | null;
  events: number;
  events_detected: number;
  mean_detection_latency_s: number | null;
  train_seconds: number;
  inference_ms_per_sample: number;
  threshold: number;
  confusion_matrix: { tn: number; fp: number; fn: number; tp: number };
};
interface Models {
  online_detector: string;
  configured_algorithm: string;
  trained: boolean;
  training: { status: string; error?: string };
  models: {
    model_name: string;
    model_version: string;
    algorithm: string;
    is_active: boolean;
    created_at: string;
    evaluation_metrics: ModelMetrics;
    training_metadata: Record<string, unknown>;
  }[];
}
interface Evaluation {
  ml_evaluation: {
    generated_at: string;
    dataset_source: string;
    data: { rows: number; anomaly_fraction: number; servers: number; test_rows: number };
    models: Record<string, ModelMetrics>;
    best_by_test_f1: string;
    notes: string[];
    hardware: Record<string, string>;
  } | null;
  forecast_evaluation: {
    target: string;
    horizon: number;
    persistence: { mae: number; rmse: number };
    moving_average: { mae: number; rmse: number };
    lstm: { mae: number; rmse: number } | null;
    verdict: string;
    test_windows: number;
  } | null;
  rag_evaluation_minilm: {
    embedding_model: string;
    reranker: string | null;
    queries: number;
    k: number;
    results: Record<string, { recall: number; precision: number; mrr: number; ndcg: number; latency_ms_p50: number }>;
  } | null;
}

function Confusion({ c }: { c: ModelMetrics["confusion_matrix"] }) {
  const cell = (v: number, good: boolean) => (
    <div className={`rounded p-2 text-center tabular ${good ? "bg-success/10 text-success" : "bg-danger/10 text-danger"}`}>
      <div className="text-sm font-semibold">{v.toLocaleString()}</div>
    </div>
  );
  return (
    <div className="grid grid-cols-[auto_1fr_1fr] gap-1 text-[10px] text-muted-foreground">
      <span />
      <span className="text-center">pred normal</span>
      <span className="text-center">pred anomaly</span>
      <span className="self-center">actual normal</span>
      {cell(c.tn, true)}
      {cell(c.fp, false)}
      <span className="self-center">actual anomaly</span>
      {cell(c.fn, false)}
      {cell(c.tp, true)}
    </div>
  );
}

export default function MLPage() {
  const qc = useQueryClient();
  const role = useAuth((s) => s.me?.role);
  const models = useQuery({
    queryKey: ["ml-models"],
    queryFn: () => api<Models>("/ml/models"),
    refetchInterval: (q) => (q.state.data?.training.status === "running" ? 3000 : false),
  });
  const ev = useQuery({ queryKey: ["ml-eval"], queryFn: () => api<Evaluation>("/ml/evaluation") });
  const train = useMutation({
    mutationFn: () => api("/ml/train", { method: "POST", json: {} }),
    onSuccess: () => {
      toast.success("Training started");
      qc.invalidateQueries({ queryKey: ["ml-models"] });
    },
    onError: (e) => toast.error(String(e)),
  });
  const activate = useMutation({
    mutationFn: (b: { model_name: string; model_version: string }) => api("/ml/models/activate", { method: "POST", json: b }),
    onSuccess: () => {
      toast.success("Model activated");
      qc.invalidateQueries({ queryKey: ["ml-models"] });
    },
  });
  const e = ev.data?.ml_evaluation;
  const chartData = e ? Object.entries(e.models).map(([k, m]) => ({ model: k, Precision: m.precision, Recall: m.recall, F1: m.f1 })) : [];

  return (
    <div>
      <PageHeader
        title="ML analytics"
        description="All numbers below come from the evaluation scripts run on this machine. Nothing here is hand-entered."
        actions={
          can(role, "admin") && (
            <Button onClick={() => train.mutate()} disabled={train.isPending || models.data?.training.status === "running"}>
              <Play /> {models.data?.training.status === "running" ? "Training…" : "Retrain on synthetic data"}
            </Button>
          )
        }
      />
      <div className="grid gap-4 md:grid-cols-3">
        <Card className="p-4">
          <p className="text-xs text-muted-foreground">Online detector</p>
          <p className="mt-1 font-mono text-sm">{models.data?.online_detector ?? "…"}</p>
          {models.data && !models.data.trained && (
            <Badge tone="warning" className="mt-2">
              untrained — robust z-score baseline in use
            </Badge>
          )}
        </Card>
        <Card className="p-4">
          <p className="text-xs text-muted-foreground">Training dataset</p>
          <p className="mt-1 text-sm">
            {e
              ? `${e.data.rows.toLocaleString()} rows · ${e.data.servers} servers · ${(e.data.anomaly_fraction * 100).toFixed(1)}% anomalous`
              : "not evaluated"}
          </p>
          <p className="text-xs text-muted-foreground">{e?.dataset_source}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-muted-foreground">Training status</p>
          <p className="mt-1 text-sm capitalize">{models.data?.training.status ?? "…"}</p>
          {e && <p className="text-xs text-muted-foreground">last evaluation {fmtTime(e.generated_at, true)}</p>}
        </Card>
      </div>

      {ev.isLoading ? (
        <Skeleton className="mt-4 h-64" />
      ) : !e ? (
        <Card className="mt-4">
          <EmptyState icon={<BrainCircuit />} title="No evaluation report">
            Run python -m ml_engine.training.train to train and evaluate the detectors.
          </EmptyState>
        </Card>
      ) : (
        <>
          <Card className="mt-4">
            <CardHeader>
              <div>
                <CardTitle>Anomaly detector comparison (held-out test split)</CardTitle>
                <CardDescription>
                  Thresholds tuned on validation data under FPR ≤ 1%; event recall = fraction of injected anomaly episodes detected.
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent className="grid gap-4 xl:grid-cols-2">
              <div className="h-[260px]">
                <ResponsiveContainer>
                  <BarChart data={chartData}>
                    <CartesianGrid stroke="hsl(var(--chart-grid))" vertical={false} />
                    <XAxis dataKey="model" tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} />
                    <YAxis domain={[0, 1]} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} />
                    <Tooltip contentStyle={{ background: "hsl(var(--panel))", border: "1px solid hsl(var(--border))", borderRadius: 8, fontSize: 12 }} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="Precision" fill="hsl(var(--primary))" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="Recall" fill="hsl(var(--violet))" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="F1" fill="hsl(var(--success))" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <Table>
                <thead>
                  <tr>
                    <Th>Model</Th>
                    <Th>P</Th>
                    <Th>R</Th>
                    <Th>F1</Th>
                    <Th>FPR</Th>
                    <Th>PR-AUC</Th>
                    <Th>Events</Th>
                    <Th>Latency</Th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(e.models).map(([k, m]) => (
                    <tr key={k}>
                      <Td className="font-medium">
                        {k}
                        {k === e.best_by_test_f1 && (
                          <Badge tone="success" className="ml-1">
                            best F1
                          </Badge>
                        )}
                      </Td>
                      <Td className="tabular">{m.precision}</Td>
                      <Td className="tabular">{m.recall}</Td>
                      <Td className="tabular font-medium">{m.f1}</Td>
                      <Td className="tabular">{m.false_positive_rate}</Td>
                      <Td className="tabular">{m.pr_auc ?? "—"}</Td>
                      <Td className="tabular">
                        {m.events_detected}/{m.events}
                      </Td>
                      <Td className="tabular">{m.mean_detection_latency_s ?? "—"}s</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </CardContent>
          </Card>
          <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {Object.entries(e.models).map(([k, m]) => (
              <Card key={k}>
                <CardHeader>
                  <CardTitle className="font-mono text-xs">{k}</CardTitle>
                  <span className="text-[10px] text-muted-foreground">
                    train {m.train_seconds}s · {m.inference_ms_per_sample} ms/sample
                  </span>
                </CardHeader>
                <CardContent>
                  <Confusion c={m.confusion_matrix} />
                </CardContent>
              </Card>
            ))}
          </div>
          <Card className="mt-4 p-4 text-xs text-muted-foreground">
            <p className="mb-1 font-medium text-foreground">Methodology notes</p>
            <ul className="list-disc pl-5">
              {e.notes.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          </Card>
        </>
      )}

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Resource forecasting</CardTitle>
          </CardHeader>
          <CardContent>
            {!ev.data?.forecast_evaluation ? (
              <EmptyState title="Forecasting not evaluated" />
            ) : (
              (() => {
                const f = ev.data.forecast_evaluation;
                return (
                  <>
                    <Table>
                      <thead>
                        <tr>
                          <Th>Method</Th>
                          <Th>MAE</Th>
                          <Th>RMSE</Th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <Td>Persistence baseline</Td>
                          <Td className="tabular">{f.persistence.mae}</Td>
                          <Td className="tabular">{f.persistence.rmse}</Td>
                        </tr>
                        <tr>
                          <Td>Moving average</Td>
                          <Td className="tabular">{f.moving_average.mae}</Td>
                          <Td className="tabular">{f.moving_average.rmse}</Td>
                        </tr>
                        <tr>
                          <Td>LSTM</Td>
                          <Td className="tabular">{f.lstm?.mae ?? "—"}</Td>
                          <Td className="tabular">{f.lstm?.rmse ?? "—"}</Td>
                        </tr>
                      </tbody>
                    </Table>
                    <p className="mt-2 text-xs text-muted-foreground">
                      {f.target}, horizon {f.horizon} steps, {f.test_windows} test windows. Verdict: <span className="text-foreground">{f.verdict}</span>
                    </p>
                  </>
                );
              })()
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>RAG retrieval evaluation</CardTitle>
          </CardHeader>
          <CardContent>
            {!ev.data?.rag_evaluation_minilm ? (
              <EmptyState title="Not evaluated" />
            ) : (
              (() => {
                const r = ev.data.rag_evaluation_minilm;
                return (
                  <>
                    <Table>
                      <thead>
                        <tr>
                          <Th>Mode</Th>
                          <Th>Recall@{r.k}</Th>
                          <Th>P@{r.k}</Th>
                          <Th>MRR</Th>
                          <Th>NDCG</Th>
                          <Th>p50 ms</Th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(r.results).map(([k, m]) => (
                          <tr key={k}>
                            <Td className="font-mono text-xs">{k}</Td>
                            <Td className="tabular">{m.recall}</Td>
                            <Td className="tabular">{m.precision}</Td>
                            <Td className="tabular">{m.mrr}</Td>
                            <Td className="tabular">{m.ndcg}</Td>
                            <Td className="tabular">{m.latency_ms_p50}</Td>
                          </tr>
                        ))}
                      </tbody>
                    </Table>
                    <p className="mt-2 text-xs text-muted-foreground">
                      {r.queries} labelled queries over the bundled knowledge base · {r.embedding_model} · reranker {r.reranker ?? "none"}. Small, self-authored
                      set: indicates relative behaviour only.
                    </p>
                  </>
                );
              })()
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Model registry</CardTitle>
          <CardDescription>Activate an older version to roll back.</CardDescription>
        </CardHeader>
        <Table>
          <thead>
            <tr>
              <Th>Model</Th>
              <Th>Version</Th>
              <Th>Algorithm</Th>
              <Th>F1</Th>
              <Th>Created</Th>
              <Th>Status</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {models.data?.models.map((m) => (
              <tr key={`${m.model_name}:${m.model_version}`}>
                <Td className="font-medium">{m.model_name}</Td>
                <Td className="font-mono text-xs">{m.model_version}</Td>
                <Td>{m.algorithm}</Td>
                <Td className="tabular">{m.evaluation_metrics?.f1 ?? "—"}</Td>
                <Td className="text-muted-foreground">{fmtTime(m.created_at, true)}</Td>
                <Td>{m.is_active ? <Badge tone="success">active</Badge> : <Badge>inactive</Badge>}</Td>
                <Td>
                  {can(role, "admin") && !m.is_active && (
                    <Button size="sm" variant="outline" onClick={() => activate.mutate({ model_name: m.model_name, model_version: m.model_version })}>
                      Activate
                    </Button>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        {models.data?.models.length === 0 && <EmptyState title="No trained models" />}
      </Card>
    </div>
  );
}

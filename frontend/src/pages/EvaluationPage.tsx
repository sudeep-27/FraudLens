import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import { Button, Card, CardContent, CardHeader, CardTitle, Input, KpiCard, Label, PageHeader } from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime } from "@/utils/format";

export const EvaluationPage: React.FC = () => {
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [runName, setRunName] = useState("Threshold 60 Synthetic Benchmark");
  const [threshold, setThreshold] = useState(60);
  const canRun = user?.role === "admin" || user?.role === "fraud_manager";

  const { data: runs } = useQuery({
    queryKey: ["evaluation-runs"],
    queryFn: async () => (await api.get("/evaluations")).data,
  });

  const runEval = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/evaluations/run", { run_name: runName, risk_threshold: Number(threshold) });
      toast({ title: "Evaluation run completed", variant: "success" });
      qc.invalidateQueries({ queryKey: ["evaluation-runs"] });
    } catch (err) {
      toast({ title: "Evaluation failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const latest = runs?.[0];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Rule Detection Performance Evaluation"
        subtitle="Evaluates configured rules against synthetic labelled datasets (not real-world banking accuracy)"
      />

      {canRun && (
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><FlaskConical className="w-4 h-4" /> Execute Evaluation Run</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={runEval} className="flex flex-wrap gap-4 items-end">
              <div className="flex-1 min-w-[240px]">
                <Label>Run Label</Label>
                <Input required value={runName} onChange={(e) => setRunName(e.target.value)} />
              </div>
              <div className="w-44">
                <Label>Risk Threshold (1–100)</Label>
                <Input type="number" min={1} max={100} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} />
              </div>
              <Button type="submit">Run Evaluation</Button>
            </form>
          </CardContent>
        </Card>
      )}

      {latest && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-4">
            <KpiCard title="Precision" value={`${(latest.precision * 100).toFixed(1)}%`} />
            <KpiCard title="Recall" value={`${(latest.recall * 100).toFixed(1)}%`} />
            <KpiCard title="F1 Score" value={`${(latest.f1_score * 100).toFixed(1)}%`} accent="green" />
            <KpiCard title="Accuracy" value={`${(latest.accuracy * 100).toFixed(1)}%`} />
            <KpiCard title="False Positive Rate" value={`${(latest.false_positive_rate * 100).toFixed(1)}%`} accent="amber" />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card>
              <CardHeader><CardTitle>Confusion Matrix ({latest.run_name})</CardTitle></CardHeader>
              <CardContent>
                <div className="grid grid-cols-2 gap-3 text-center text-xs">
                  <div className="p-4 rounded border bg-emerald-50/60 dark:bg-emerald-950/30">
                    <div className="text-muted-foreground">True Positives (TP)</div>
                    <div className="text-2xl font-bold text-emerald-700 dark:text-emerald-300 mt-1">{latest.true_positives}</div>
                  </div>
                  <div className="p-4 rounded border bg-amber-50/60 dark:bg-amber-950/30">
                    <div className="text-muted-foreground">False Positives (FP)</div>
                    <div className="text-2xl font-bold text-amber-700 dark:text-amber-300 mt-1">{latest.false_positives}</div>
                  </div>
                  <div className="p-4 rounded border bg-red-50/60 dark:bg-red-950/30">
                    <div className="text-muted-foreground">False Negatives (FN)</div>
                    <div className="text-2xl font-bold text-red-700 dark:text-red-300 mt-1">{latest.false_negatives}</div>
                  </div>
                  <div className="p-4 rounded border bg-blue-50/60 dark:bg-blue-950/30">
                    <div className="text-muted-foreground">True Negatives (TN)</div>
                    <div className="text-2xl font-bold text-blue-700 dark:text-blue-300 mt-1">{latest.true_negatives}</div>
                  </div>
                </div>
                <p className="text-[11px] text-muted-foreground mt-3">{latest.notes}</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle>Per-Rule Hit Breakdown</CardTitle></CardHeader>
              <CardContent className="p-0 max-h-72 overflow-y-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                      <th className="p-2.5">Rule</th>
                      <th className="p-2.5">Triggers</th>
                      <th className="p-2.5">TP</th>
                      <th className="p-2.5">FP</th>
                      <th className="p-2.5">Hit Precision</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {Object.entries(latest.rule_metrics || {}).map(([code, m]: [string, any]) => (
                      <tr key={code}>
                        <td className="p-2.5 font-medium">{m.rule_name}</td>
                        <td className="p-2.5 font-mono">{m.triggers}</td>
                        <td className="p-2.5 font-mono text-emerald-600">{m.true_positives}</td>
                        <td className="p-2.5 font-mono text-amber-600">{m.false_positives}</td>
                        <td className="p-2.5 font-mono">{(m.hit_precision * 100).toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          </div>
        </>
      )}

      <Card>
        <CardHeader><CardTitle>Evaluation Run History</CardTitle></CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                <th className="p-3">Run Name</th>
                <th className="p-3">Threshold</th>
                <th className="p-3">Evaluated</th>
                <th className="p-3">Precision</th>
                <th className="p-3">Recall</th>
                <th className="p-3">F1</th>
                <th className="p-3">Date</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {(runs || []).map((r: any) => (
                <tr key={r.id}>
                  <td className="p-3 font-medium">{r.run_name}</td>
                  <td className="p-3 font-mono">{r.risk_threshold}</td>
                  <td className="p-3">{r.total_evaluated}</td>
                  <td className="p-3 font-mono">{(r.precision * 100).toFixed(1)}%</td>
                  <td className="p-3 font-mono">{(r.recall * 100).toFixed(1)}%</td>
                  <td className="p-3 font-mono font-bold">{(r.f1_score * 100).toFixed(1)}%</td>
                  <td className="p-3 text-muted-foreground">{formatDateTime(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
};

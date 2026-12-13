import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, GitFork, RefreshCw, ShieldAlert } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, PageHeader, RiskBadge, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

export const TransactionDetailPage: React.FC = () => {
  const { transactionId } = useParams<{ transactionId: string }>();
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [showAllRules, setShowAllRules] = useState(false);

  const isStaff = user && user.role !== "customer";

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["transaction-detail", transactionId],
    queryFn: async () => (await api.get(`/transactions/${transactionId}`)).data,
    enabled: !!transactionId,
  });

  const recalculate = async () => {
    try {
      await api.post(`/risk-assessments/recalculate/${transactionId}`);
      toast({ title: "Risk score recalculated", description: "Previous evaluation preserved in history.", variant: "success" });
      qc.invalidateQueries({ queryKey: ["transaction-detail", transactionId] });
    } catch (err) {
      toast({ title: "Recalculation failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  if (isLoading) return <Skeleton className="h-96" />;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;
  if (!data) return null;

  const assessment = data.latest_assessment;
  const triggeredRules = assessment?.explanation_details?.triggered_rules || [];
  const stats = assessment?.statistical_baseline || {};
  const allRules = data.rule_evaluations || [];
  const displayedRules = showAllRules ? allRules : allRules.filter((r: any) => r.triggered);

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Transaction ${data.transaction_ref}`}
        subtitle={`${formatLabel(data.transaction_type)} • ${data.location_city}, ${data.location_country} • ${formatDateTime(data.transaction_timestamp)}`}
        actions={
          <>
            {isStaff && (
              <>
                <Link to={`/graph?txn=${data.id}`}>
                  <Button variant="outline" size="sm"><GitFork className="w-4 h-4" /> Relationship Graph</Button>
                </Link>
                <Button variant="outline" size="sm" onClick={recalculate}>
                  <RefreshCw className="w-4 h-4" /> Recalculate Risk
                </Button>
                {data.alert && (
                  <Link to={`/alerts/${data.alert.id}`}>
                    <Button size="sm"><ShieldAlert className="w-4 h-4" /> View Alert {data.alert.alert_code}</Button>
                  </Link>
                )}
              </>
            )}
          </>
        }
      />

      {/* Core Metadata */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-muted-foreground">Amount</div>
            <div className="text-2xl font-bold mt-1">{formatCurrency(data.amount, data.currency)}</div>
            <div className="text-xs text-muted-foreground mt-1">{formatLabel(data.payment_method)}</div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-muted-foreground">Deterministic Risk Score</div>
            <div className="mt-2"><RiskBadge level={data.risk_level} score={data.risk_score} /></div>
            <div className="text-xs text-muted-foreground mt-1">Out of 100 (rule-based)</div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-muted-foreground">Transaction Status</div>
            <div className="mt-2"><StatusBadge status={data.status} /></div>
            {data.failure_reason && <div className="text-xs text-red-600 mt-1">{data.failure_reason}</div>}
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 text-xs space-y-1">
            <div><span className="text-muted-foreground">Customer:</span> <strong>{data.customer_name}</strong></div>
            <div><span className="text-muted-foreground">Account:</span> <span className="font-mono">{data.sender_account_number}</span></div>
            <div><span className="text-muted-foreground">Recipient:</span> {data.recipient_name || data.recipient_account_number || "—"}</div>
            <div><span className="text-muted-foreground">Device:</span> <span className="font-mono">{data.device_identifier || "—"}</span></div>
          </CardContent>
        </Card>
      </div>

      {/* Explainable Fraud Summary + Chart */}
      {assessment && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <Card>
            <CardHeader><CardTitle>Explainable Fraud Assessment</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <pre className="whitespace-pre-wrap text-xs bg-muted/50 p-4 rounded-md border font-mono leading-relaxed">
                {assessment.explanation_summary}
              </pre>
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                  Recommended Investigation Steps
                </h4>
                <ul className="list-disc pl-5 text-xs space-y-1">
                  {(assessment.explanation_details?.recommended_steps || []).map((step: string, i: number) => (
                    <li key={i}>{step}</li>
                  ))}
                </ul>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Rule Risk Contribution Breakdown</CardTitle></CardHeader>
            <CardContent className="h-72">
              {triggeredRules.length === 0 ? (
                <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                  Zero fraud rules triggered for this transaction.
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={triggeredRules} layout="vertical" margin={{ left: 30 }}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis dataKey="rule_name" type="category" width={150} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="contribution" name="Risk Points" fill="#ea580c" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Statistical Baseline */}
      {assessment && (
        <Card>
          <CardHeader><CardTitle>Customer Statistical Baseline (Reproducible Snapshot)</CardTitle></CardHeader>
          <CardContent className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 text-xs">
            <div className="p-2.5 rounded bg-muted/40"><div className="text-muted-foreground">History Count</div><div className="font-bold text-sm">{stats.history_count ?? 0}</div></div>
            <div className="p-2.5 rounded bg-muted/40"><div className="text-muted-foreground">Mean Amount</div><div className="font-bold text-sm">{formatCurrency(stats.mean_amount)}</div></div>
            <div className="p-2.5 rounded bg-muted/40"><div className="text-muted-foreground">Median Amount</div><div className="font-bold text-sm">{formatCurrency(stats.median_amount)}</div></div>
            <div className="p-2.5 rounded bg-muted/40"><div className="text-muted-foreground">Z-Score</div><div className="font-bold text-sm">{stats.z_score ?? 0}</div></div>
            <div className="p-2.5 rounded bg-muted/40"><div className="text-muted-foreground">7d Rolling Avg</div><div className="font-bold text-sm">{formatCurrency(stats.rolling_7d_avg)}</div></div>
            <div className="p-2.5 rounded bg-muted/40"><div className="text-muted-foreground">Travel Speed</div><div className="font-bold text-sm">{stats.travel_speed_kmh ? `${stats.travel_speed_kmh} km/h` : "N/A"}</div></div>
            {stats.insufficient_data_note && (
              <div className="col-span-full text-amber-700 dark:text-amber-300">{stats.insufficient_data_note}</div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Expandable Rule Evidence */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle>Rule Evaluation Evidence ({displayedRules.length} shown)</CardTitle>
          <Button size="sm" variant="outline" onClick={() => setShowAllRules(!showAllRules)}>
            {showAllRules ? <><ChevronUp className="w-3.5 h-3.5" /> Triggered Only</> : <><ChevronDown className="w-3.5 h-3.5" /> Show All 18 Rules</>}
          </Button>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                <th className="p-3">Rule</th>
                <th className="p-3">Triggered</th>
                <th className="p-3">Points</th>
                <th className="p-3">Actual Value</th>
                <th className="p-3">Expected Baseline</th>
                <th className="p-3">Threshold</th>
                <th className="p-3">Evidence</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {displayedRules.map((r: any, idx: number) => (
                <tr key={idx} className={r.triggered ? "bg-red-50/30 dark:bg-red-950/10" : ""}>
                  <td className="p-3 font-semibold">{r.rule_name} <span className="text-muted-foreground font-mono">v{r.rule_version}</span></td>
                  <td className="p-3">{r.triggered ? <span className="text-red-600 font-bold">TRIGGERED</span> : "Pass"}</td>
                  <td className="p-3 font-mono">+{r.capped_contribution}</td>
                  <td className="p-3">{r.evidence?.actual_value || "—"}</td>
                  <td className="p-3 text-muted-foreground">{r.evidence?.expected_baseline || "—"}</td>
                  <td className="p-3 text-muted-foreground">{r.evidence?.threshold || "—"}</td>
                  <td className="p-3">{r.evidence?.reason || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
};

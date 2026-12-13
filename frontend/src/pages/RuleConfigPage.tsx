import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Save } from "lucide-react";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, Input, Label, PageHeader, RiskBadge, Select, Skeleton, Textarea,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime } from "@/utils/format";

export const RuleConfigPage: React.FC = () => {
  const { ruleId } = useParams<{ ruleId: string }>();
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const isAdmin = user?.role === "admin";

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["fraud-rule-detail", ruleId],
    queryFn: async () => (await api.get(`/fraud-rules/${ruleId}`)).data,
    enabled: !!ruleId,
  });

  const [weight, setWeight] = useState(20);
  const [severity, setSeverity] = useState("medium");
  const [enabled, setEnabled] = useState(true);
  const [thresholdJson, setThresholdJson] = useState("{}");
  const [changeReason, setChangeReason] = useState("");

  useEffect(() => {
    if (data) {
      setWeight(data.weight);
      setSeverity(data.severity);
      setEnabled(data.enabled);
      setThresholdJson(JSON.stringify(data.threshold_config || {}, null, 2));
    }
  }, [data]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    let parsed: Record<string, any>;
    try {
      parsed = JSON.parse(thresholdJson);
    } catch {
      toast({ title: "Invalid threshold JSON", variant: "error" });
      return;
    }
    try {
      const res = await api.patch(`/fraud-rules/${ruleId}`, {
        weight: Number(weight),
        severity,
        enabled,
        threshold_config: parsed,
        change_reason: changeReason,
      });
      toast({
        title: res.data.pending_approval ? "Submitted for manager approval" : "Rule configuration updated",
        variant: "success",
      });
      setChangeReason("");
      qc.invalidateQueries({ queryKey: ["fraud-rule-detail", ruleId] });
      qc.invalidateQueries({ queryKey: ["fraud-rules"] });
    } catch (err) {
      toast({ title: "Save failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  if (isLoading) return <Skeleton className="h-96" />;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;
  if (!data) return null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${data.name} (${data.rule_code})`}
        subtitle={data.description}
        actions={<Link to="/rules"><Button variant="outline" size="sm"><ArrowLeft className="w-4 h-4" /> Back to Rules</Button></Link>}
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader><CardTitle>Parameters & Thresholds (v{data.version})</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={handleSave} className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label>Risk Weight (0–100)</Label>
                  <Input type="number" min={0} max={100} value={weight} onChange={(e) => setWeight(Number(e.target.value))} disabled={!isAdmin} />
                </div>
                <div>
                  <Label>Severity</Label>
                  <Select value={severity} onChange={(e) => setSeverity(e.target.value)} disabled={!isAdmin}>
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </Select>
                </div>
              </div>
              <label className="flex items-center gap-2 text-xs font-medium cursor-pointer">
                <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} disabled={!isAdmin} />
                Rule Enabled in Detection Pipeline
              </label>
              <div>
                <Label>Threshold Configuration (JSON)</Label>
                <Textarea className="font-mono text-xs min-h-[120px]" value={thresholdJson} onChange={(e) => setThresholdJson(e.target.value)} disabled={!isAdmin} />
              </div>
              {isAdmin && (
                <>
                  <div>
                    <Label>Audit Change Reason (required)</Label>
                    <Input required minLength={3} value={changeReason} onChange={(e) => setChangeReason(e.target.value)} placeholder="Explain why this threshold or weight was adjusted..." />
                  </div>
                  <Button type="submit"><Save className="w-4 h-4" /> Save Configuration</Button>
                </>
              )}
            </form>
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Version History</CardTitle></CardHeader>
            <CardContent className="divide-y text-xs max-h-60 overflow-y-auto">
              {(data.versions || []).map((v: any) => (
                <div key={v.id} className="py-2 flex justify-between gap-2">
                  <div>
                    <span className="font-mono font-semibold">v{v.version}</span> • Weight +{v.weight} • <RiskBadge level={v.severity} />
                    <div className="text-muted-foreground mt-0.5">{v.change_reason}</div>
                  </div>
                  <span className="text-muted-foreground shrink-0">{formatDateTime(v.created_at)}</span>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Recent Triggered Executions ({data.triggered_count})</CardTitle></CardHeader>
            <CardContent className="divide-y text-xs max-h-60 overflow-y-auto">
              {(data.recent_executions || []).map((ex: any) => (
                <div key={ex.id} className="py-2">
                  <div className="flex justify-between">
                    <Link to={`/transactions/${ex.transaction_id}`} className="text-blue-600 hover:underline font-mono">
                      Txn {ex.transaction_id.slice(0, 8)}...
                    </Link>
                    <span className="font-mono font-semibold">+{ex.capped_contribution}</span>
                  </div>
                  <div className="text-muted-foreground">{ex.evidence?.reason}</div>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
};

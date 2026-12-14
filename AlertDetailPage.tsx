import React, { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, UserPlus } from "lucide-react";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, Input, Label, PageHeader, RiskBadge, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency, formatDateTime } from "@/utils/format";

export const AlertDetailPage: React.FC = () => {
  const { alertId } = useParams<{ alertId: string }>();
  const { toast } = useToast();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [analystId, setAnalystId] = useState("");
  const [statusNotes, setStatusNotes] = useState("");
  const [targetStatus, setTargetStatus] = useState("under_investigation");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["alert-detail", alertId],
    queryFn: async () => (await api.get(`/alerts/${alertId}`)).data,
    enabled: !!alertId,
  });

  const { data: analysts } = useQuery({
    queryKey: ["analysts"],
    queryFn: async () => (await api.get("/users/analysts")).data,
  });

  const assignAnalyst = async () => {
    if (!analystId) return;
    try {
      await api.post(`/alerts/${alertId}/assign`, { analyst_id: analystId, reason: "Assigned from alert detail" });
      toast({ title: "Alert assigned", variant: "success" });
      qc.invalidateQueries({ queryKey: ["alert-detail", alertId] });
    } catch (err) {
      toast({ title: "Assignment failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const updateStatus = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.patch(`/alerts/${alertId}/status`, { status: targetStatus, notes: statusNotes });
      toast({ title: "Alert status updated", variant: "success" });
      setStatusNotes("");
      qc.invalidateQueries({ queryKey: ["alert-detail", alertId] });
    } catch (err) {
      toast({ title: "Transition failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const openInvestigation = async () => {
    if (!data) return;
    try {
      const res = await api.post("/investigations", {
        title: `Investigation for ${data.alert_code} (${data.transaction_ref})`,
        description: `Opened from fraud alert ${data.alert_code}`,
        customer_id: data.customer_id,
        priority: data.severity,
        alert_ids: [data.id],
        transaction_ids: [data.transaction_id],
      });
      toast({ title: `Investigation ${res.data.case_number} created`, variant: "success" });
      navigate(`/investigations/${res.data.id}`);
    } catch (err) {
      toast({ title: "Could not open case", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  if (isLoading) return <Skeleton className="h-96" />;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;
  if (!data) return null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Alert ${data.alert_code}`}
        subtitle={`Transaction ${data.transaction_ref} • ${formatCurrency(data.transaction_amount, data.transaction_currency)} • Customer: ${data.customer_name}`}
        actions={
          <>
            <Link to={`/transactions/${data.transaction_id}`}><Button variant="outline" size="sm">Inspect Transaction</Button></Link>
            {data.linked_case_ids?.length > 0 ? (
              <Link to={`/investigations/${data.linked_case_ids[0]}`}>
                <Button size="sm"><Briefcase className="w-4 h-4" /> Open Linked Case</Button>
              </Link>
            ) : (
              <Button size="sm" onClick={openInvestigation}><Briefcase className="w-4 h-4" /> Open Investigation Case</Button>
            )}
          </>
        }
      />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card><CardContent className="p-4"><div className="text-xs text-muted-foreground">Risk Assessment</div><div className="mt-2"><RiskBadge level={data.severity} score={data.risk_score} /></div></CardContent></Card>
        <Card><CardContent className="p-4"><div className="text-xs text-muted-foreground">Current Status</div><div className="mt-2"><StatusBadge status={data.status} /></div></CardContent></Card>
        <Card><CardContent className="p-4"><div className="text-xs text-muted-foreground">Assigned Analyst</div><div className="font-semibold text-sm mt-2">{data.assigned_analyst_name || "Unassigned"}</div></CardContent></Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader><CardTitle>Explainable Fraud Evidence</CardTitle></CardHeader>
          <CardContent>
            <pre className="whitespace-pre-wrap text-xs bg-muted/50 p-4 rounded border font-mono">
              {data.assessment?.explanation_summary || "No risk assessment attached."}
            </pre>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>Assignment & Workflow Controls</CardTitle></CardHeader>
          <CardContent className="space-y-5">
            <div className="space-y-2">
              <Label>Assign / Reassign Analyst</Label>
              <div className="flex gap-2">
                <Select value={analystId} onChange={(e) => setAnalystId(e.target.value)}>
                  <option value="">Select analyst...</option>
                  {(analysts || []).map((u: any) => (
                    <option key={u.id} value={u.id}>{u.full_name}</option>
                  ))}
                </Select>
                <Button onClick={assignAnalyst} disabled={!analystId}><UserPlus className="w-4 h-4" /> Assign</Button>
              </div>
            </div>

            <form onSubmit={updateStatus} className="space-y-3 pt-4 border-t">
              <Label>Update Alert Status</Label>
              <Select value={targetStatus} onChange={(e) => setTargetStatus(e.target.value)}>
                <option value="under_investigation">Under Investigation</option>
                <option value="awaiting_customer_confirmation">Awaiting Customer Confirmation</option>
                <option value="escalated">Escalated</option>
                <option value="false_positive">False Positive</option>
                <option value="resolved">Resolved</option>
                <option value="closed">Closed</option>
              </Select>
              <Input required minLength={3} placeholder="Reason / transition notes..." value={statusNotes} onChange={(e) => setStatusNotes(e.target.value)} />
              <Button type="submit" variant="outline">Update Status</Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Alert Activity History</CardTitle></CardHeader>
        <CardContent className="divide-y text-xs">
          {(data.history || []).map((h: any) => (
            <div key={h.id} className="py-2.5 flex justify-between gap-4">
              <div>
                <span className="font-semibold">{h.action}</span>
                {h.new_status && <span className="text-muted-foreground"> ({h.previous_status || "—"} → {h.new_status})</span>}
                <div className="text-muted-foreground">{h.details}</div>
              </div>
              <span className="text-muted-foreground shrink-0">{formatDateTime(h.created_at)}</span>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
};

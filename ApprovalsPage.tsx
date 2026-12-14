import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import {
  Button, Card, CardContent, EmptyState, ErrorState, Input, Label, ModalDialog, PageHeader, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime, formatLabel } from "@/utils/format";

export const ApprovalsPage: React.FC = () => {
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("pending");
  const [decisionModal, setDecisionModal] = useState<{ id: string; code: string; decision: "approved" | "rejected" } | null>(null);
  const [comments, setComments] = useState("");

  const canDecide = user?.role === "admin" || user?.role === "fraud_manager";

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["approvals", statusFilter],
    queryFn: async () =>
      (await api.get("/approvals", { params: { status: statusFilter || undefined, page_size: 100 } })).data,
  });

  const submitDecision = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!decisionModal) return;
    try {
      await api.post(`/approvals/${decisionModal.id}/decide`, {
        decision: decisionModal.decision,
        decision_comments: comments,
      });
      toast({ title: `Approval ${decisionModal.code} ${decisionModal.decision}`, variant: "success" });
      setDecisionModal(null);
      setComments("");
      qc.invalidateQueries({ queryKey: ["approvals"] });
    } catch (err) {
      toast({ title: "Decision failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Human Approval Governance"
        subtitle="Manager approval required for permanent blocks, transaction reversals, account freezes, and critical changes"
      />

      <Card>
        <CardContent className="p-4 flex gap-3">
          <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="max-w-[200px]">
            <option value="">All Requests</option>
            <option value="pending">Pending Review</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (data?.items || []).length === 0 ? (
        <EmptyState title="No approval requests" description="Approval requests submitted by analysts will appear here." />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                  <th className="p-3">Request</th>
                  <th className="p-3">Requested Action</th>
                  <th className="p-3">Requested By</th>
                  <th className="p-3">Reason & Evidence</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Submitted</th>
                  <th className="p-3 text-right">Decision</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data?.items || []).map((r: any) => (
                  <tr key={r.id}>
                    <td className="p-3 font-mono font-semibold">
                      {r.request_code}
                      {r.case_id && (
                        <div><Link to={`/investigations/${r.case_id}`} className="text-blue-600 hover:underline font-sans">View Case</Link></div>
                      )}
                    </td>
                    <td className="p-3 font-medium">{formatLabel(r.requested_action)}</td>
                    <td className="p-3">{r.requested_by_name}</td>
                    <td className="p-3 max-w-xs">
                      <div>{r.reason}</div>
                      {r.decision_comments && <div className="text-muted-foreground mt-1">Manager: {r.decision_comments}</div>}
                    </td>
                    <td className="p-3"><StatusBadge status={r.status} /></td>
                    <td className="p-3 text-muted-foreground">{formatDateTime(r.created_at)}</td>
                    <td className="p-3 text-right space-x-1.5">
                      {canDecide && r.status === "pending" && r.requested_by !== user?.id ? (
                        <>
                          <Button size="sm" onClick={() => setDecisionModal({ id: r.id, code: r.request_code, decision: "approved" })}>
                            <Check className="w-3.5 h-3.5" /> Approve
                          </Button>
                          <Button size="sm" variant="danger" onClick={() => setDecisionModal({ id: r.id, code: r.request_code, decision: "rejected" })}>
                            <X className="w-3.5 h-3.5" /> Reject
                          </Button>
                        </>
                      ) : r.status === "pending" && r.requested_by === user?.id ? (
                        <span className="text-muted-foreground italic">Self-approval blocked</span>
                      ) : (
                        <span className="text-muted-foreground">{r.reviewed_by_name || "—"}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <ModalDialog
        open={!!decisionModal}
        onClose={() => setDecisionModal(null)}
        title={decisionModal ? `${decisionModal.decision.toUpperCase()} Request ${decisionModal.code}` : "Decision"}
      >
        <form onSubmit={submitDecision} className="space-y-3">
          <div>
            <Label>Decision Comments (required for audit trail)</Label>
            <Input required minLength={3} value={comments} onChange={(e) => setComments(e.target.value)} placeholder="State rationale for approval or rejection..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setDecisionModal(null)}>Cancel</Button>
            <Button type="submit" variant={decisionModal?.decision === "rejected" ? "danger" : "primary"}>
              Confirm {decisionModal?.decision}
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};

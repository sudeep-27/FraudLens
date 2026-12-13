import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckSquare, Download, FileDown, MessageSquarePlus, Send, Upload } from "lucide-react";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, Input, Label, PageHeader, RiskBadge, Select, Skeleton, StatusBadge, Textarea,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, API_BASE_URL, getApiErrorMessage, tokenStorage } from "@/services/api";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

export const InvestigationWorkspacePage: React.FC = () => {
  const { caseId } = useParams<{ caseId: string }>();
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();

  const [noteContent, setNoteContent] = useState("");
  const [noteType, setNoteType] = useState("internal");
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [confirmPrompt, setConfirmPrompt] = useState("Did you authorise this flagged transaction from this device/location?");
  const [findings, setFindings] = useState("");
  const [recAction, setRecAction] = useState("permanent_block_transaction");
  const [evidenceFile, setEvidenceFile] = useState<File | null>(null);
  const [evidenceDesc, setEvidenceDesc] = useState("");
  const [statusReason, setStatusReason] = useState("");
  const [targetCaseStatus, setTargetCaseStatus] = useState("closed");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["case-detail", caseId],
    queryFn: async () => (await api.get(`/investigations/${caseId}`)).data,
    enabled: !!caseId,
  });

  const invalidate = () => qc.invalidateQueries({ queryKey: ["case-detail", caseId] });

  const addNote = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post(`/investigations/${caseId}/notes`, { note_type: noteType, content: noteContent });
      setNoteContent("");
      toast({ title: "Note added", variant: "success" });
      invalidate();
    } catch (err) {
      toast({ title: "Error", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const addTask = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post(`/investigations/${caseId}/tasks`, { title: newTaskTitle });
      setNewTaskTitle("");
      invalidate();
    } catch (err) {
      toast({ title: "Error", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const toggleTask = async (taskId: string, current: boolean) => {
    await api.patch(`/investigations/${caseId}/tasks/${taskId}`, { is_completed: !current });
    invalidate();
  };

  const uploadEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evidenceFile) return;
    const fd = new FormData();
    fd.append("file", evidenceFile);
    if (evidenceDesc) fd.append("description", evidenceDesc);
    try {
      await api.post(`/investigations/${caseId}/evidence`, fd);
      setEvidenceFile(null);
      setEvidenceDesc("");
      toast({ title: "Evidence uploaded", variant: "success" });
      invalidate();
    } catch (err) {
      toast({ title: "Upload failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const requestConfirmation = async () => {
    const txn = data?.transactions?.[0];
    if (!txn) return;
    try {
      await api.post(`/investigations/${caseId}/request-confirmation`, {
        transaction_id: txn.id,
        alert_id: data?.alerts?.[0]?.id,
        prompt_message: confirmPrompt,
      });
      toast({ title: "Customer confirmation request sent", variant: "success" });
      invalidate();
    } catch (err) {
      toast({ title: "Failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const submitRecommendation = async (e: React.FormEvent) => {
    e.preventDefault();
    const txn = data?.transactions?.[0];
    try {
      const res = await api.post(`/investigations/${caseId}/recommend`, {
        findings,
        recommended_action: recAction,
        transaction_id: txn?.id,
        account_id: txn?.sender_account_id,
      });
      toast({
        title: res.data.approval_request ? "Submitted for Manager Approval" : "Case resolved as legitimate",
        variant: "success",
      });
      invalidate();
    } catch (err) {
      toast({ title: "Submission failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const updateCaseStatus = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.patch(`/investigations/${caseId}/status`, { status: targetCaseStatus, reason: statusReason });
      toast({ title: `Case updated to ${targetCaseStatus}`, variant: "success" });
      setStatusReason("");
      invalidate();
    } catch (err) {
      toast({ title: "Status update failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const downloadCasePdf = async () => {
    const res = await fetch(`${API_BASE_URL}/reports/generate?report_type=investigation_cases&format=pdf&case_id=${caseId}`, {
      headers: { Authorization: `Bearer ${tokenStorage.getAccess()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${data?.case_number || "case"}_report.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (isLoading) return <Skeleton className="h-96" />;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;
  if (!data) return null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${data.case_number}: ${data.title}`}
        subtitle={`Customer: ${data.customer_name} • Analyst: ${data.assigned_analyst_name || "Unassigned"} • SLA: ${formatDateTime(data.deadline_at)}`}
        actions={
          <>
            <RiskBadge level={data.priority} />
            <StatusBadge status={data.status} />
            <Button variant="outline" size="sm" onClick={downloadCasePdf}>
              <FileDown className="w-4 h-4" /> Investigation PDF
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left 2 Columns: Transactions, Recommendation, Notes, Evidence */}
        <div className="lg:col-span-2 space-y-6">
          <Card>
            <CardHeader><CardTitle>Linked Transactions ({data.transactions?.length || 0})</CardTitle></CardHeader>
            <CardContent className="divide-y text-xs">
              {(data.transactions || []).map((t: any) => (
                <div key={t.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <Link to={`/transactions/${t.id}`} className="font-mono font-semibold text-blue-600 hover:underline">{t.transaction_ref}</Link>
                    <span className="ml-2 text-muted-foreground">{formatLabel(t.transaction_type)} • {t.location_city}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold">{formatCurrency(t.amount, t.currency)}</span>
                    <RiskBadge level={t.risk_level} score={t.risk_score} />
                    <StatusBadge status={t.status} />
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Findings & Recommended Action</CardTitle></CardHeader>
            <CardContent>
              <form onSubmit={submitRecommendation} className="space-y-3">
                <div>
                  <Label>Investigation Findings</Label>
                  <Textarea
                    required
                    minLength={5}
                    placeholder="Document transaction analysis, customer confirmation, and evidence..."
                    value={findings}
                    onChange={(e) => setFindings(e.target.value)}
                  />
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <Label>Recommended Action</Label>
                    <Select value={recAction} onChange={(e) => setRecAction(e.target.value)}>
                      <option value="permanent_block_transaction">Permanent Block Transaction (Manager Approval)</option>
                      <option value="reverse_transaction">Reverse Transaction (Manager Approval)</option>
                      <option value="freeze_account">Freeze Customer Account (Manager Approval)</option>
                      <option value="suspend_account">Suspend Customer Account (Manager Approval)</option>
                      <option value="close_confirmed_fraud_case">Close as Confirmed Fraud (Manager Approval)</option>
                      <option value="mark_legitimate">Mark as Legitimate / False Positive</option>
                    </Select>
                  </div>
                  <div className="flex items-end">
                    <Button type="submit" className="w-full"><Send className="w-4 h-4" /> Submit Recommendation</Button>
                  </div>
                </div>
              </form>

              {(data.approvals || []).length > 0 && (
                <div className="mt-4 pt-3 border-t space-y-2 text-xs">
                  <div className="font-semibold">Approval Requests</div>
                  {data.approvals.map((ap: any) => (
                    <div key={ap.id} className="p-2 rounded border flex justify-between items-center">
                      <div>
                        <span className="font-mono font-semibold">{ap.request_code}</span> — {formatLabel(ap.requested_action)}
                        {ap.decision_comments && <div className="text-muted-foreground">Decision: {ap.decision_comments}</div>}
                      </div>
                      <StatusBadge status={ap.status} />
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Investigation Notes</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <form onSubmit={addNote} className="space-y-2">
                <div className="flex gap-2">
                  <Select value={noteType} onChange={(e) => setNoteType(e.target.value)} className="max-w-[150px]">
                    <option value="internal">Internal Note</option>
                    <option value="finding">Finding</option>
                    <option value="decision">Decision</option>
                  </Select>
                  <Input required placeholder="Add investigation note..." value={noteContent} onChange={(e) => setNoteContent(e.target.value)} />
                  <Button type="submit"><MessageSquarePlus className="w-4 h-4" /> Add</Button>
                </div>
              </form>
              <div className="divide-y text-xs">
                {(data.notes || []).map((n: any) => (
                  <div key={n.id} className="py-2.5">
                    <div className="flex justify-between text-muted-foreground mb-1">
                      <span><strong>{n.author_name}</strong> ({n.note_type})</span>
                      <span>{formatDateTime(n.created_at)}</span>
                    </div>
                    <p>{n.content}</p>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Supporting Evidence</CardTitle></CardHeader>
            <CardContent className="space-y-3 text-xs">
              <form onSubmit={uploadEvidence} className="flex flex-wrap gap-2 items-center">
                <Input type="file" onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)} className="max-w-xs" required />
                <Input placeholder="Description (optional)" value={evidenceDesc} onChange={(e) => setEvidenceDesc(e.target.value)} className="max-w-xs" />
                <Button type="submit" size="sm"><Upload className="w-3.5 h-3.5" /> Upload</Button>
              </form>
              <div className="divide-y">
                {(data.evidence || []).map((ev: any) => (
                  <div key={ev.id} className="py-2 flex justify-between items-center">
                    <div>
                      <span className="font-medium">{ev.file_name}</span> ({Math.round(ev.file_size_bytes / 1024)} KB)
                      {ev.description && <div className="text-muted-foreground">{ev.description}</div>}
                    </div>
                    <a
                      href={`${API_BASE_URL}/investigations/${caseId}/evidence/${ev.id}/download`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-blue-600 inline-flex items-center gap-1 hover:underline"
                    >
                      <Download className="w-3.5 h-3.5" /> Download
                    </a>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Right Column: Customer, Confirmation, Checklist, Status History */}
        <div className="space-y-6">
          {data.customer && (
            <Card>
              <CardHeader><CardTitle>Customer Profile</CardTitle></CardHeader>
              <CardContent className="text-xs space-y-1.5">
                <div className="font-semibold text-sm">{data.customer.full_name}</div>
                <div className="text-muted-foreground font-mono">{data.customer.customer_code}</div>
                <div>Location: {data.customer.city}, {data.customer.country}</div>
                <div>Prior Fraud Count: <strong>{data.customer.fraud_history_count}</strong></div>
                <div className="pt-1"><RiskBadge level={data.customer.risk_classification} /></div>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader><CardTitle>Customer Confirmation</CardTitle></CardHeader>
            <CardContent className="space-y-3 text-xs">
              <Textarea value={confirmPrompt} onChange={(e) => setConfirmPrompt(e.target.value)} />
              <Button size="sm" variant="outline" onClick={requestConfirmation} className="w-full" disabled={!data.transactions?.length}>
                Request Customer Confirmation
              </Button>
              {(data.customer_confirmations || []).map((cc: any) => (
                <div key={cc.id} className="p-2 border rounded flex justify-between items-center">
                  <span>{formatDateTime(cc.responded_at)}</span>
                  <StatusBadge status={cc.status} />
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Investigation Checklist</CardTitle></CardHeader>
            <CardContent className="space-y-2.5 text-xs">
              {(data.tasks || []).map((tk: any) => (
                <label key={tk.id} className="flex items-start gap-2 cursor-pointer">
                  <input type="checkbox" checked={tk.is_completed} onChange={() => toggleTask(tk.id, tk.is_completed)} className="mt-0.5" />
                  <span className={tk.is_completed ? "line-through text-muted-foreground" : ""}>{tk.title}</span>
                </label>
              ))}
              <form onSubmit={addTask} className="flex gap-1.5 pt-2">
                <Input placeholder="New checklist task..." value={newTaskTitle} onChange={(e) => setNewTaskTitle(e.target.value)} required />
                <Button type="submit" size="sm"><CheckSquare className="w-3.5 h-3.5" /></Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Case Status Transition</CardTitle></CardHeader>
            <CardContent>
              <form onSubmit={updateCaseStatus} className="space-y-2.5 text-xs">
                <Select value={targetCaseStatus} onChange={(e) => setTargetCaseStatus(e.target.value)}>
                  <option value="investigating">Investigating</option>
                  <option value="escalated">Escalated</option>
                  <option value="resolved">Resolved</option>
                  <option value="closed">Closed</option>
                  {(user?.role === "admin" || user?.role === "fraud_manager") && <option value="reopened">Reopen Case</option>}
                </Select>
                <Input required minLength={3} placeholder="Reason for status change..." value={statusReason} onChange={(e) => setStatusReason(e.target.value)} />
                <Button type="submit" size="sm" variant="outline" className="w-full">Apply Status</Button>
              </form>
              <div className="mt-4 pt-3 border-t space-y-2 text-[11px]">
                <div className="font-semibold">Timeline</div>
                {(data.status_history || []).map((sh: any) => (
                  <div key={sh.id} className="border-l-2 border-blue-500 pl-2">
                    <div className="font-medium">{sh.previous_status || "start"} → {sh.new_status}</div>
                    <div className="text-muted-foreground">{sh.reason}</div>
                    <div className="text-muted-foreground">{formatDateTime(sh.created_at)}</div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
};

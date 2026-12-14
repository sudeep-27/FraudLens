import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Eye, Plus } from "lucide-react";
import {
  Button, Card, CardContent, EmptyState, ErrorState, Input, Label, ModalDialog, PageHeader, RiskBadge, Select, Skeleton, StatusBadge, Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime } from "@/utils/format";

export const InvestigationsListPage: React.FC = () => {
  const { toast } = useToast();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({ title: "", description: "", customer_id: "", priority: "high" });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["cases", search, status, priority],
    queryFn: async () =>
      (
        await api.get("/investigations", {
          params: { search: search || undefined, status: status || undefined, priority: priority || undefined, page_size: 100 },
        })
      ).data,
  });

  const { data: customers } = useQuery({
    queryKey: ["customers-dropdown-cases"],
    queryFn: async () => (await api.get("/customers", { params: { page_size: 100 } })).data.items,
    enabled: createOpen,
  });

  const createCase = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await api.post("/investigations", form);
      toast({ title: `Case ${res.data.case_number} created`, variant: "success" });
      setCreateOpen(false);
      qc.invalidateQueries({ queryKey: ["cases"] });
      navigate(`/investigations/${res.data.id}`);
    } catch (err) {
      toast({ title: "Creation failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Investigation Cases"
        subtitle="Manage end-to-end fraud investigations, linked transactions, evidence, and manager approvals"
        actions={<Button onClick={() => setCreateOpen(true)}><Plus className="w-4 h-4" /> Create Case</Button>}
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3">
          <Input placeholder="Search case number or title..." value={search} onChange={(e) => setSearch(e.target.value)} className="max-w-xs" />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-[200px]">
            <option value="">All Statuses</option>
            <option value="open">Open</option>
            <option value="investigating">Investigating</option>
            <option value="awaiting_information">Awaiting Information</option>
            <option value="awaiting_approval">Awaiting Approval</option>
            <option value="confirmed_fraud">Confirmed Fraud</option>
            <option value="legitimate_transaction">Legitimate Transaction</option>
            <option value="escalated">Escalated</option>
            <option value="resolved">Resolved</option>
            <option value="closed">Closed</option>
          </Select>
          <Select value={priority} onChange={(e) => setPriority(e.target.value)} className="max-w-[160px]">
            <option value="">All Priorities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-72" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (data?.items || []).length === 0 ? (
        <EmptyState title="No investigation cases found" description="Open an investigation from a fraud alert or create one directly." />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                  <th className="p-3">Case</th>
                  <th className="p-3">Customer</th>
                  <th className="p-3">Analyst</th>
                  <th className="p-3">Priority</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Deadline</th>
                  <th className="p-3 text-right">Workspace</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data?.items || []).map((c: any) => (
                  <tr key={c.id} className="hover:bg-accent/30">
                    <td className="p-3">
                      <Link to={`/investigations/${c.id}`} className="font-mono font-semibold text-blue-600 hover:underline">{c.case_number}</Link>
                      <div className="font-medium mt-0.5">{c.title}</div>
                    </td>
                    <td className="p-3">{c.customer_name}</td>
                    <td className="p-3">{c.assigned_analyst_name || "Unassigned"}</td>
                    <td className="p-3"><RiskBadge level={c.priority} /></td>
                    <td className="p-3"><StatusBadge status={c.status} /></td>
                    <td className="p-3">
                      <div className="flex items-center gap-1">
                        {c.is_overdue && <Clock className="w-3.5 h-3.5 text-red-600" />}
                        <span className={c.is_overdue ? "text-red-600 font-semibold" : "text-muted-foreground"}>{formatDateTime(c.deadline_at)}</span>
                      </div>
                    </td>
                    <td className="p-3 text-right">
                      <Link to={`/investigations/${c.id}`}>
                        <Button size="sm" variant="outline"><Eye className="w-3.5 h-3.5" /> Open</Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <ModalDialog open={createOpen} onClose={() => setCreateOpen(false)} title="Create Investigation Case">
        <form onSubmit={createCase} className="space-y-3">
          <div><Label>Title</Label><Input required minLength={4} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
          <div>
            <Label>Customer</Label>
            <Select required value={form.customer_id} onChange={(e) => setForm({ ...form, customer_id: e.target.value })}>
              <option value="">Select customer...</option>
              {(customers || []).map((c: any) => (
                <option key={c.id} value={c.id}>{c.full_name} ({c.customer_code})</option>
              ))}
            </Select>
          </div>
          <div>
            <Label>Priority</Label>
            <Select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </Select>
          </div>
          <div><Label>Description</Label><Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button type="submit">Create Case</Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};

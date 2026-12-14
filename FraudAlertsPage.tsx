import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Eye, UserCheck } from "lucide-react";
import {
  Button, Card, CardContent, EmptyState, ErrorState, Input, PageHeader, RiskBadge, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency, formatDateTime } from "@/utils/format";

export const FraudAlertsPage: React.FC = () => {
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [search, setSearch] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkAnalystId, setBulkAnalystId] = useState("");

  const isManagerOrAdmin = user?.role === "admin" || user?.role === "fraud_manager";

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["alerts", severity, status, overdueOnly, search],
    queryFn: async () =>
      (
        await api.get("/alerts", {
          params: {
            severity: severity || undefined,
            status: status || undefined,
            overdue_only: overdueOnly || undefined,
            search: search || undefined,
            page_size: 100,
          },
        })
      ).data,
  });

  const { data: analysts } = useQuery({
    queryKey: ["analysts"],
    queryFn: async () => (await api.get("/users/analysts")).data,
  });

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleBulkAssign = async () => {
    if (!bulkAnalystId || selectedIds.length === 0) return;
    try {
      await api.post("/alerts/bulk-assign", { alert_ids: selectedIds, analyst_id: bulkAnalystId });
      toast({ title: `Assigned ${selectedIds.length} alerts`, variant: "success" });
      setSelectedIds([]);
      qc.invalidateQueries({ queryKey: ["alerts"] });
    } catch (err) {
      toast({ title: "Bulk assign failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Fraud Alert Queue"
        subtitle="Prioritized fraud alerts with SLA deadlines, workload assignment, and one-click investigation"
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap items-center gap-3">
          <Input placeholder="Search alert code..." value={search} onChange={(e) => setSearch(e.target.value)} className="max-w-[200px]" />
          <Select value={severity} onChange={(e) => setSeverity(e.target.value)} className="max-w-[160px]">
            <option value="">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
          </Select>
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-[210px]">
            <option value="">All Statuses</option>
            <option value="new">New</option>
            <option value="assigned">Assigned</option>
            <option value="under_investigation">Under Investigation</option>
            <option value="awaiting_manager_approval">Awaiting Approval</option>
            <option value="escalated">Escalated</option>
            <option value="resolved">Resolved</option>
            <option value="false_positive">False Positive</option>
          </Select>
          <label className="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" checked={overdueOnly} onChange={(e) => setOverdueOnly(e.target.checked)} />
            Overdue SLA only
          </label>

          {isManagerOrAdmin && selectedIds.length > 0 && (
            <div className="flex items-center gap-2 ml-auto">
              <Select value={bulkAnalystId} onChange={(e) => setBulkAnalystId(e.target.value)} className="max-w-[180px] h-8 text-xs">
                <option value="">Assign {selectedIds.length} to...</option>
                {(analysts || []).map((a: any) => (
                  <option key={a.id} value={a.id}>{a.full_name}</option>
                ))}
              </Select>
              <Button size="sm" onClick={handleBulkAssign} disabled={!bulkAnalystId}>
                <UserCheck className="w-3.5 h-3.5" /> Assign
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-72" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (data?.items || []).length === 0 ? (
        <EmptyState title="No fraud alerts found" description="Alerts appear automatically when transactions meet medium, high, or critical thresholds." />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                  {isManagerOrAdmin && <th className="p-3 w-8"></th>}
                  <th className="p-3">Alert</th>
                  <th className="p-3">Transaction</th>
                  <th className="p-3">Customer</th>
                  <th className="p-3">Risk</th>
                  <th className="p-3">Assigned Analyst</th>
                  <th className="p-3">SLA Deadline</th>
                  <th className="p-3">Status</th>
                  <th className="p-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data?.items || []).map((a: any) => (
                  <tr key={a.id} className="hover:bg-accent/30">
                    {isManagerOrAdmin && (
                      <td className="p-3">
                        <input type="checkbox" checked={selectedIds.includes(a.id)} onChange={() => toggleSelect(a.id)} />
                      </td>
                    )}
                    <td className="p-3 font-mono font-semibold">
                      <Link to={`/alerts/${a.id}`} className="text-blue-600 hover:underline">{a.alert_code}</Link>
                    </td>
                    <td className="p-3">
                      <Link to={`/transactions/${a.transaction_id}`} className="font-mono hover:underline">{a.transaction_ref}</Link>
                      <div className="text-muted-foreground">{formatCurrency(a.transaction_amount, a.transaction_currency)}</div>
                    </td>
                    <td className="p-3">{a.customer_name}</td>
                    <td className="p-3"><RiskBadge level={a.severity} score={a.risk_score} /></td>
                    <td className="p-3">{a.assigned_analyst_name || <span className="text-muted-foreground">Unassigned</span>}</td>
                    <td className="p-3">
                      <div className="flex items-center gap-1">
                        {a.is_overdue && <Clock className="w-3.5 h-3.5 text-red-600" />}
                        <span className={a.is_overdue ? "text-red-600 font-semibold" : "text-muted-foreground"}>
                          {formatDateTime(a.deadline_at)}
                        </span>
                      </div>
                    </td>
                    <td className="p-3"><StatusBadge status={a.status} /></td>
                    <td className="p-3 text-right">
                      <Link to={`/alerts/${a.id}`}>
                        <Button size="sm" variant="outline"><Eye className="w-3.5 h-3.5" /> Inspect</Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  );
};

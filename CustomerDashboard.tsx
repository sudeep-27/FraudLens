import React from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, CreditCard, PlusCircle, Wallet } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, KpiCard, PageHeader, RiskBadge, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

export const CustomerDashboard: React.FC = () => {
  const { toast } = useToast();
  const qc = useQueryClient();

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["dashboard-customer"],
    queryFn: async () => (await api.get("/analytics/dashboard")).data,
  });

  const { data: confirmations } = useQuery({
    queryKey: ["customer-confirmations"],
    queryFn: async () => (await api.get("/customer-reports/confirmations")).data,
  });

  const respondConfirmation = async (id: string, decision: "confirmed_legitimate" | "disputed_fraud") => {
    try {
      await api.post(`/customer-reports/confirmations/${id}/respond`, { decision });
      toast({ title: "Confirmation recorded", variant: "success" });
      qc.invalidateQueries({ queryKey: ["customer-confirmations"] });
      qc.invalidateQueries({ queryKey: ["dashboard-customer"] });
    } catch (err) {
      toast({ title: "Action failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  if (isLoading) return <div className="grid grid-cols-1 md:grid-cols-3 gap-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;

  const kpis = data?.kpis || {};
  const pendingConfirmations = (confirmations || []).filter((c: any) => c.status === "pending");

  return (
    <div className="space-y-6">
      <PageHeader
        title="My Banking Overview"
        subtitle="Manage your synthetic accounts, submit simulated transactions, and review fraud alerts"
        actions={
          <>
            <Link to="/transactions/new"><Button size="sm"><PlusCircle className="w-4 h-4" /> New Transaction</Button></Link>
            <Link to="/report-fraud"><Button variant="outline" size="sm"><AlertTriangle className="w-4 h-4" /> Report Fraud</Button></Link>
          </>
        }
      />

      {pendingConfirmations.length > 0 && (
        <Card className="border-amber-400 bg-amber-50/50 dark:bg-amber-950/20">
          <CardHeader><CardTitle className="text-amber-800 dark:text-amber-300">Action Required: Flagged Transaction Confirmation</CardTitle></CardHeader>
          <CardContent className="space-y-3">
            {pendingConfirmations.map((c: any) => (
              <div key={c.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-md border bg-card">
                <div>
                  <div className="font-semibold text-sm">{c.transaction_ref} — {formatCurrency(c.transaction_amount)}</div>
                  <p className="text-xs text-muted-foreground mt-0.5">{c.prompt_message}</p>
                </div>
                <div className="flex gap-2 shrink-0">
                  <Button size="sm" onClick={() => respondConfirmation(c.id, "confirmed_legitimate")}>Yes, I Authorised This</Button>
                  <Button size="sm" variant="danger" onClick={() => respondConfirmation(c.id, "disputed_fraud")}>No, Unauthorised</Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard title="Total Balance" value={formatCurrency(kpis.total_balance)} subtitle={`Available: ${formatCurrency(kpis.available_balance)}`} icon={<Wallet className="w-4 h-4" />} />
        <KpiCard title="Monthly Spending" value={formatCurrency(kpis.monthly_spending)} accent="amber" icon={<CreditCard className="w-4 h-4" />} />
        <KpiCard title="Active Accounts" value={kpis.account_count ?? 0} accent="green" />
        <KpiCard title="Unread Notifications" value={kpis.unread_notifications ?? 0} accent="blue" icon={<Bell className="w-4 h-4" />} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>My Accounts</CardTitle>
            <Link to="/accounts" className="text-xs text-blue-600 hover:underline">Manage</Link>
          </CardHeader>
          <CardContent className="space-y-3">
            {(data?.accounts || []).length === 0 ? (
              <div className="text-xs text-muted-foreground">
                No accounts yet. <Link to="/accounts" className="text-blue-600 underline">Open your first synthetic account</Link>.
              </div>
            ) : (
              (data?.accounts || []).map((a: any) => (
                <div key={a.id} className="p-3 rounded-md border flex items-center justify-between">
                  <div>
                    <div className="font-mono text-sm font-semibold">{a.account_number}</div>
                    <div className="text-xs text-muted-foreground">{formatLabel(a.account_type)}</div>
                  </div>
                  <div className="text-right">
                    <div className="font-bold text-sm">{formatCurrency(a.balance, a.currency)}</div>
                    <StatusBadge status={a.status} />
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Spending by Category</CardTitle></CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.spending_by_category || []}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="category" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="amount" name="Amount (₹)" fill="#2563eb" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle>Recent Transactions</CardTitle>
          <Link to="/my-transactions" className="text-xs text-blue-600 hover:underline">View full history</Link>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs text-muted-foreground">
                  <th className="py-2 pr-3">Reference</th>
                  <th className="py-2 pr-3">Recipient / Type</th>
                  <th className="py-2 pr-3">Amount</th>
                  <th className="py-2 pr-3">Risk</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2">Date</th>
                </tr>
              </thead>
              <tbody className="divide-y text-xs">
                {(data?.recent_transactions || []).map((t: any) => (
                  <tr key={t.id}>
                    <td className="py-2.5 pr-3 font-mono">
                      <Link to={`/transactions/${t.id}`} className="text-blue-600 hover:underline">{t.transaction_ref}</Link>
                    </td>
                    <td className="py-2.5 pr-3">{t.recipient_name} ({formatLabel(t.transaction_type)})</td>
                    <td className="py-2.5 pr-3 font-semibold">{formatCurrency(t.amount, t.currency)}</td>
                    <td className="py-2.5 pr-3"><RiskBadge level={t.risk_level} /></td>
                    <td className="py-2.5 pr-3"><StatusBadge status={t.status} /></td>
                    <td className="py-2.5 text-muted-foreground">{formatDateTime(t.transaction_timestamp)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

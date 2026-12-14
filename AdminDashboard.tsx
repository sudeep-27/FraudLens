import React from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity, AlertTriangle, Briefcase, CheckCircle2, CreditCard, Shield, Users, Wallet,
} from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, KpiCard, PageHeader, Skeleton,
} from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency, formatDateTime } from "@/utils/format";

const RISK_COLORS: Record<string, string> = {
  low: "#10b981",
  medium: "#f59e0b",
  high: "#f97316",
  critical: "#ef4444",
};

export const AdminDashboard: React.FC = () => {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["dashboard-admin"],
    queryFn: async () => (await api.get("/analytics/dashboard")).data,
  });

  const { data: overview } = useQuery({
    queryKey: ["analytics-overview-30"],
    queryFn: async () => (await api.get("/analytics/overview?days=30")).data,
  });

  if (isLoading) return <div className="grid grid-cols-1 md:grid-cols-4 gap-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;

  const kpis = data?.kpis || {};
  return (
    <div className="space-y-6">
      <PageHeader
        title="Administrator Command Center"
        subtitle="System-wide transaction volume, fraud risk posture, governance, and audit activity"
        actions={
          <>
            <Link to="/rules"><Button variant="outline" size="sm">Manage Rules</Button></Link>
            <Link to="/users"><Button variant="outline" size="sm">Manage Users</Button></Link>
            <Link to="/simulator"><Button size="sm">Run Simulator</Button></Link>
          </>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard title="Total Users" value={kpis.total_users ?? 0} icon={<Users className="w-4 h-4" />} />
        <KpiCard title="Active Customers" value={kpis.active_customers ?? 0} icon={<Shield className="w-4 h-4" />} />
        <KpiCard title="Total Accounts" value={kpis.total_accounts ?? 0} icon={<Wallet className="w-4 h-4" />} />
        <KpiCard title="Total Transactions" value={kpis.total_transactions ?? 0} subtitle={formatCurrency(kpis.total_transaction_value)} icon={<CreditCard className="w-4 h-4" />} />
        <KpiCard title="Flagged Transactions" value={kpis.flagged_transactions ?? 0} accent="amber" icon={<AlertTriangle className="w-4 h-4" />} />
        <KpiCard title="Active Investigations" value={kpis.active_investigations ?? 0} accent="amber" icon={<Briefcase className="w-4 h-4" />} />
        <KpiCard title="Confirmed Fraud Cases" value={kpis.confirmed_fraud_cases ?? 0} accent="red" icon={<Activity className="w-4 h-4" />} />
        <KpiCard title="Pending Approvals" value={kpis.pending_approvals ?? 0} accent="blue" icon={<CheckCircle2 className="w-4 h-4" />} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Daily Transaction Volume & Flagged Activity</CardTitle></CardHeader>
          <CardContent className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={overview?.daily_transactions || []}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="volume" name="Total Txns" fill="#2563eb" radius={[4, 4, 0, 0]} />
                <Bar dataKey="flagged" name="Flagged" fill="#f97316" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>Alerts by Severity</CardTitle></CardHeader>
          <CardContent className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={overview?.alerts_by_severity || []} dataKey="count" nameKey="severity" cx="50%" cy="46%" outerRadius={75} label>
                  {(overview?.alerts_by_severity || []).map((entry: any, idx: number) => (
                    <Cell key={idx} fill={RISK_COLORS[entry.severity] || "#64748b"} />
                  ))}
                </Pie>
                <Tooltip />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle>Recent System Activity</CardTitle>
          <Link to="/audit-logs" className="text-xs text-blue-600 hover:underline">View full audit log</Link>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs text-muted-foreground">
                  <th className="py-2 pr-4">Action</th>
                  <th className="py-2 pr-4">Resource</th>
                  <th className="py-2 pr-4">Actor</th>
                  <th className="py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data?.recent_system_activity || []).map((a: any) => (
                  <tr key={a.id} className="text-xs">
                    <td className="py-2.5 pr-4 font-mono font-medium">{a.action}</td>
                    <td className="py-2.5 pr-4">{a.resource_type}</td>
                    <td className="py-2.5 pr-4 text-muted-foreground">{a.user_email || "system"}</td>
                    <td className="py-2.5 text-muted-foreground">{formatDateTime(a.created_at)}</td>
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

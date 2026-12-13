import React from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertOctagon, CheckSquare, Clock, Percent, ShieldCheck } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, KpiCard, PageHeader, Skeleton,
} from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";

export const ManagerDashboard: React.FC = () => {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["dashboard-manager"],
    queryFn: async () => (await api.get("/analytics/dashboard")).data,
  });

  if (isLoading) return <div className="grid grid-cols-1 md:grid-cols-4 gap-4">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;

  const kpis = data?.kpis || {};
  return (
    <div className="space-y-6">
      <PageHeader
        title="Fraud Manager Operations Overview"
        subtitle="Team workload, pending human approvals, SLA compliance, and false-positive telemetry"
        actions={
          <>
            <Link to="/approvals"><Button size="sm">Review Approvals ({kpis.pending_approvals ?? 0})</Button></Link>
            <Link to="/analytics"><Button variant="outline" size="sm">Deep Analytics</Button></Link>
          </>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard title="Pending Approvals" value={kpis.pending_approvals ?? 0} accent="red" icon={<CheckSquare className="w-4 h-4" />} />
        <KpiCard title="Active Cases" value={kpis.active_investigations ?? 0} accent="amber" icon={<ShieldCheck className="w-4 h-4" />} />
        <KpiCard title="Escalated Cases" value={kpis.escalated_cases ?? 0} accent="red" icon={<AlertOctagon className="w-4 h-4" />} />
        <KpiCard title="Confirmed Fraud" value={kpis.confirmed_fraud_cases ?? 0} accent="red" />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <KpiCard title="Avg Resolution Time" value={`${kpis.avg_resolution_hours ?? 0} hrs`} icon={<Clock className="w-4 h-4" />} />
        <KpiCard title="SLA Compliance" value={`${kpis.sla_compliance_pct ?? 100}%`} accent="green" icon={<Percent className="w-4 h-4" />} />
        <KpiCard title="False-Positive Rate" value={`${kpis.false_positive_rate_pct ?? 0}%`} accent="amber" />
      </div>

      <Card>
        <CardHeader><CardTitle>Analyst Team Workload & Case Throughput</CardTitle></CardHeader>
        <CardContent className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data?.team_workload || []}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
              <XAxis dataKey="analyst_name" tick={{ fontSize: 12 }} />
              <YAxis tick={{ fontSize: 12 }} />
              <Tooltip />
              <Bar dataKey="open_alerts" name="Open Alerts" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              <Bar dataKey="open_cases" name="Open Cases" fill="#2563eb" radius={[4, 4, 0, 0]} />
              <Bar dataKey="resolved_cases" name="Resolved Cases" fill="#10b981" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>
    </div>
  );
};

import React from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Briefcase, Clock, ShieldAlert } from "lucide-react";
import {
  Button, Card, CardContent, CardHeader, CardTitle, ErrorState, KpiCard, PageHeader, RiskBadge, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime } from "@/utils/format";

export const AnalystDashboard: React.FC = () => {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["dashboard-analyst"],
    queryFn: async () => (await api.get("/analytics/dashboard")).data,
  });

  if (isLoading) return <div className="grid grid-cols-1 md:grid-cols-3 gap-4">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>;
  if (error) return <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />;

  const kpis = data?.kpis || {};
  return (
    <div className="space-y-6">
      <PageHeader
        title="Fraud Analyst Workbench"
        subtitle="Prioritized fraud alerts, active investigations, SLA deadlines, and case evidence"
        actions={
          <>
            <Link to="/alerts"><Button variant="outline" size="sm">Alert Queue</Button></Link>
            <Link to="/investigations"><Button size="sm">Open Cases</Button></Link>
          </>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-4">
        <KpiCard title="Assigned Alerts" value={kpis.assigned_alerts ?? 0} icon={<ShieldAlert className="w-4 h-4" />} />
        <KpiCard title="Pending Cases" value={kpis.pending_investigations ?? 0} icon={<Briefcase className="w-4 h-4" />} />
        <KpiCard title="High-Priority" value={kpis.high_priority_cases ?? 0} accent="amber" icon={<AlertTriangle className="w-4 h-4" />} />
        <KpiCard title="Critical Alerts" value={kpis.critical_alerts ?? 0} accent="red" icon={<ShieldAlert className="w-4 h-4" />} />
        <KpiCard title="Overdue Cases" value={kpis.overdue_investigations ?? 0} accent="red" icon={<Clock className="w-4 h-4" />} />
        <KpiCard title="Recently Resolved" value={kpis.recently_resolved_count ?? 0} accent="green" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Priority Alert Queue</CardTitle>
            <Link to="/alerts" className="text-xs text-blue-600 hover:underline">Manage all alerts</Link>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {(data?.priority_alerts || []).map((a: any) => (
              <Link
                key={a.id}
                to={`/alerts/${a.id}`}
                className="flex items-center justify-between p-3 rounded-md border hover:bg-accent/50 transition-colors"
              >
                <div>
                  <div className="font-semibold text-sm">{a.alert_code}</div>
                  <div className="text-xs text-muted-foreground">SLA Due: {formatDateTime(a.deadline_at)}</div>
                </div>
                <div className="flex items-center gap-2">
                  <RiskBadge level={a.severity} score={a.risk_score} />
                  <StatusBadge status={a.status} />
                </div>
              </Link>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Recently Resolved Investigations</CardTitle>
            <Link to="/investigations" className="text-xs text-blue-600 hover:underline">View all cases</Link>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {(data?.recently_resolved || []).map((c: any) => (
              <Link
                key={c.id}
                to={`/investigations/${c.id}`}
                className="flex items-center justify-between p-3 rounded-md border hover:bg-accent/50 transition-colors"
              >
                <div className="min-w-0 pr-3">
                  <div className="font-semibold text-sm">{c.case_number}</div>
                  <div className="text-xs text-muted-foreground truncate">{c.title}</div>
                </div>
                <StatusBadge status={c.status} />
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

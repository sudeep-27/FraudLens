import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Sliders } from "lucide-react";
import {
  Button, Card, CardContent, ErrorState, PageHeader, RiskBadge, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";
import { formatLabel } from "@/utils/format";

export const FraudRulesPage: React.FC = () => {
  const [category, setCategory] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["fraud-rules", category],
    queryFn: async () => (await api.get("/fraud-rules", { params: { category: category || undefined } })).data,
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Rule-Based Fraud Detection Engine"
        subtitle="18 deterministic, configurable fraud rules stored in the database with version control and execution telemetry"
      />

      <Card>
        <CardContent className="p-4 flex gap-3">
          <Select value={category} onChange={(e) => setCategory(e.target.value)} className="max-w-[200px]">
            <option value="">All Categories</option>
            <option value="amount">Amount</option>
            <option value="velocity">Velocity</option>
            <option value="location">Location</option>
            <option value="device">Device</option>
            <option value="pattern">Pattern</option>
            <option value="entity">Entity</option>
            <option value="account">Account</option>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-72" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                  <th className="p-3">Rule</th>
                  <th className="p-3">Category</th>
                  <th className="p-3">Weight</th>
                  <th className="p-3">Severity</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Triggers / Evals</th>
                  <th className="p-3">Version</th>
                  <th className="p-3 text-right">Configure</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data || []).map((r: any) => (
                  <tr key={r.id} className="hover:bg-accent/30">
                    <td className="p-3">
                      <div className="font-semibold">{r.name}</div>
                      <div className="text-muted-foreground font-mono">{r.rule_code}</div>
                    </td>
                    <td className="p-3">{formatLabel(r.category)}</td>
                    <td className="p-3 font-mono font-bold">+{r.weight}</td>
                    <td className="p-3"><RiskBadge level={r.severity} /></td>
                    <td className="p-3"><StatusBadge status={r.enabled ? "active" : "suspended"} /></td>
                    <td className="p-3 font-mono">{r.triggered_count} / {r.total_evaluations}</td>
                    <td className="p-3 font-mono">v{r.version}</td>
                    <td className="p-3 text-right">
                      <Link to={`/rules/${r.id}`}>
                        <Button size="sm" variant="outline"><Sliders className="w-3.5 h-3.5" /> Configure</Button>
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

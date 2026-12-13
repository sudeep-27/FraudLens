import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, ErrorState, Input, PageHeader, Skeleton } from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime } from "@/utils/format";

export const AuditLogsPage: React.FC = () => {
  const [search, setSearch] = useState("");
  const [resourceType, setResourceType] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["audit-logs", search, resourceType],
    queryFn: async () =>
      (await api.get("/audit-logs", { params: { search: search || undefined, resource_type: resourceType || undefined, page_size: 100 } })).data,
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Immutable Audit Logs"
        subtitle="Cryptographically correlated trail of authentication, transactions, rules, investigations, and approvals"
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3">
          <Input placeholder="Search action, actor email, resource ID..." value={search} onChange={(e) => setSearch(e.target.value)} className="max-w-xs" />
          <Input placeholder="Filter resource type (e.g. transaction, fraud_rule)" value={resourceType} onChange={(e) => setResourceType(e.target.value)} className="max-w-xs" />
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
                  <th className="p-3">Timestamp</th>
                  <th className="p-3">Action</th>
                  <th className="p-3">Actor</th>
                  <th className="p-3">Resource</th>
                  <th className="p-3">Correlation ID</th>
                  <th className="p-3">Changes</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data?.items || []).map((a: any) => (
                  <tr key={a.id}>
                    <td className="p-3 text-muted-foreground whitespace-nowrap">{formatDateTime(a.created_at)}</td>
                    <td className="p-3 font-mono font-semibold">{a.action}</td>
                    <td className="p-3">{a.user_email || "system"}</td>
                    <td className="p-3 font-mono">{a.resource_type}:{a.resource_id?.slice(0, 8) || "—"}</td>
                    <td className="p-3 font-mono text-muted-foreground">{a.correlation_id?.slice(0, 12) || "—"}</td>
                    <td className="p-3 max-w-sm truncate font-mono text-[11px] text-muted-foreground">
                      {a.updated_values ? JSON.stringify(a.updated_values) : "—"}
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

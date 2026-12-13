import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Download, Eye, PlusCircle } from "lucide-react";
import {
  Button, Card, CardContent, EmptyState, ErrorState, Input, PageHeader, RiskBadge, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { api, API_BASE_URL, getApiErrorMessage, tokenStorage } from "@/services/api";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

export const TransactionsListPage: React.FC = () => {
  const { user } = useAuth();
  const [search, setSearch] = useState("");
  const [riskLevel, setRiskLevel] = useState("");
  const [status, setStatus] = useState("");
  const [txnType, setTxnType] = useState("");
  const [sortBy, setSortBy] = useState("transaction_timestamp");
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(1);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["transactions", search, riskLevel, status, txnType, sortBy, sortDir, page],
    queryFn: async () =>
      (
        await api.get("/transactions", {
          params: {
            search: search || undefined,
            risk_level: riskLevel || undefined,
            status: status || undefined,
            transaction_type: txnType || undefined,
            sort_by: sortBy,
            sort_dir: sortDir,
            page,
            page_size: 20,
          },
        })
      ).data,
  });

  const exportCsv = async () => {
    const res = await fetch(`${API_BASE_URL}/transactions/export/csv`, {
      headers: { Authorization: `Bearer ${tokenStorage.getAccess()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "fraudlens_transactions.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Transaction Monitoring Ledger"
        subtitle="Search, filter, sort, and inspect transactions with deterministic risk scores and triggered rules"
        actions={
          <>
            <Button variant="outline" size="sm" onClick={exportCsv}>
              <Download className="w-4 h-4" /> Export CSV
            </Button>
            {(user?.role === "admin" || user?.role === "customer") && (
              <Link to="/transactions/new">
                <Button size="sm"><PlusCircle className="w-4 h-4" /> New Transaction</Button>
              </Link>
            )}
          </>
        }
      />

      <Card>
        <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <Input placeholder="Search ref, recipient, city..." value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          <Select value={riskLevel} onChange={(e) => { setRiskLevel(e.target.value); setPage(1); }}>
            <option value="">All Risk Levels</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </Select>
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
            <option value="">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="under_review">Under Review</option>
            <option value="on_hold">On Hold</option>
            <option value="blocked">Blocked</option>
            <option value="failed">Failed</option>
            <option value="reversed">Reversed</option>
          </Select>
          <Select value={txnType} onChange={(e) => { setTxnType(e.target.value); setPage(1); }}>
            <option value="">All Types</option>
            <option value="upi_payment">UPI Payment</option>
            <option value="bank_transfer">Bank Transfer</option>
            <option value="card_payment">Card Payment</option>
            <option value="merchant_payment">Merchant Payment</option>
            <option value="atm_withdrawal">ATM Withdrawal</option>
            <option value="online_payment">Online Payment</option>
            <option value="deposit">Deposit</option>
          </Select>
          <Select value={`${sortBy}:${sortDir}`} onChange={(e) => { const [sb, sd] = e.target.value.split(":"); setSortBy(sb); setSortDir(sd); }}>
            <option value="transaction_timestamp:desc">Newest First</option>
            <option value="risk_score:desc">Highest Risk First</option>
            <option value="amount_minor:desc">Highest Amount First</option>
            <option value="amount_minor:asc">Lowest Amount First</option>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-72" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (data?.items || []).length === 0 ? (
        <EmptyState title="No transactions match your filters" description="Adjust search criteria or submit a simulated transaction." />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
                  <th className="p-3">Reference</th>
                  <th className="p-3">Customer / Account</th>
                  <th className="p-3">Amount</th>
                  <th className="p-3">Type / Location</th>
                  <th className="p-3">Risk</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Timestamp</th>
                  <th className="p-3 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y text-xs">
                {(data?.items || []).map((t: any) => (
                  <tr key={t.id} className="hover:bg-accent/30">
                    <td className="p-3 font-mono font-semibold">
                      <Link to={`/transactions/${t.id}`} className="text-blue-600 hover:underline">{t.transaction_ref}</Link>
                    </td>
                    <td className="p-3">
                      <div>{t.customer_name || "—"}</div>
                      <div className="text-muted-foreground font-mono">{t.sender_account_number}</div>
                    </td>
                    <td className="p-3 font-semibold">{formatCurrency(t.amount, t.currency)}</td>
                    <td className="p-3">
                      <div>{formatLabel(t.transaction_type)}</div>
                      <div className="text-muted-foreground">{t.location_city}, {t.location_country}</div>
                    </td>
                    <td className="p-3"><RiskBadge level={t.risk_level} score={t.risk_score} /></td>
                    <td className="p-3"><StatusBadge status={t.status} /></td>
                    <td className="p-3 text-muted-foreground">{formatDateTime(t.transaction_timestamp)}</td>
                    <td className="p-3 text-right">
                      <Link to={`/transactions/${t.id}`}>
                        <Button size="sm" variant="outline"><Eye className="w-3.5 h-3.5" /> Details</Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
          <div className="flex items-center justify-between px-4 py-3 border-t text-xs text-muted-foreground">
            <span>Total: {data?.total || 0} transactions</span>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
              <span className="py-1.5 px-2">Page {page}</span>
              <Button size="sm" variant="outline" disabled={page * 20 >= (data?.total || 0)} onClick={() => setPage((p) => p + 1)}>Next</Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
};

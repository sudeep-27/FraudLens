import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Download, PlusCircle, Receipt } from "lucide-react";
import {
  Button, Card, CardContent, EmptyState, ErrorState, Input, ModalDialog, PageHeader, RiskBadge, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { api, API_BASE_URL, getApiErrorMessage, tokenStorage } from "@/services/api";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

export const CustomerTransactionsPage: React.FC = () => {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [receipt, setReceipt] = useState<any | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["my-transactions", search, status],
    queryFn: async () =>
      (await api.get("/transactions", { params: { search: search || undefined, status: status || undefined, page_size: 50 } })).data,
  });

  const viewReceipt = async (id: string) => {
    const res = await api.get(`/transactions/${id}/receipt`);
    setReceipt(res.data);
  };

  const exportCsv = async () => {
    const res = await fetch(`${API_BASE_URL}/transactions/export/csv`, {
      headers: { Authorization: `Bearer ${tokenStorage.getAccess()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "my_transactions.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="My Transaction History"
        subtitle="Review your simulated payments, download receipts, or report an unauthorised transaction"
        actions={
          <>
            <Button variant="outline" size="sm" onClick={exportCsv}><Download className="w-4 h-4" /> Export CSV</Button>
            <Link to="/transactions/new"><Button size="sm"><PlusCircle className="w-4 h-4" /> Submit Transaction</Button></Link>
          </>
        }
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3">
          <Input placeholder="Search reference or recipient..." value={search} onChange={(e) => setSearch(e.target.value)} className="max-w-xs" />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-[180px]">
            <option value="">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="on_hold">On Hold</option>
            <option value="under_review">Under Review</option>
            <option value="blocked">Blocked</option>
            <option value="reversed">Reversed</option>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (data?.items || []).length === 0 ? (
        <EmptyState title="No transactions yet" description="Submit your first simulated transaction to see it here." />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
                  <th className="p-3">Reference</th>
                  <th className="p-3">Recipient / Type</th>
                  <th className="p-3">Amount</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Risk</th>
                  <th className="p-3">Date</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y text-xs">
                {(data?.items || []).map((t: any) => (
                  <tr key={t.id}>
                    <td className="p-3 font-mono font-semibold">
                      <Link to={`/transactions/${t.id}`} className="text-blue-600 hover:underline">{t.transaction_ref}</Link>
                    </td>
                    <td className="p-3">{t.recipient_name || t.recipient_account_number || formatLabel(t.transaction_type)}</td>
                    <td className="p-3 font-semibold">{formatCurrency(t.amount, t.currency)}</td>
                    <td className="p-3"><StatusBadge status={t.status} /></td>
                    <td className="p-3"><RiskBadge level={t.risk_level} /></td>
                    <td className="p-3 text-muted-foreground">{formatDateTime(t.transaction_timestamp)}</td>
                    <td className="p-3 text-right space-x-2">
                      <Button size="sm" variant="outline" onClick={() => viewReceipt(t.id)}><Receipt className="w-3.5 h-3.5" /> Receipt</Button>
                      <Link to={`/report-fraud?txn=${t.id}`}>
                        <Button size="sm" variant="ghost" className="text-red-600"><AlertTriangle className="w-3.5 h-3.5" /> Report</Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <ModalDialog open={!!receipt} onClose={() => setReceipt(null)} title="Transaction Receipt">
        {receipt && (
          <div className="space-y-3 text-xs">
            <div className="p-3 rounded border bg-muted/30 space-y-1.5">
              <div className="flex justify-between"><span className="text-muted-foreground">Receipt No:</span><span className="font-mono font-semibold">{receipt.receipt_number}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Transaction Ref:</span><span className="font-mono">{receipt.transaction_ref}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Customer:</span><span>{receipt.customer_name}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Account:</span><span className="font-mono">{receipt.sender_account_number}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Recipient:</span><span>{receipt.recipient_name}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Amount:</span><span className="font-bold">{formatCurrency(receipt.amount, receipt.currency)}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Status:</span><StatusBadge status={receipt.status} /></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Location:</span><span>{receipt.location}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Timestamp:</span><span>{formatDateTime(receipt.timestamp)}</span></div>
            </div>
            <p className="text-[11px] text-muted-foreground">{receipt.note}</p>
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="outline" onClick={() => window.print()}>Print</Button>
              <Button size="sm" onClick={() => setReceipt(null)}>Close</Button>
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
};

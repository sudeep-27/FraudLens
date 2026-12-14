import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Plus } from "lucide-react";
import {
  Button, Card, CardContent, ErrorState, Input, Label, ModalDialog, PageHeader, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

export const AccountsPage: React.FC = () => {
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [ledgerId, setLedgerId] = useState<string | null>(null);
  const [statusModal, setStatusModal] = useState<{ id: string; current: string } | null>(null);
  const [statusReason, setStatusReason] = useState("");
  const [newStatus, setNewStatus] = useState("frozen");

  const [form, setForm] = useState({
    customer_id: "",
    account_type: "savings",
    currency: "INR",
    initial_deposit: "25000.00",
    daily_limit: "200000.00",
    per_txn_limit: "100000.00",
  });

  const isStaffManager = user?.role === "admin" || user?.role === "fraud_manager";
  const canCreate = isStaffManager || user?.role === "customer";

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["accounts"],
    queryFn: async () => (await api.get("/accounts", { params: { page_size: 100 } })).data,
  });

  const { data: customers } = useQuery({
    queryKey: ["customers-dropdown"],
    queryFn: async () => (await api.get("/customers", { params: { page_size: 100 } })).data.items,
    enabled: isStaffManager,
  });

  const { data: acctDetail } = useQuery({
    queryKey: ["account-ledger", ledgerId],
    queryFn: async () => (await api.get(`/accounts/${ledgerId}`)).data,
    enabled: !!ledgerId,
  });

  const createAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/accounts", {
        ...form,
        customer_id: user?.role === "customer" ? undefined : form.customer_id,
      });
      toast({ title: "Synthetic bank account created", variant: "success" });
      setCreateOpen(false);
      qc.invalidateQueries({ queryKey: ["accounts"] });
    } catch (err) {
      toast({ title: "Creation failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const applyStatusChange = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!statusModal) return;
    try {
      await api.patch(`/accounts/${statusModal.id}/status`, { status: newStatus, reason: statusReason });
      toast({ title: `Account updated to ${newStatus}`, variant: "success" });
      setStatusModal(null);
      setStatusReason("");
      qc.invalidateQueries({ queryKey: ["accounts"] });
    } catch (err) {
      toast({ title: "Failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Simulated Bank Accounts"
        subtitle="Manage account balances, daily transaction limits, restriction status, and immutable ledger records"
        actions={canCreate && <Button onClick={() => setCreateOpen(true)}><Plus className="w-4 h-4" /> Open Synthetic Account</Button>}
      />

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
                  <th className="p-3">Account Number</th>
                  <th className="p-3">Account Holder</th>
                  <th className="p-3">Type</th>
                  <th className="p-3">Current Balance</th>
                  <th className="p-3">Available</th>
                  <th className="p-3">Daily Limit</th>
                  <th className="p-3">Status</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y text-xs">
                {(data?.items || []).map((a: any) => (
                  <tr key={a.id} className="hover:bg-accent/30">
                    <td className="p-3 font-mono font-semibold">{a.account_number}</td>
                    <td className="p-3">{a.customer_name || a.customer_id}</td>
                    <td className="p-3">{formatLabel(a.account_type)}</td>
                    <td className="p-3 font-semibold">{formatCurrency(a.balance, a.currency)}</td>
                    <td className="p-3">{formatCurrency(a.available_balance, a.currency)}</td>
                    <td className="p-3 text-muted-foreground">{formatCurrency(a.daily_limit, a.currency)}</td>
                    <td className="p-3"><StatusBadge status={a.status} /></td>
                    <td className="p-3 text-right space-x-2">
                      <Button size="sm" variant="outline" onClick={() => setLedgerId(a.id)}>
                        <BookOpen className="w-3.5 h-3.5" /> Ledger
                      </Button>
                      {isStaffManager && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            setStatusModal({ id: a.id, current: a.status });
                            setNewStatus(a.status === "active" ? "frozen" : "active");
                          }}
                        >
                          {a.status === "active" ? "Restrict" : "Reactivate"}
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <ModalDialog open={createOpen} onClose={() => setCreateOpen(false)} title="Open Synthetic Account">
        <form onSubmit={createAccount} className="space-y-3">
          {isStaffManager && (
            <div>
              <Label>Customer</Label>
              <Select required value={form.customer_id} onChange={(e) => setForm({ ...form, customer_id: e.target.value })}>
                <option value="">Select customer...</option>
                {(customers || []).map((c: any) => (
                  <option key={c.id} value={c.id}>{c.full_name} ({c.customer_code})</option>
                ))}
              </Select>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>Account Type</Label>
              <Select value={form.account_type} onChange={(e) => setForm({ ...form, account_type: e.target.value })}>
                <option value="savings">Savings</option>
                <option value="checking">Checking</option>
                <option value="current">Current</option>
                <option value="business">Business</option>
              </Select>
            </div>
            <div>
              <Label>Initial Simulated Deposit</Label>
              <Input type="number" step="0.01" required value={form.initial_deposit} onChange={(e) => setForm({ ...form, initial_deposit: e.target.value })} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>Daily Limit</Label>
              <Input type="number" step="0.01" required value={form.daily_limit} onChange={(e) => setForm({ ...form, daily_limit: e.target.value })} />
            </div>
            <div>
              <Label>Per-Transaction Limit</Label>
              <Input type="number" step="0.01" required value={form.per_txn_limit} onChange={(e) => setForm({ ...form, per_txn_limit: e.target.value })} />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button type="submit">Create Account</Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={!!ledgerId} onClose={() => setLedgerId(null)} title={acctDetail ? `Account Ledger — ${acctDetail.account_number}` : "Account Ledger"}>
        {acctDetail && (
          <div className="space-y-3 text-xs">
            <div className="flex justify-between p-2.5 rounded bg-muted/40">
              <span>Balance: <strong>{formatCurrency(acctDetail.balance, acctDetail.currency)}</strong></span>
              <span>Available: <strong>{formatCurrency(acctDetail.available_balance, acctDetail.currency)}</strong></span>
            </div>
            {(acctDetail.ledger_entries || []).length === 0 ? (
              <div className="text-muted-foreground text-center py-6">No ledger entries recorded yet.</div>
            ) : (
              <div className="max-h-72 overflow-y-auto divide-y">
                {acctDetail.ledger_entries.map((le: any) => (
                  <div key={le.id} className="py-2 flex justify-between gap-2">
                    <div>
                      <div className="font-semibold">{formatLabel(le.entry_type)}</div>
                      <div className="text-muted-foreground">{le.description}</div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="font-mono font-semibold">{formatCurrency(le.amount, le.currency)}</div>
                      <div className="text-muted-foreground">Bal: {formatCurrency(le.balance_after, le.currency)}</div>
                      <div className="text-[10px] text-muted-foreground">{formatDateTime(le.created_at)}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </ModalDialog>

      <ModalDialog open={!!statusModal} onClose={() => setStatusModal(null)} title="Update Account Status">
        <form onSubmit={applyStatusChange} className="space-y-3">
          <div>
            <Label>Target Status</Label>
            <Select value={newStatus} onChange={(e) => setNewStatus(e.target.value)}>
              <option value="active">Active</option>
              <option value="frozen">Frozen</option>
              <option value="suspended">Suspended</option>
              <option value="closed">Closed</option>
            </Select>
          </div>
          <div>
            <Label>Authorisation Reason</Label>
            <Input required minLength={3} value={statusReason} onChange={(e) => setStatusReason(e.target.value)} placeholder="State reason for audit log..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setStatusModal(null)}>Cancel</Button>
            <Button type="submit">Confirm Update</Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};

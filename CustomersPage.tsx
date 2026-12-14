import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Plus, Smartphone } from "lucide-react";
import {
  Button, Card, CardContent, ErrorState, Input, Label, ModalDialog, PageHeader, RiskBadge, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency, formatDateTime } from "@/utils/format";

export const CustomersPage: React.FC = () => {
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [newCust, setNewCust] = useState({ full_name: "", email: "", phone: "+91-9800000001", city: "Mumbai", country: "India", risk_classification: "low" });
  const [newDev, setNewDev] = useState({ device_identifier: "", device_name: "", device_type: "mobile" });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["customers", search, riskFilter],
    queryFn: async () =>
      (await api.get("/customers", { params: { search: search || undefined, risk: riskFilter || undefined, page_size: 100 } })).data,
  });

  const { data: detail } = useQuery({
    queryKey: ["customer-detail", selectedId],
    queryFn: async () => (await api.get(`/customers/${selectedId}`)).data,
    enabled: !!selectedId,
  });

  const createCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/customers", newCust);
      toast({ title: "Synthetic customer created", variant: "success" });
      setCreateOpen(false);
      qc.invalidateQueries({ queryKey: ["customers"] });
    } catch (err) {
      toast({ title: "Failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const addDevice = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    try {
      await api.post(`/customers/${selectedId}/devices`, { ...newDev, is_trusted: true });
      toast({ title: "Trusted device added", variant: "success" });
      setNewDev({ device_identifier: "", device_name: "", device_type: "mobile" });
      qc.invalidateQueries({ queryKey: ["customer-detail", selectedId] });
    } catch (err) {
      toast({ title: "Failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Customer Risk Profiles"
        subtitle="Inspect synthetic customer profiles, trusted devices, locations, accounts, and fraud history"
        actions={
          (user?.role === "admin" || user?.role === "fraud_manager") && (
            <Button onClick={() => setCreateOpen(true)}><Plus className="w-4 h-4" /> New Customer</Button>
          )
        }
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3">
          <Input placeholder="Search name, code, city, email..." value={search} onChange={(e) => setSearch(e.target.value)} className="max-w-xs" />
          <Select value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)} className="max-w-[180px]">
            <option value="">All Risk Levels</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </Select>
        </CardContent>
      </Card>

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
                  <th className="p-3">Customer</th>
                  <th className="p-3">Location</th>
                  <th className="p-3">Accounts / Balance</th>
                  <th className="p-3">Risk Class</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Fraud History</th>
                  <th className="p-3 text-right">Profile</th>
                </tr>
              </thead>
              <tbody className="divide-y text-xs">
                {(data?.items || []).map((c: any) => (
                  <tr key={c.id} className="hover:bg-accent/30">
                    <td className="p-3">
                      <div className="font-semibold">{c.full_name}</div>
                      <div className="text-muted-foreground font-mono">{c.customer_code} • {c.email}</div>
                    </td>
                    <td className="p-3">{c.city}, {c.country}</td>
                    <td className="p-3">
                      <div>{c.account_count} acct(s)</div>
                      <div className="font-semibold">{formatCurrency(c.total_balance)}</div>
                    </td>
                    <td className="p-3"><RiskBadge level={c.risk_classification} /></td>
                    <td className="p-3"><StatusBadge status={c.status} /></td>
                    <td className="p-3">{c.fraud_history_count}</td>
                    <td className="p-3 text-right">
                      <Button size="sm" variant="outline" onClick={() => setSelectedId(c.id)}>
                        <Eye className="w-3.5 h-3.5" /> Inspect
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <ModalDialog open={createOpen} onClose={() => setCreateOpen(false)} title="Create Synthetic Customer">
        <form onSubmit={createCustomer} className="space-y-3">
          <div><Label>Full Name</Label><Input required value={newCust.full_name} onChange={(e) => setNewCust({ ...newCust, full_name: e.target.value })} /></div>
          <div><Label>Email</Label><Input type="email" required value={newCust.email} onChange={(e) => setNewCust({ ...newCust, email: e.target.value })} /></div>
          <div className="grid grid-cols-2 gap-3">
            <div><Label>Phone</Label><Input required value={newCust.phone} onChange={(e) => setNewCust({ ...newCust, phone: e.target.value })} /></div>
            <div><Label>City</Label><Input required value={newCust.city} onChange={(e) => setNewCust({ ...newCust, city: e.target.value })} /></div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button type="submit">Create Customer</Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={!!selectedId} onClose={() => setSelectedId(null)} title={detail ? `${detail.full_name} (${detail.customer_code})` : "Customer Profile"}>
        {detail && (
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-2 gap-2 p-3 rounded bg-muted/40">
              <div><span className="text-muted-foreground">Email:</span> {detail.email}</div>
              <div><span className="text-muted-foreground">Phone:</span> {detail.phone}</div>
              <div><span className="text-muted-foreground">Home:</span> {detail.city}, {detail.country}</div>
              <div><span className="text-muted-foreground">Fraud Count:</span> {detail.fraud_history_count}</div>
            </div>

            <div>
              <h4 className="font-semibold mb-1.5">Trusted Devices ({detail.devices?.length || 0})</h4>
              <div className="space-y-1.5">
                {(detail.devices || []).map((d: any) => (
                  <div key={d.id} className="flex items-center justify-between p-2 border rounded">
                    <span className="flex items-center gap-1.5 font-mono"><Smartphone className="w-3.5 h-3.5" /> {d.device_identifier}</span>
                    <StatusBadge status={d.is_trusted ? "active" : "suspended"} />
                  </div>
                ))}
              </div>
              <form onSubmit={addDevice} className="flex gap-2 mt-2">
                <Input placeholder="Device ID (e.g. DEV-01)" value={newDev.device_identifier} onChange={(e) => setNewDev({ ...newDev, device_identifier: e.target.value })} required />
                <Button type="submit" size="sm">Trust Device</Button>
              </form>
            </div>

            <div>
              <h4 className="font-semibold mb-1.5">Known Locations</h4>
              <div className="flex flex-wrap gap-1.5">
                {(detail.trusted_locations || []).map((l: any) => (
                  <span key={l.id} className="px-2 py-1 rounded bg-secondary text-xs">{l.city}, {l.country} ({l.usage_count}x)</span>
                ))}
              </div>
            </div>

            <div>
              <h4 className="font-semibold mb-1.5">Recent Transactions</h4>
              <div className="space-y-1 max-h-40 overflow-y-auto">
                {(detail.recent_transactions || []).map((t: any) => (
                  <div key={t.id} className="flex justify-between p-1.5 border-b">
                    <span className="font-mono">{t.transaction_ref}</span>
                    <span>{formatCurrency(t.amount, t.currency)}</span>
                    <span>{formatDateTime(t.transaction_timestamp)}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
};

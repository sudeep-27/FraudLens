import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import {
  Button, Card, CardContent, ErrorState, Input, Label, ModalDialog, PageHeader, RiskBadge, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime, formatLabel } from "@/utils/format";

export const WatchlistsPage: React.FC = () => {
  const { user } = useAuth();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ entity_type: "account", entity_value: "", reason: "", severity: "high" });
  const canEdit = user?.role === "admin" || user?.role === "fraud_manager";

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["watchlists"],
    queryFn: async () => (await api.get("/watchlists")).data,
  });

  const addEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/watchlists/entries", form);
      toast({ title: "Watchlist entry added", variant: "success" });
      setOpen(false);
      setForm({ entity_type: "account", entity_value: "", reason: "", severity: "high" });
      qc.invalidateQueries({ queryKey: ["watchlists"] });
    } catch (err) {
      toast({ title: "Failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const toggleActive = async (id: string, curr: boolean) => {
    await api.patch(`/watchlists/entries/${id}`, { is_active: !curr });
    qc.invalidateQueries({ queryKey: ["watchlists"] });
  };

  const deleteEntry = async (id: string) => {
    await api.delete(`/watchlists/entries/${id}`);
    toast({ title: "Entry removed", variant: "success" });
    qc.invalidateQueries({ queryKey: ["watchlists"] });
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Watchlist & Blacklist Management"
        subtitle="Locally maintained watchlists checked by Rule 10 (Blacklisted Entity) during every evaluation"
        actions={canEdit && <Button onClick={() => setOpen(true)}><Plus className="w-4 h-4" /> Add Watchlist Entry</Button>}
      />

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState message={getApiErrorMessage(error)} onRetry={() => refetch()} />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                  <th className="p-3">Entity Type</th>
                  <th className="p-3">Entity Identifier</th>
                  <th className="p-3">Reason</th>
                  <th className="p-3">Severity</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Added</th>
                  {canEdit && <th className="p-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data?.entries || []).map((e: any) => (
                  <tr key={e.id}>
                    <td className="p-3 font-medium">{formatLabel(e.entity_type)}</td>
                    <td className="p-3 font-mono font-semibold">{e.entity_value}</td>
                    <td className="p-3">{e.reason}</td>
                    <td className="p-3"><RiskBadge level={e.severity} /></td>
                    <td className="p-3"><StatusBadge status={e.is_active ? "active" : "suspended"} /></td>
                    <td className="p-3 text-muted-foreground">{formatDateTime(e.created_at)}</td>
                    {canEdit && (
                      <td className="p-3 text-right space-x-2">
                        <Button size="sm" variant="outline" onClick={() => toggleActive(e.id, e.is_active)}>
                          {e.is_active ? "Disable" : "Enable"}
                        </Button>
                        <Button size="sm" variant="danger" onClick={() => deleteEntry(e.id)}>
                          <Trash2 className="w-3.5 h-3.5" />
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <ModalDialog open={open} onClose={() => setOpen(false)} title="Add Watchlist Entry">
        <form onSubmit={addEntry} className="space-y-3">
          <div>
            <Label>Entity Type</Label>
            <Select value={form.entity_type} onChange={(e) => setForm({ ...form, entity_type: e.target.value })}>
              <option value="account">Recipient Account</option>
              <option value="merchant">Merchant Code / Name</option>
              <option value="device">Device Identifier</option>
              <option value="ip">IP Address</option>
            </Select>
          </div>
          <div><Label>Identifier Value</Label><Input required value={form.entity_value} onChange={(e) => setForm({ ...form, entity_value: e.target.value })} placeholder="e.g. EXT-999001 or DEV-BLACKLIST-77" /></div>
          <div><Label>Reason</Label><Input required value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></div>
          <div>
            <Label>Severity</Label>
            <Select value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </Select>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit">Add Entry</Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};

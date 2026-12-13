import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Unlock, UserCheck, UserX } from "lucide-react";
import {
  Button, Card, CardContent, ErrorState, Input, Label, ModalDialog, PageHeader, Select, Skeleton, StatusBadge,
} from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { formatDateTime, formatLabel } from "@/utils/format";

export const UserManagementPage: React.FC = () => {
  const { toast } = useToast();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    role: "fraud_analyst",
    phone: "",
    department: "Fraud Operations",
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["users", search, roleFilter],
    queryFn: async () =>
      (await api.get("/users", { params: { search: search || undefined, role: roleFilter || undefined, page_size: 100 } })).data,
  });

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/users", form);
      toast({ title: "Staff user created", variant: "success" });
      setCreateOpen(false);
      setForm({ full_name: "", email: "", password: "", role: "fraud_analyst", phone: "", department: "Fraud Operations" });
      qc.invalidateQueries({ queryKey: ["users"] });
    } catch (err) {
      toast({ title: "Error", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const toggleActive = async (id: string, current: boolean) => {
    try {
      await api.patch(`/users/${id}`, { is_active: !current });
      toast({ title: !current ? "User activated" : "User deactivated", variant: "success" });
      qc.invalidateQueries({ queryKey: ["users"] });
    } catch (err) {
      toast({ title: "Update failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const changeRole = async (id: string, role: string) => {
    try {
      await api.patch(`/users/${id}`, { role });
      toast({ title: "Role updated", variant: "success" });
      qc.invalidateQueries({ queryKey: ["users"] });
    } catch (err) {
      toast({ title: "Role update failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const unlockUser = async (id: string) => {
    try {
      await api.patch(`/users/${id}`, { unlock: true });
      toast({ title: "User lockout cleared", variant: "success" });
      qc.invalidateQueries({ queryKey: ["users"] });
    } catch (err) {
      toast({ title: "Failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="User & Role Management"
        subtitle="Create staff accounts, assign roles, manage lockouts and account activation"
        actions={<Button onClick={() => setCreateOpen(true)}><Plus className="w-4 h-4" /> Create Staff User</Button>}
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3">
          <Input
            placeholder="Search by name or email..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="max-w-xs"
          />
          <Select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} className="max-w-[200px]">
            <option value="">All Roles</option>
            <option value="admin">Administrator</option>
            <option value="fraud_analyst">Fraud Analyst</option>
            <option value="fraud_manager">Fraud Manager</option>
            <option value="customer">Customer</option>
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
                  <th className="p-3">User</th>
                  <th className="p-3">Role</th>
                  <th className="p-3">Department</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Last Login</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y text-xs">
                {(data?.items || []).map((u: any) => (
                  <tr key={u.id}>
                    <td className="p-3">
                      <div className="font-semibold">{u.full_name}</div>
                      <div className="text-muted-foreground">{u.email}</div>
                    </td>
                    <td className="p-3">
                      <Select
                        value={u.role}
                        onChange={(e) => changeRole(u.id, e.target.value)}
                        className="h-8 text-xs max-w-[155px]"
                      >
                        <option value="admin">Admin</option>
                        <option value="fraud_analyst">Fraud Analyst</option>
                        <option value="fraud_manager">Fraud Manager</option>
                        <option value="customer">Customer</option>
                      </Select>
                    </td>
                    <td className="p-3 text-muted-foreground">{u.department || "—"}</td>
                    <td className="p-3">
                      <StatusBadge status={u.is_active ? "active" : "suspended"} />
                      {u.locked_until && <span className="ml-2 text-red-600 font-semibold">Locked</span>}
                    </td>
                    <td className="p-3 text-muted-foreground">{formatDateTime(u.last_login_at)}</td>
                    <td className="p-3 text-right space-x-2">
                      {u.locked_until && (
                        <Button size="sm" variant="outline" onClick={() => unlockUser(u.id)}>
                          <Unlock className="w-3.5 h-3.5" /> Unlock
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant={u.is_active ? "outline" : "primary"}
                        onClick={() => toggleActive(u.id, u.is_active)}
                      >
                        {u.is_active ? <><UserX className="w-3.5 h-3.5" /> Deactivate</> : <><UserCheck className="w-3.5 h-3.5" /> Activate</>}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <ModalDialog open={createOpen} onClose={() => setCreateOpen(false)} title="Create Staff or Customer Account">
        <form onSubmit={handleCreate} className="space-y-3">
          <div>
            <Label>Full Name</Label>
            <Input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          </div>
          <div>
            <Label>Email</Label>
            <Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </div>
          <div>
            <Label>Initial Password (min 8 chars)</Label>
            <Input type="password" required minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>Role</Label>
              <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                <option value="fraud_analyst">Fraud Analyst</option>
                <option value="fraud_manager">Fraud Manager</option>
                <option value="admin">Administrator</option>
                <option value="customer">Customer</option>
              </Select>
            </div>
            <div>
              <Label>Department</Label>
              <Input value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button type="submit">Create User</Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};

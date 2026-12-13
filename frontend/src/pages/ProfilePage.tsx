import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, CardContent, CardHeader, CardTitle, Input, Label, PageHeader, StatusBadge } from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatDateTime, formatLabel } from "@/utils/format";

export const ProfilePage: React.FC = () => {
  const { user, refreshUser } = useAuth();
  const { toast } = useToast();
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [phone, setPhone] = useState(user?.phone || "");
  const [city, setCity] = useState(user?.city || "");
  const [currPwd, setCurrPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");

  const { data: activity } = useQuery({
    queryKey: ["auth-activity"],
    queryFn: async () => (await api.get("/auth/activity")).data,
  });

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.patch("/auth/me", { full_name: fullName, phone, city: city || undefined });
      await refreshUser();
      toast({ title: "Profile updated", variant: "success" });
    } catch (err) {
      toast({ title: "Update failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/auth/change-password", { current_password: currPwd, new_password: newPwd });
      setCurrPwd("");
      setNewPwd("");
      toast({ title: "Password changed successfully", variant: "success" });
    } catch (err) {
      toast({ title: "Password change failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <PageHeader title="Profile & Account Security" subtitle={`${user?.email} • Role: ${formatLabel(user?.role)}`} />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <Card>
          <CardHeader><CardTitle>Personal Details</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={saveProfile} className="space-y-3">
              <div><Label>Full Name</Label><Input required value={fullName} onChange={(e) => setFullName(e.target.value)} /></div>
              <div><Label>Phone</Label><Input value={phone} onChange={(e) => setPhone(e.target.value)} /></div>
              {user?.role === "customer" && (
                <div><Label>City</Label><Input value={city} onChange={(e) => setCity(e.target.value)} /></div>
              )}
              <Button type="submit">Save Profile</Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>Change Password</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={changePassword} className="space-y-3">
              <div><Label>Current Password</Label><Input type="password" required value={currPwd} onChange={(e) => setCurrPwd(e.target.value)} /></div>
              <div><Label>New Password (min 8 chars)</Label><Input type="password" required minLength={8} value={newPwd} onChange={(e) => setNewPwd(e.target.value)} /></div>
              <Button type="submit" variant="outline">Update Password</Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Recent Authentication Activity</CardTitle></CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                <th className="p-3">Event</th>
                <th className="p-3">Outcome</th>
                <th className="p-3">Details</th>
                <th className="p-3">IP</th>
                <th className="p-3">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {(activity || []).map((a: any) => (
                <tr key={a.id}>
                  <td className="p-3 font-medium">{formatLabel(a.event_type)}</td>
                  <td className="p-3"><StatusBadge status={a.success ? "active" : "rejected"} /></td>
                  <td className="p-3 text-muted-foreground">{a.details}</td>
                  <td className="p-3 font-mono">{a.ip_address || "127.0.0.1"}</td>
                  <td className="p-3 text-muted-foreground">{formatDateTime(a.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
};

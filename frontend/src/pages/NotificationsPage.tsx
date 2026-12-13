import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCheck } from "lucide-react";
import { Button, Card, CardContent, CardHeader, CardTitle, EmptyState, PageHeader, RiskBadge } from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api } from "@/services/api";
import { formatDateTime, formatLabel } from "@/utils/format";

export const NotificationsPage: React.FC = () => {
  const { toast } = useToast();
  const qc = useQueryClient();
  const [unreadOnly, setUnreadOnly] = useState(false);

  const { data } = useQuery({
    queryKey: ["notifications-list", unreadOnly],
    queryFn: async () => (await api.get("/notifications", { params: { unread_only: unreadOnly, page_size: 50 } })).data,
  });

  const { data: prefs } = useQuery({
    queryKey: ["notification-prefs"],
    queryFn: async () => (await api.get("/notifications/preferences")).data,
  });

  const markRead = async (id: string) => {
    await api.patch(`/notifications/${id}/read`);
    qc.invalidateQueries({ queryKey: ["notifications-list"] });
    qc.invalidateQueries({ queryKey: ["notifications-bell"] });
  };

  const markAllRead = async () => {
    await api.post("/notifications/read-all");
    toast({ title: "All notifications marked read", variant: "success" });
    qc.invalidateQueries({ queryKey: ["notifications-list"] });
    qc.invalidateQueries({ queryKey: ["notifications-bell"] });
  };

  const togglePref = async (key: string, val: boolean) => {
    await api.put("/notifications/preferences", { [key]: !val });
    toast({ title: "Preferences updated", variant: "success" });
    qc.invalidateQueries({ queryKey: ["notification-prefs"] });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Notifications & Alert Preferences"
        subtitle="Persistent role-specific in-app notifications"
        actions={
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => setUnreadOnly(!unreadOnly)}>
              {unreadOnly ? "Show All" : "Unread Only"}
            </Button>
            <Button size="sm" onClick={markAllRead}><CheckCheck className="w-4 h-4" /> Mark All Read</Button>
          </div>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Notification Feed ({data?.unread_count ?? 0} unread)</CardTitle></CardHeader>
          <CardContent className="divide-y text-xs">
            {(data?.items || []).length === 0 ? (
              <EmptyState title="No notifications" description="You are all caught up." />
            ) : (
              (data?.items || []).map((n: any) => (
                <div key={n.id} className={`py-3 flex items-start justify-between gap-4 ${!n.is_read ? "bg-blue-50/30 dark:bg-blue-950/10 px-2 rounded" : ""}`}>
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-sm">{n.title}</span>
                      {n.severity !== "info" && <RiskBadge level={n.severity === "warning" ? "medium" : n.severity} />}
                    </div>
                    <p className="text-muted-foreground">{n.message}</p>
                    <div className="text-[11px] text-muted-foreground">{formatLabel(n.category)} • {formatDateTime(n.created_at)}</div>
                  </div>
                  {!n.is_read && (
                    <Button size="sm" variant="outline" onClick={() => markRead(n.id)}>
                      <Check className="w-3.5 h-3.5" /> Read
                    </Button>
                  )}
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>Notification Preferences</CardTitle></CardHeader>
          <CardContent className="space-y-3 text-xs">
            {prefs && Object.entries(prefs).map(([key, val]: [string, any]) => (
              <label key={key} className="flex items-center justify-between p-2 rounded border cursor-pointer">
                <span>{formatLabel(key)}</span>
                <input type="checkbox" checked={!!val} onChange={() => togglePref(key, !!val)} />
              </label>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

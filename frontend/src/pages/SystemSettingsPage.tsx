import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { Button, Card, CardContent, CardHeader, CardTitle, Label, PageHeader, Textarea } from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";

export const SystemSettingsPage: React.FC = () => {
  const { toast } = useToast();
  const qc = useQueryClient();
  const [drafts, setDrafts] = useState<Record<string, string>>({});

  const { data: settings } = useQuery({
    queryKey: ["system-settings"],
    queryFn: async () => (await api.get("/settings")).data,
  });

  useEffect(() => {
    if (settings) {
      const next: Record<string, string> = {};
      settings.forEach((s: any) => {
        next[s.key] = JSON.stringify(s.value, null, 2);
      });
      setDrafts(next);
    }
  }, [settings]);

  const saveSetting = async (key: string) => {
    try {
      const parsed = JSON.parse(drafts[key]);
      await api.put(`/settings/${key}`, { value: parsed });
      toast({ title: `Updated setting '${key}'`, variant: "success" });
      qc.invalidateQueries({ queryKey: ["system-settings"] });
    } catch (err) {
      toast({ title: "Invalid JSON or save failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <PageHeader
        title="System Settings & Risk Policy"
        subtitle="Configure risk score thresholds, category caps, SLA deadlines, and governance controls"
      />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {(settings || []).map((s: any) => (
          <Card key={s.key}>
            <CardHeader>
              <CardTitle className="text-sm font-mono">{s.key}</CardTitle>
              <p className="text-xs text-muted-foreground">{s.description}</p>
            </CardHeader>
            <CardContent className="space-y-3">
              <Label>Configuration JSON</Label>
              <Textarea
                className="font-mono text-xs min-h-[120px]"
                value={drafts[s.key] || ""}
                onChange={(e) => setDrafts({ ...drafts, [s.key]: e.target.value })}
              />
              <Button size="sm" onClick={() => saveSetting(s.key)}>
                <Save className="w-3.5 h-3.5" /> Save {s.key}
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
};

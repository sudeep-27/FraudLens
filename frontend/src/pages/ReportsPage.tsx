import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileDown, Printer } from "lucide-react";
import { Button, Card, CardContent, CardHeader, CardTitle, Input, Label, PageHeader } from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api, API_BASE_URL, tokenStorage } from "@/services/api";

export const ReportsPage: React.FC = () => {
  const { toast } = useToast();
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const { data: reportTypes } = useQuery({
    queryKey: ["report-types"],
    queryFn: async () => (await api.get("/reports/types")).data,
  });

  const downloadReport = async (reportType: string, format: string) => {
    try {
      const params = new URLSearchParams({ report_type: reportType, format });
      if (dateFrom) params.set("date_from", new Date(dateFrom).toISOString());
      if (dateTo) params.set("date_to", new Date(dateTo).toISOString());
      const res = await fetch(`${API_BASE_URL}/reports/generate?${params.toString()}`, {
        headers: { Authorization: `Bearer ${tokenStorage.getAccess()}` },
      });
      if (!res.ok) throw new Error("Failed to generate report");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fraudlens_${reportType}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
      toast({ title: `Downloaded ${reportType}.${format}`, variant: "success" });
    } catch {
      toast({ title: "Report generation failed", variant: "error" });
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports & Document Generation"
        subtitle="Generate audit-logged PDF (ReportLab), Excel (openpyxl), and formula-safe CSV reports from live database queries"
        actions={<Button variant="outline" size="sm" onClick={() => window.print()}><Printer className="w-4 h-4" /> Print Layout</Button>}
      />

      <Card className="no-print">
        <CardContent className="p-4 flex flex-wrap gap-4">
          <div>
            <Label>Date From (Optional)</Label>
            <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </div>
          <div>
            <Label>Date To (Optional)</Label>
            <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </div>
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {(reportTypes || []).map((rt: any) => (
          <Card key={rt.id}>
            <CardHeader><CardTitle className="text-sm">{rt.name}</CardTitle></CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              {rt.formats.map((fmt: string) => (
                <Button key={fmt} size="sm" variant="outline" onClick={() => downloadReport(rt.id, fmt)}>
                  <FileDown className="w-3.5 h-3.5" /> {fmt.toUpperCase()}
                </Button>
              ))}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
};

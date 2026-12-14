import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSpreadsheet, Upload } from "lucide-react";
import {
  Button, Card, CardContent, CardHeader, CardTitle, Input, Label, PageHeader, Select, StatusBadge,
} from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api, API_BASE_URL, getApiErrorMessage, tokenStorage } from "@/services/api";
import { formatDateTime } from "@/utils/format";

export const DatasetImportPage: React.FC = () => {
  const { toast } = useToast();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [importType, setImportType] = useState("transactions");
  const [preview, setPreview] = useState<any | null>(null);
  const [result, setResult] = useState<any | null>(null);
  const [uploading, setUploading] = useState(false);

  const { data: history } = useQuery({
    queryKey: ["import-batches"],
    queryFn: async () => (await api.get("/imports")).data,
  });

  const downloadTemplate = async (type: string) => {
    const res = await fetch(`${API_BASE_URL}/imports/template?import_type=${type}`, {
      headers: { Authorization: `Bearer ${tokenStorage.getAccess()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `fraudlens_${type}_template.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const downloadErrorReport = async (batchId: string) => {
    const res = await fetch(`${API_BASE_URL}/imports/${batchId}/errors/csv`, {
      headers: { Authorization: `Bearer ${tokenStorage.getAccess()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `import_errors_${batchId.slice(0, 8)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleFileChange = async (f: File | null) => {
    setFile(f);
    setResult(null);
    if (!f) {
      setPreview(null);
      return;
    }
    try {
      const fd = new FormData();
      fd.append("file", f);
      const res = await api.post("/imports/preview", fd);
      setPreview(res.data);
    } catch (err) {
      toast({ title: "Preview failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  const runImport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("import_type", importType);
      fd.append("run_fraud_evaluation", "true");
      const res = await api.post("/imports/upload", fd);
      setResult(res.data);
      toast({
        title: "CSV import completed",
        description: `Imported ${res.data.imported_rows} rows, ${res.data.flagged_rows} flagged, ${res.data.error_rows} errors.`,
        variant: "success",
      });
      qc.invalidateQueries({ queryKey: ["import-batches"] });
    } catch (err) {
      toast({ title: "Import failed", description: getApiErrorMessage(err), variant: "error" });
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="CSV Dataset Import & Batch Fraud Evaluation"
        subtitle="Imported transactions are stored as historical monitoring records without silently mutating live account balances"
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => downloadTemplate("transactions")}>
              <Download className="w-4 h-4" /> Transactions Template
            </Button>
            <Button variant="outline" size="sm" onClick={() => downloadTemplate("opening_balances")}>
              <Download className="w-4 h-4" /> Opening Balances Template
            </Button>
          </>
        }
      />

      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><FileSpreadsheet className="w-4 h-4" /> Upload & Validate CSV</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={runImport} className="flex flex-wrap gap-4 items-end">
            <div>
              <Label>Import Workflow</Label>
              <Select value={importType} onChange={(e) => setImportType(e.target.value)} className="w-56">
                <option value="transactions">Historical Transactions</option>
                <option value="opening_balances">Opening Balances (Controlled)</option>
              </Select>
            </div>
            <div>
              <Label>CSV File</Label>
              <Input type="file" accept=".csv" onChange={(e) => handleFileChange(e.target.files?.[0] || null)} required />
            </div>
            <Button type="submit" disabled={!file || uploading}>
              <Upload className="w-4 h-4" /> {uploading ? "Processing Batch..." : "Run Import"}
            </Button>
          </form>

          {preview && (
            <div className="text-xs border rounded p-3 bg-muted/30 overflow-x-auto">
              <div className="font-semibold mb-2">Preview ({preview.columns.join(", ")})</div>
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b">{preview.columns.map((c: string) => <th key={c} className="p-1.5">{c}</th>)}</tr>
                </thead>
                <tbody>
                  {preview.preview_rows.slice(0, 5).map((r: any, idx: number) => (
                    <tr key={idx} className="border-b">{preview.columns.map((c: string) => <td key={c} className="p-1.5">{r[c]}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {result && (
            <div className="p-3 rounded border border-blue-400 bg-blue-50/40 dark:bg-blue-950/20 text-xs flex flex-wrap gap-6">
              <span>Total: <strong>{result.total_rows}</strong></span>
              <span>Imported: <strong>{result.imported_rows}</strong></span>
              <span>Duplicates: <strong>{result.duplicate_rows}</strong></span>
              <span>Errors: <strong>{result.error_rows}</strong></span>
              <span>Flagged: <strong>{result.flagged_rows}</strong></span>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>Import Batch History</CardTitle></CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                <th className="p-3">File</th>
                <th className="p-3">Type</th>
                <th className="p-3">Total</th>
                <th className="p-3">Imported</th>
                <th className="p-3">Duplicates</th>
                <th className="p-3">Errors</th>
                <th className="p-3">Flagged</th>
                <th className="p-3">Date</th>
                <th className="p-3 text-right">Error Report</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {(history || []).map((b: any) => (
                <tr key={b.id}>
                  <td className="p-3 font-medium">{b.file_name}</td>
                  <td className="p-3"><StatusBadge status={b.import_type} /></td>
                  <td className="p-3">{b.total_rows}</td>
                  <td className="p-3">{b.imported_rows}</td>
                  <td className="p-3">{b.duplicate_rows}</td>
                  <td className="p-3 text-red-600 font-semibold">{b.error_rows}</td>
                  <td className="p-3">{b.flagged_rows}</td>
                  <td className="p-3 text-muted-foreground">{formatDateTime(b.created_at)}</td>
                  <td className="p-3 text-right">
                    {b.error_rows > 0 && (
                      <Button size="sm" variant="outline" onClick={() => downloadErrorReport(b.id)}>
                        <Download className="w-3.5 h-3.5" /> Errors CSV
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
};

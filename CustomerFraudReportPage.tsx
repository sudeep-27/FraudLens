import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Send } from "lucide-react";
import {
  Button, Card, CardContent, CardHeader, CardTitle, Input, Label, PageHeader, Select, StatusBadge, Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

export const CustomerFraudReportPage: React.FC = () => {
  const [params] = useSearchParams();
  const { toast } = useToast();
  const qc = useQueryClient();

  const [transactionId, setTransactionId] = useState(params.get("txn") || "");
  const [category, setCategory] = useState("unauthorised_transaction");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);

  const { data: txns } = useQuery({
    queryKey: ["my-txns-for-report"],
    queryFn: async () => (await api.get("/transactions", { params: { page_size: 50 } })).data.items,
  });

  const { data: reports } = useQuery({
    queryKey: ["my-fraud-reports"],
    queryFn: async () => (await api.get("/customer-reports")).data,
  });

  useEffect(() => {
    if (!transactionId && txns && txns.length > 0) {
      setTransactionId(txns[0].id);
    }
  }, [txns, transactionId]);

  const submitReport = async (e: React.FormEvent) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("transaction_id", transactionId);
    fd.append("category", category);
    fd.append("description", description);
    if (file) fd.append("evidence", file);
    try {
      const res = await api.post("/customer-reports", fd);
      toast({
        title: `Report ${res.data.reference_number} submitted`,
        description: `Case ${res.data.case_number} automatically opened for analyst review.`,
        variant: "success",
      });
      setDescription("");
      setFile(null);
      qc.invalidateQueries({ queryKey: ["my-fraud-reports"] });
    } catch (err) {
      toast({ title: "Submission failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Report Suspicious or Unauthorised Transaction"
        subtitle="Submitted reports automatically open an investigation case and notify fraud analysts"
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><AlertTriangle className="w-4 h-4 text-red-600" /> Submit Complaint</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={submitReport} className="space-y-4">
              <div>
                <Label>Select Transaction</Label>
                <Select required value={transactionId} onChange={(e) => setTransactionId(e.target.value)}>
                  <option value="">Choose transaction...</option>
                  {(txns || []).map((t: any) => (
                    <option key={t.id} value={t.id}>
                      {t.transaction_ref} — {formatCurrency(t.amount, t.currency)} ({formatLabel(t.transaction_type)})
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <Label>Complaint Category</Label>
                <Select value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="unauthorised_transaction">Unauthorised Transaction</option>
                  <option value="account_takeover">Suspected Account Takeover</option>
                  <option value="merchant_dispute">Merchant Dispute / Non-delivery</option>
                  <option value="duplicate_charge">Duplicate Charge</option>
                  <option value="phishing_scam">Phishing / Social Engineering</option>
                </Select>
              </div>
              <div>
                <Label>Description</Label>
                <Textarea required minLength={5} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Describe why this transaction is suspicious or unauthorised..." />
              </div>
              <div>
                <Label>Supporting Evidence (Optional PDF/Image/Text)</Label>
                <Input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
              </div>
              <Button type="submit" disabled={!transactionId}><Send className="w-4 h-4" /> Submit Fraud Report</Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>My Submitted Reports</CardTitle></CardHeader>
          <CardContent className="divide-y text-xs">
            {(reports || []).length === 0 ? (
              <div className="text-muted-foreground py-6 text-center">No fraud reports submitted yet.</div>
            ) : (
              (reports || []).map((r: any) => (
                <div key={r.id} className="py-3 space-y-1">
                  <div className="flex justify-between items-center">
                    <span className="font-mono font-semibold">{r.reference_number}</span>
                    <StatusBadge status={r.status} />
                  </div>
                  <div className="text-muted-foreground">
                    Txn: {r.transaction_ref} ({formatCurrency(r.transaction_amount)}) • {formatLabel(r.category)}
                  </div>
                  <p>{r.description}</p>
                  <div className="text-[11px] text-muted-foreground">
                    Linked Case: {r.case_number || "Pending"} • {formatDateTime(r.created_at)}
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

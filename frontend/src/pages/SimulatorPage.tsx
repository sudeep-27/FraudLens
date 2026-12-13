import React, { useState } from "react";
import { Cpu, RotateCcw } from "lucide-react";
import { Button, Card, CardContent, CardHeader, CardTitle, Input, Label, PageHeader } from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";

export const SimulatorPage: React.FC = () => {
  const { user } = useAuth();
  const { toast } = useToast();
  const [numCustomers, setNumCustomers] = useState(1);
  const [numTxns, setNumTxns] = useState(15);
  const [suspiciousPct, setSuspiciousPct] = useState(30);
  const [seed, setSeed] = useState(101);
  const [daysBack, setDaysBack] = useState(7);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<any | null>(null);
  const [confirmPhrase, setConfirmPhrase] = useState("");

  const runSim = async (e: React.FormEvent) => {
    e.preventDefault();
    setRunning(true);
    try {
      const res = await api.post("/simulation/generate", {
        num_customers: Number(numCustomers),
        num_transactions: Number(numTxns),
        suspicious_pct: Number(suspiciousPct),
        seed: Number(seed),
        days_back: Number(daysBack),
      });
      setResult(res.data);
      toast({
        title: `Generated ${res.data.generated_transactions} transactions`,
        description: `${res.data.flagged_transactions} flagged by the fraud detection engine.`,
        variant: "success",
      });
    } catch (err) {
      toast({ title: "Simulation failed", description: getApiErrorMessage(err), variant: "error" });
    } finally {
      setRunning(false);
    }
  };

  const resetDev = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/simulation/reset", { confirm_phrase: confirmPhrase });
      toast({ title: "Development transaction data reset", variant: "success" });
      setConfirmPhrase("");
      setResult(null);
    } catch (err) {
      toast({ title: "Reset failed", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <PageHeader
        title="Synthetic Transaction Generator"
        subtitle="Generate reproducible synthetic workloads passed through the real 18-rule fraud detection pipeline"
      />

      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><Cpu className="w-4 h-4" /> Simulation Parameters</CardTitle></CardHeader>
        <CardContent>
          <form onSubmit={runSim} className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div><Label>New Synthetic Customers</Label><Input type="number" min={0} max={20} value={numCustomers} onChange={(e) => setNumCustomers(Number(e.target.value))} /></div>
            <div><Label>Transactions to Generate</Label><Input type="number" min={1} max={200} value={numTxns} onChange={(e) => setNumTxns(Number(e.target.value))} /></div>
            <div><Label>Suspicious Scenario %</Label><Input type="number" min={0} max={100} value={suspiciousPct} onChange={(e) => setSuspiciousPct(Number(e.target.value))} /></div>
            <div><Label>Random Seed</Label><Input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></div>
            <div><Label>Days Window</Label><Input type="number" min={1} max={90} value={daysBack} onChange={(e) => setDaysBack(Number(e.target.value))} /></div>
            <div className="flex items-end"><Button type="submit" disabled={running} className="w-full">{running ? "Generating..." : "Run Generator"}</Button></div>
          </form>

          {result && (
            <div className="mt-5 p-4 rounded border bg-muted/30 text-xs grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div><span className="text-muted-foreground">Customers Created:</span> <strong className="block text-base">{result.created_customers}</strong></div>
              <div><span className="text-muted-foreground">Transactions:</span> <strong className="block text-base">{result.generated_transactions}</strong></div>
              <div><span className="text-muted-foreground">Flagged:</span> <strong className="block text-base">{result.flagged_transactions}</strong></div>
              <div><span className="text-muted-foreground">Breakdown:</span> <span className="block font-mono">L:{result.risk_breakdown.low} M:{result.risk_breakdown.medium} H:{result.risk_breakdown.high} C:{result.risk_breakdown.critical}</span></div>
            </div>
          )}
        </CardContent>
      </Card>

      {user?.role === "admin" && (
        <Card className="border-red-300 dark:border-red-900">
          <CardHeader><CardTitle className="text-red-600 flex items-center gap-2"><RotateCcw className="w-4 h-4" /> Development Database Reset</CardTitle></CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground mb-3">
              Clears simulated transactions, alerts, and investigation cases while preserving user accounts and rule configurations. Type <code>RESET FRAUDLENS DEV</code> to confirm.
            </p>
            <form onSubmit={resetDev} className="flex gap-2">
              <Input placeholder="RESET FRAUDLENS DEV" value={confirmPhrase} onChange={(e) => setConfirmPhrase(e.target.value)} className="max-w-xs" required />
              <Button type="submit" variant="danger">Reset Transactions</Button>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
};

import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, Pause, Play, Radio } from "lucide-react";
import {
  Button, Card, CardContent, PageHeader, RiskBadge, Select, StatusBadge,
} from "@/components/ui/primitives";
import { api, API_BASE_URL, tokenStorage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { formatCurrency, formatDateTime, formatLabel } from "@/utils/format";

interface LiveEvent {
  transaction_id: string;
  transaction_ref: string;
  amount: string;
  currency: string;
  transaction_type: string;
  status: string;
  risk_score: number;
  risk_level: string;
  location_city: string;
  alert_id?: string | null;
  alert_code?: string | null;
  timestamp: string;
}

export const LiveMonitorPage: React.FC = () => {
  const { toast } = useToast();
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [paused, setPaused] = useState(false);
  const [connStatus, setConnStatus] = useState<"connecting" | "connected" | "reconnecting">("connecting");
  const [riskFilter, setRiskFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const pausedRef = useRef(paused);
  pausedRef.current = paused;

  useEffect(() => {
    // Load initial latest transactions from DB
    api.get("/transactions", { params: { page_size: 15, sort_by: "transaction_timestamp", sort_dir: "desc" } }).then((res) => {
      const initial: LiveEvent[] = (res.data.items || []).map((t: any) => ({
        transaction_id: t.id,
        transaction_ref: t.transaction_ref,
        amount: t.amount,
        currency: t.currency,
        transaction_type: t.transaction_type,
        status: t.status,
        risk_score: t.risk_score,
        risk_level: t.risk_level,
        location_city: t.location_city,
        timestamp: t.transaction_timestamp,
      }));
      setEvents(initial);
    });
  }, []);

  useEffect(() => {
    let es: EventSource | null = null;
    let retryTimer: number | null = null;
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      const token = tokenStorage.getAccess();
      if (!token) return;
      setConnStatus("connecting");
      es = new EventSource(`${API_BASE_URL}/transactions/stream/sse?token=${encodeURIComponent(token)}`);
      es.addEventListener("connected", () => setConnStatus("connected"));
      es.addEventListener("transaction", (ev) => {
        if (pausedRef.current) return;
        try {
          const parsed: LiveEvent = JSON.parse(ev.data);
          setEvents((prev) => [parsed, ...prev.filter((x) => x.transaction_id !== parsed.transaction_id)].slice(0, 60));
        } catch {
          // ignore
        }
      });
      es.onerror = () => {
        es?.close();
        if (!unmounted) {
          setConnStatus("reconnecting");
          retryTimer = window.setTimeout(connect, 3000);
        }
      };
    };

    connect();
    return () => {
      unmounted = true;
      es?.close();
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, []);

  const triggerBackendSample = async () => {
    try {
      await api.post("/simulation/generate", { num_customers: 0, num_transactions: 1, suspicious_pct: 50, seed: Date.now() % 10000, days_back: 1 });
      toast({ title: "Live backend transaction generated & evaluated", variant: "success" });
    } catch {
      toast({ title: "Unable to trigger live simulation", variant: "error" });
    }
  };

  const filtered = events.filter((e) => {
    if (riskFilter && e.risk_level !== riskFilter) return false;
    if (typeFilter && e.transaction_type !== typeFilter) return false;
    return true;
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Real-Time Transaction Monitor"
        subtitle="Live Server-Sent Events stream from the FraudLens backend evaluation pipeline"
        actions={
          <>
            <span className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full border bg-card">
              <Radio className={`w-3.5 h-3.5 ${connStatus === "connected" ? "text-emerald-600 animate-pulse" : "text-amber-500"}`} />
              {connStatus === "connected" ? "Stream Connected" : connStatus === "reconnecting" ? "Reconnecting..." : "Connecting..."}
            </span>
            <Button variant="outline" size="sm" onClick={() => setPaused(!paused)}>
              {paused ? <><Play className="w-4 h-4" /> Resume</> : <><Pause className="w-4 h-4" /> Pause</>}
            </Button>
            <Button size="sm" onClick={triggerBackendSample}>
              <Activity className="w-4 h-4" /> Simulate Live Event
            </Button>
          </>
        }
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3">
          <Select value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)} className="max-w-[180px]">
            <option value="">All Risk Levels</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </Select>
          <Select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} className="max-w-[200px]">
            <option value="">All Types</option>
            <option value="upi_payment">UPI Payment</option>
            <option value="bank_transfer">Bank Transfer</option>
            <option value="card_payment">Card Payment</option>
            <option value="merchant_payment">Merchant Payment</option>
            <option value="online_payment">Online Payment</option>
          </Select>
          {paused && <span className="text-xs text-amber-600 self-center font-medium">Visual feed paused</span>}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b bg-muted/40 text-left text-muted-foreground">
                <th className="p-3">Transaction Ref</th>
                <th className="p-3">Amount</th>
                <th className="p-3">Type</th>
                <th className="p-3">City</th>
                <th className="p-3">Risk Score</th>
                <th className="p-3">Status</th>
                <th className="p-3">Alert</th>
                <th className="p-3">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {filtered.map((ev) => (
                <tr key={ev.transaction_id} className={ev.risk_level === "critical" ? "bg-red-50/40 dark:bg-red-950/15" : ""}>
                  <td className="p-3 font-mono font-semibold">
                    <Link to={`/transactions/${ev.transaction_id}`} className="text-blue-600 hover:underline">{ev.transaction_ref}</Link>
                  </td>
                  <td className="p-3 font-semibold">{formatCurrency(ev.amount, ev.currency)}</td>
                  <td className="p-3">{formatLabel(ev.transaction_type)}</td>
                  <td className="p-3">{ev.location_city}</td>
                  <td className="p-3"><RiskBadge level={ev.risk_level} score={ev.risk_score} /></td>
                  <td className="p-3"><StatusBadge status={ev.status} /></td>
                  <td className="p-3">
                    {ev.alert_id ? (
                      <Link to={`/alerts/${ev.alert_id}`} className="text-red-600 font-mono hover:underline">{ev.alert_code}</Link>
                    ) : "—"}
                  </td>
                  <td className="p-3 text-muted-foreground">{formatDateTime(ev.timestamp)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
};

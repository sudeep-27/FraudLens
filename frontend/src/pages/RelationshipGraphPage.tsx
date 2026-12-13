import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Background, Controls, MiniMap, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Card, CardContent, Input, Label, PageHeader, Select } from "@/components/ui/primitives";
import { api } from "@/services/api";

const NODE_COLORS: Record<string, { bg: string; border: string }> = {
  account: { bg: "#dbeafe", border: "#2563eb" },
  transaction: { bg: "#fef3c7", border: "#d97706" },
  recipient: { bg: "#f1f5f9", border: "#475569" },
  merchant: { bg: "#ede9fe", border: "#7c3aed" },
  device: { bg: "#dcfce7", border: "#16a34a" },
  alert: { bg: "#fee2e2", border: "#dc2626" },
};

export const RelationshipGraphPage: React.FC = () => {
  const [params] = useSearchParams();
  const [selectedTxnId, setSelectedTxnId] = useState(params.get("txn") || "");
  const [minAmount, setMinAmount] = useState("");

  const { data: txnsData } = useQuery({
    queryKey: ["txns-for-graph"],
    queryFn: async () => (await api.get("/transactions", { params: { page_size: 40, sort_by: "risk_score", sort_dir: "desc" } })).data.items,
  });

  useEffect(() => {
    if (!selectedTxnId && txnsData && txnsData.length > 0) {
      setSelectedTxnId(txnsData[0].id);
    }
  }, [txnsData, selectedTxnId]);

  const { data: graphData } = useQuery({
    queryKey: ["txn-graph", selectedTxnId, minAmount],
    queryFn: async () =>
      (await api.get(`/transactions/${selectedTxnId}/graph`, { params: { min_amount: minAmount || undefined } })).data,
    enabled: !!selectedTxnId,
  });

  const nodesByType: Record<string, any[]> = {};
  (graphData?.nodes || []).forEach((n: any) => {
    nodesByType[n.type] = nodesByType[n.type] || [];
    nodesByType[n.type].push(n);
  });

  const columns = ["account", "device", "transaction", "recipient", "merchant", "alert"];
  const flowNodes: Node[] = [];
  columns.forEach((col, colIdx) => {
    const items = nodesByType[col] || [];
    items.forEach((n, rowIdx) => {
      const styleCfg = NODE_COLORS[n.type] || { bg: "#f8fafc", border: "#64748b" };
      const isFlaggedTxn = n.type === "transaction" && n.data?.risk_level && n.data.risk_level !== "low";
      flowNodes.push({
        id: n.id,
        position: { x: colIdx * 230, y: rowIdx * 95 + 30 },
        data: { label: `${n.type.toUpperCase()}: ${n.label}` },
        style: {
          background: isFlaggedTxn ? "#fee2e2" : styleCfg.bg,
          border: `2px solid ${isFlaggedTxn ? "#dc2626" : styleCfg.border}`,
          borderRadius: 8,
          fontSize: 11,
          padding: 8,
          width: 195,
          color: "#0f172a",
          fontWeight: n.data?.is_root ? 700 : 500,
        },
      });
    });
  });

  const flowEdges: Edge[] = (graphData?.edges || []).map((e: any) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    label: e.label,
    animated: e.label === "triggered_alert",
    style: { stroke: e.label === "triggered_alert" ? "#dc2626" : "#64748b" },
    labelStyle: { fontSize: 10 },
  }));

  return (
    <div className="space-y-5">
      <PageHeader
        title="Transaction Relationship Graph"
        subtitle="Dynamically explore links across customer accounts, shared devices, recipients, merchants, and fraud alerts"
      />

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-4 items-end">
          <div className="min-w-[280px] flex-1">
            <Label>Explore Transaction</Label>
            <Select value={selectedTxnId} onChange={(e) => setSelectedTxnId(e.target.value)}>
              {(txnsData || []).map((t: any) => (
                <option key={t.id} value={t.id}>
                  {t.transaction_ref} — {t.customer_name} (Score {t.risk_score}/100)
                </option>
              ))}
            </Select>
          </div>
          <div className="w-48">
            <Label>Min Amount Filter (INR)</Label>
            <Input type="number" placeholder="0" value={minAmount} onChange={(e) => setMinAmount(e.target.value)} />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0 h-[560px]">
          <ReactFlow nodes={flowNodes} edges={flowEdges} fitView>
            <Background />
            <Controls />
            <MiniMap />
          </ReactFlow>
        </CardContent>
      </Card>
    </div>
  );
};

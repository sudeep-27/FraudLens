import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowRight, CheckCircle2 } from "lucide-react";
import {
  Button, Card, CardContent, CardHeader, CardTitle, Input, Label, PageHeader, RiskBadge, Select, StatusBadge,
} from "@/components/ui/primitives";
import { useToast } from "@/hooks/useToast";
import { api, getApiErrorMessage } from "@/services/api";
import { formatCurrency } from "@/utils/format";

const schema = z.object({
  sender_account_id: z.string().min(1, "Select a sender account"),
  amount: z.coerce.number().positive("Amount must be greater than zero"),
  transaction_type: z.enum([
    "upi_payment", "bank_transfer", "card_payment", "atm_withdrawal", "merchant_payment", "deposit", "online_payment",
  ]),
  payment_method: z.string().min(1),
  recipient_account_number: z.string().optional(),
  recipient_name: z.string().optional(),
  merchant_category: z.string().min(1),
  location_city: z.string().min(2, "City is required"),
  location_country: z.string().min(2),
  device_identifier: z.string().optional(),
  description: z.string().optional(),
});

type FormValues = z.infer<typeof schema>;

export const CreateTransactionPage: React.FC = () => {
  const { toast } = useToast();
  const qc = useQueryClient();
  const [result, setResult] = useState<any | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState(() => `idem-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);

  const { data: accountsData } = useQuery({
    queryKey: ["accounts-for-txn"],
    queryFn: async () => (await api.get("/accounts", { params: { page_size: 100 } })).data.items,
  });

  const { data: merchants } = useQuery({
    queryKey: ["merchants-for-txn"],
    queryFn: async () => (await api.get("/merchants")).data,
  });

  const {
    register,
    handleSubmit,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      transaction_type: "upi_payment",
      payment_method: "upi",
      merchant_category: "retail",
      location_city: "Mumbai",
      location_country: "India",
      device_identifier: "DEV-ROHAN-IOS",
    },
  });

  useEffect(() => {
    if (accountsData && accountsData.length > 0) {
      setValue("sender_account_id", accountsData[0].id);
    }
  }, [accountsData, setValue]);

  const onSubmit = async (values: FormValues) => {
    try {
      const res = await api.post("/transactions", { ...values, idempotency_key: idempotencyKey });
      setResult(res.data);
      setIdempotencyKey(`idem-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
      toast({
        title: `Transaction ${res.data.transaction.transaction_ref} submitted`,
        description: `Status: ${res.data.transaction.status} | Risk Score: ${res.data.transaction.risk_score}/100`,
        variant: "success",
      });
      qc.invalidateQueries({ queryKey: ["transactions"] });
      qc.invalidateQueries({ queryKey: ["accounts"] });
      qc.invalidateQueries({ queryKey: ["dashboard-customer"] });
    } catch (err) {
      toast({ title: "Transaction rejected", description: getApiErrorMessage(err), variant: "error" });
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <PageHeader
        title="Submit Simulated Transaction"
        subtitle="Transactions undergo balance/limit validation, deterministic 18-rule fraud evaluation, and atomic ledger recording"
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Transaction Details</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit(onSubmit)} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="sm:col-span-2">
                <Label>Sender Account</Label>
                <Select {...register("sender_account_id")}>
                  <option value="">Select account...</option>
                  {(accountsData || []).map((a: any) => (
                    <option key={a.id} value={a.id}>
                      {a.account_number} — {a.customer_name} (Avail: {formatCurrency(a.available_balance, a.currency)})
                    </option>
                  ))}
                </Select>
                {errors.sender_account_id && <p className="text-xs text-red-600 mt-1">{errors.sender_account_id.message}</p>}
              </div>

              <div>
                <Label>Amount (INR)</Label>
                <Input type="number" step="0.01" placeholder="5000.00" {...register("amount")} />
                {errors.amount && <p className="text-xs text-red-600 mt-1">{errors.amount.message}</p>}
              </div>

              <div>
                <Label>Transaction Type</Label>
                <Select {...register("transaction_type")}>
                  <option value="upi_payment">UPI Payment</option>
                  <option value="bank_transfer">Bank Transfer</option>
                  <option value="card_payment">Card Payment</option>
                  <option value="merchant_payment">Merchant Payment</option>
                  <option value="online_payment">Online Payment</option>
                  <option value="atm_withdrawal">ATM Withdrawal</option>
                  <option value="deposit">Deposit</option>
                </Select>
              </div>

              <div>
                <Label>Payment Method</Label>
                <Select {...register("payment_method")}>
                  <option value="upi">UPI</option>
                  <option value="netbanking">NetBanking / NEFT</option>
                  <option value="card">Debit / Credit Card</option>
                  <option value="atm">ATM</option>
                  <option value="wallet">Wallet</option>
                </Select>
              </div>

              <div>
                <Label>Merchant Category</Label>
                <Select {...register("merchant_category")}>
                  <option value="retail">Retail</option>
                  <option value="groceries">Groceries</option>
                  <option value="utilities">Utilities</option>
                  <option value="travel">Travel</option>
                  <option value="general">General</option>
                  <option value="crypto_exchange">Crypto Exchange (High Risk)</option>
                  <option value="gambling">Gambling (High Risk)</option>
                  <option value="wire_remittance">Wire Remittance (High Risk)</option>
                </Select>
              </div>

              <div>
                <Label>Recipient Account / Merchant Code</Label>
                <Input placeholder="EXT-10001 or MCH-00001" {...register("recipient_account_number")} />
              </div>

              <div>
                <Label>Recipient Name</Label>
                <Input placeholder="Merchant or Beneficiary Name" {...register("recipient_name")} />
              </div>

              <div>
                <Label>City</Label>
                <Input placeholder="Mumbai" {...register("location_city")} />
              </div>

              <div>
                <Label>Country</Label>
                <Input placeholder="India" {...register("location_country")} />
              </div>

              <div>
                <Label>Device Identifier</Label>
                <Input placeholder="DEV-ROHAN-IOS" {...register("device_identifier")} />
              </div>

              <div>
                <Label>Description</Label>
                <Input placeholder="Payment purpose..." {...register("description")} />
              </div>

              <div className="sm:col-span-2 pt-2">
                <Button type="submit" disabled={isSubmitting} className="w-full sm:w-auto">
                  {isSubmitting ? "Evaluating & Processing..." : "Submit Transaction"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader><CardTitle>Quick Merchant Presets</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-xs">
              {(merchants || []).slice(0, 5).map((m: any) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => {
                    setValue("recipient_account_number", m.merchant_code);
                    setValue("recipient_name", m.name);
                    setValue("merchant_category", m.category);
                    if (m.city) setValue("location_city", m.city);
                  }}
                  className="w-full text-left p-2 rounded border hover:bg-accent flex justify-between items-center"
                >
                  <div>
                    <div className="font-semibold">{m.name}</div>
                    <div className="text-muted-foreground">{m.category} • {m.city}</div>
                  </div>
                  <RiskBadge level={m.risk_level} />
                </button>
              ))}
            </CardContent>
          </Card>

          {result && (
            <Card className="border-blue-500">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <CheckCircle2 className="w-4 h-4 text-blue-600" /> Evaluation Outcome
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="font-mono font-bold text-sm">{result.transaction.transaction_ref}</div>
                <div className="flex items-center gap-2">
                  <RiskBadge level={result.transaction.risk_level} score={result.transaction.risk_score} />
                  <StatusBadge status={result.transaction.status} />
                </div>
                {result.alert_code && (
                  <div className="text-amber-700 dark:text-amber-300 font-medium">
                    Alert Created: {result.alert_code}
                  </div>
                )}
                <Link to={`/transactions/${result.transaction.id}`} className="inline-flex items-center gap-1 text-blue-600 hover:underline pt-1">
                  Inspect Full Explanation <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
};

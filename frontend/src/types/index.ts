export type UserRole = "admin" | "fraud_analyst" | "fraud_manager" | "customer";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  permissions: string[];
  phone?: string | null;
  department?: string | null;
  is_active: boolean;
  customer_id?: string | null;
  customer_code?: string | null;
  city?: string | null;
  country?: string | null;
  last_login_at?: string | null;
}

export interface PaginatedResponse<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
}

export interface TransactionItem {
  id: string;
  transaction_ref: string;
  customer_id: string;
  customer_name?: string | null;
  sender_account_id: string;
  sender_account_number?: string | null;
  recipient_account_number?: string | null;
  recipient_name?: string | null;
  amount: string;
  currency: string;
  transaction_type: string;
  payment_method: string;
  merchant_category: string;
  transaction_timestamp: string;
  location_city: string;
  location_country: string;
  device_identifier?: string | null;
  ip_address?: string | null;
  status: string;
  risk_score: number;
  risk_level: "low" | "medium" | "high" | "critical";
  triggered_rules_summary: Array<{
    rule_code: string;
    rule_name: string;
    contribution: number;
    severity: string;
  }>;
  description?: string | null;
  failure_reason?: string | null;
}

export interface FraudAlertItem {
  id: string;
  alert_code: string;
  transaction_id: string;
  transaction_ref?: string | null;
  transaction_amount?: string | null;
  transaction_currency?: string;
  transaction_status?: string | null;
  customer_id: string;
  customer_name?: string | null;
  alert_category: string;
  risk_score: number;
  severity: "low" | "medium" | "high" | "critical";
  triggered_rules: Array<{ rule_code: string; rule_name: string; contribution: number; severity: string }>;
  assigned_analyst_id?: string | null;
  assigned_analyst_name?: string | null;
  deadline_at: string;
  is_overdue: boolean;
  status: string;
  created_at: string;
}

export interface InvestigationCaseItem {
  id: string;
  case_number: string;
  title: string;
  description?: string | null;
  customer_id: string;
  customer_name?: string | null;
  assigned_analyst_id?: string | null;
  assigned_analyst_name?: string | null;
  assigned_manager_id?: string | null;
  assigned_manager_name?: string | null;
  priority: "low" | "medium" | "high" | "critical";
  status: string;
  findings?: string | null;
  recommended_action?: string | null;
  resolution_summary?: string | null;
  deadline_at: string;
  is_overdue: boolean;
  created_at: string;
  updated_at: string;
}

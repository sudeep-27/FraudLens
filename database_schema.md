# FraudLens Database Schema & ER Diagram

All monetary values are stored in integer minor units (`*_minor`, `BigInteger`) alongside ISO currency codes to eliminate floating-point rounding drift. Foreign keys are enforced (`PRAGMA foreign_keys=ON`), and schema definitions use SQLAlchemy 2 standard types compatible with both SQLite and PostgreSQL.

## Entity Relationship Diagram

```mermaid
erDiagram
    ROLES ||--o{ USERS : assigns
    ROLES ||--o{ ROLE_PERMISSIONS : has
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : granted_via
    USERS ||--o| CUSTOMERS : owns_profile
    USERS ||--o{ REFRESH_TOKENS : holds
    USERS ||--o{ PASSWORD_RESET_TOKENS : requests
    CUSTOMERS ||--o{ ACCOUNTS : owns
    CUSTOMERS ||--o{ DEVICES : registers
    CUSTOMERS ||--o{ TRUSTED_LOCATIONS : has
    ACCOUNTS ||--o{ TRANSACTIONS : initiates
    ACCOUNTS ||--o{ LEDGER_ENTRIES : records
    TRANSACTIONS ||--o{ LEDGER_ENTRIES : generates
    TRANSACTIONS ||--o{ RISK_ASSESSMENTS : evaluated_by
    RISK_ASSESSMENTS ||--o{ RULE_EVALUATIONS : contains
    FRAUD_RULES ||--o{ FRAUD_RULE_VERSIONS : versioned_in
    FRAUD_RULES ||--o{ RULE_EVALUATIONS : produces
    TRANSACTIONS ||--o| FRAUD_ALERTS : triggers
    FRAUD_ALERTS ||--o{ ALERT_ASSIGNMENTS : assigned_via
    INVESTIGATION_CASES ||--o{ CASE_TRANSACTIONS : links
    INVESTIGATION_CASES ||--o{ CASE_ALERTS : links
    INVESTIGATION_CASES ||--o{ CASE_NOTES : contains
    INVESTIGATION_CASES ||--o{ CASE_TASKS : tracks
    INVESTIGATION_CASES ||--o{ CASE_EVIDENCE : stores
    INVESTIGATION_CASES ||--o{ APPROVAL_REQUESTS : requires
    WATCHLISTS ||--o{ WATCHLIST_ENTRIES : contains
```

## Core Table Groups

- **Identity & RBAC**: `roles`, `permissions`, `role_permissions`, `users`, `refresh_tokens`, `password_reset_tokens`, `auth_activities`
- **Banking Domain**: `customers`, `accounts`, `merchants`, `devices`, `trusted_locations`
- **Transactions & Ledger**: `transactions`, `ledger_entries` (immutable debits, credits, holds, releases, reversals)
- **Fraud Detection & Scoring**: `fraud_rules`, `fraud_rule_versions`, `risk_assessments`, `rule_evaluations`, `watchlists`, `watchlist_entries`
- **Alerts & Investigations**: `fraud_alerts`, `alert_assignments`, `alert_history`, `investigation_cases`, `case_transactions`, `case_alerts`, `case_notes`, `case_tasks`, `case_evidence`, `case_status_history`, `approval_requests`, `customer_fraud_reports`, `customer_confirmations`
- **Operations & Governance**: `notifications`, `notification_preferences`, `import_batches`, `import_errors`, `evaluation_runs`, `audit_logs`, `system_settings`

# FraudLens Architecture & Workflow Diagrams

## 1. System Architecture Diagram

```mermaid
flowchart LR
    UI["React + TypeScript SPA (localhost:5173)"] -->|REST JSON + JWT| API["FastAPI Backend (localhost:8000/api/v1)"]
    UI -->|SSE / WebSocket| RT["Realtime Monitor Hub"]
    API --> AUTH["Auth & RBAC Layer (Argon2 + PyJWT)"]
    API --> TXN["Transaction & Ledger Service"]
    TXN --> STAT["Statistical Baseline Engine (NumPy/Pandas)"]
    TXN --> RULES["18-Rule Fraud Engine + Risk Scorer"]
    RULES --> ALERTS["Alert & Investigation Workflow"]
    ALERTS --> APPROVE["Manager Approval Gate"]
    API --> REPORTS["ReportLab PDF / openpyxl / Safe CSV"]
    API --> DB[("SQLite WAL DB (PostgreSQL-ready)")]
    TXN --> RT
```

## 2. Use Case Diagram

```mermaid
flowchart TD
    CUST["Customer"] --> UC1["Register & Open Synthetic Account"]
    CUST --> UC2["Submit Simulated Transaction"]
    CUST --> UC3["Confirm Flagged Transaction / Report Fraud"]
    ANALYST["Fraud Analyst"] --> UC4["Triage Alerts & Open Cases"]
    ANALYST --> UC5["Inspect Evidence & Relationship Graph"]
    ANALYST --> UC6["Submit Recommendation for Approval"]
    MANAGER["Fraud Manager"] --> UC7["Assign Alerts & Monitor SLAs"]
    MANAGER --> UC8["Approve / Reject Restrictions & Reversals"]
    ADMIN["Administrator"] --> UC9["Manage Users, Roles & Watchlists"]
    ADMIN --> UC10["Configure 18 Fraud Rules & Thresholds"]
    ADMIN --> UC11["Run Simulator, CSV Import & Evaluations"]
```

## 3. Data Flow Diagram

```mermaid
flowchart LR
    C["Customer / Simulator / CSV Import"] -->|Transaction Request| V["Validation & Idempotency Check"]
    V -->|Account & History Query| DB[("SQLite Database")]
    V --> S["Statistical Baseline Calculator"]
    S --> E["18-Rule Fraud Detector"]
    E -->|Score 0-100 + Evidence| P["Policy Decision Engine"]
    P -->|Atomic Debit/Credit/Hold| L[("Immutable Ledger")]
    P -->|Score >= 30| A["Alert & Notification Generator"]
    P -->|Audit Event| AU[("Audit Logs")]
    P -->|SSE Event| M["Live Monitoring Dashboard"]
```

## 4. Transaction Processing Flowchart

```mermaid
flowchart TD
    START(["Receive Transaction"]) --> IDEM{"Idempotency Key Exists?"}
    IDEM -->|Yes| REPLAY(["Return Existing Transaction"])
    IDEM -->|No| PRE["Check Account Status, Balance & Limits"]
    PRE --> EVAL["Compute Statistical Baseline & Evaluate 18 Rules"]
    EVAL --> VALID{"Pre-checks Passed?"}
    VALID -->|No| FAIL["Mark Failed or Blocked + Create Alert if Flagged"]
    VALID -->|Yes| SCORE{"Risk Level?"}
    SCORE -->|Low 0-29| COMP["Status: Completed + Atomic Debit/Credit"]
    SCORE -->|Medium 30-59| MED["Status: Completed + Monitoring Alert"]
    SCORE -->|High 60-79| HIGH["Status: Under Review + Fraud Alert"]
    SCORE -->|Critical 80-100| CRIT["Status: On Hold + Ledger Hold + Urgent Alert"]
    COMP --> END(["Emit SSE + Audit Log"])
    MED --> END
    HIGH --> END
    CRIT --> END
```

## 5. Fraud Detection Flowchart

```mermaid
flowchart TD
    TXN(["Transaction + Customer History"]) --> HIST{"History >= min_history?"}
    HIST -->|Yes| STATS["Compute Mean, Median, Std, Z-Score, IQR, Rolling Avg"]
    HIST -->|No| SPARSE["Flag Limited History (Do Not Penalize New Customer)"]
    STATS --> GEO["Compute Haversine Distance & Speed"]
    SPARSE --> GEO
    GEO --> RULES["Evaluate Enabled Rules & Active Watchlists"]
    RULES --> CAPS["Apply Category Caps & Sum Score (0-100)"]
    CAPS --> EXP["Populate Deterministic Explanation Template + Evidence"]
    EXP --> PERSIST[("Persist RiskAssessment & RuleEvaluations")]
```

## 6. Investigation & Human Approval Workflow

```mermaid
stateDiagram-v2
    [*] --> Open
    Open --> Investigating: Analyst claims or opens case
    Investigating --> AwaitingInformation: Request customer confirmation
    AwaitingInformation --> Investigating: Customer confirms or disputes
    Investigating --> LegitimateTransaction: Analyst marks false positive
    Investigating --> AwaitingApproval: Analyst recommends block / reversal / freeze
    AwaitingApproval --> ConfirmedFraud: Manager approves (executes atomically)
    AwaitingApproval --> Investigating: Manager rejects with comments
    ConfirmedFraud --> Closed: Manager closes case
    LegitimateTransaction --> Closed
    Closed --> Reopened: Manager reopens with reason
```

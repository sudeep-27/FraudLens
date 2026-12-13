# FraudLens — Explainable Transaction Fraud Detection and Investigation System

**FraudLens** is a locally hosted, full-stack financial transaction monitoring, deterministic rule-based fraud detection, statistical risk assessment, and investigation case management platform.

> **Important Scope & Design Guarantee**: FraudLens operates **100% locally** on synthetic financial data without any AI/LLM/ML integrations, paid APIs, or live banking connections. All fraud detection, risk scoring (0–100), and human-readable explanations are computed deterministically using configurable rules, statistical baselines, and auditable thresholds.

---

## 1. Problem Statement & Objectives

Financial institutions need transparent, auditable systems to detect anomalous transactions and resolve alerts quickly without opaque black-box scoring. FraudLens solves this by:

1. **Deterministic Explainable Detection**: Evaluates every transaction against 18 configurable fraud rules and non-AI statistical baselines (Mean, Median, Standard Deviation, Z-score, IQR, Rolling Averages, Haversine travel speed).
2. **End-to-End Case Management**: Routes flagged transactions into SLA-tracked alerts, investigation workspaces, customer confirmation loops, and manager-approved human governance workflows.
3. **Decimal-Safe Ledger & Audit Integrity**: Uses integer minor units (`amount_minor`) with an immutable `ledger_entries` table and an append-only `audit_logs` trail.
4. **Role-Based Access Control (RBAC)**: Enforces strict backend separation across **Administrator**, **Fraud Analyst**, **Fraud Manager**, and **Customer** roles.

---

## 2. Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, Radix/shadcn-style UI, React Router, TanStack Query, React Hook Form, Zod, Recharts, `@xyflow/react` (React Flow), Lucide Icons |
| **Backend** | Python 3.13, FastAPI, SQLAlchemy 2, Pydantic v2, Alembic, Uvicorn, Pandas, NumPy, ReportLab (PDF), openpyxl (Excel) |
| **Database** | SQLite with `PRAGMA foreign_keys=ON` & WAL mode (PostgreSQL-compatible schema) |
| **Security** | Argon2id password hashing, JWT access tokens, rotating refresh tokens, HttpOnly cookie + CSRF support, account lockout, auth rate limiting, input sanitization, CSV formula-injection protection |
| **Testing** | Pytest (backend), Vitest + React Testing Library (frontend), Playwright (end-to-end) |

---

## 3. Project Structure

```text
FraudLens/
├── frontend/                  # React + TypeScript + Vite SPA (36 pages)
├── backend/                   # FastAPI modular backend
│   ├── app/
│   │   ├── core/              # Config, SQLAlchemy DB, security, middleware, bootstrap
│   │   ├── auth/              # Login, register, refresh rotation, password reset
│   │   ├── users/             # Staff & role administration
│   │   ├── customers/         # Customer profiles, devices, trusted locations
│   │   ├── accounts/          # Simulated bank accounts & ledger queries
│   │   ├── transactions/      # Atomic processing, SSE/WS stream, relationship graph
│   │   ├── fraud_detection/   # 18-rule deterministic engine & rule config API
│   │   ├── risk_engine/       # Statistical analysis (Z-score, IQR, Haversine)
│   │   ├── alerts/            # SLA queues, auto/bulk assignment, status workflow
│   │   ├── investigations/    # Cases, notes, tasks, evidence upload, recommendations
│   │   ├── approvals/         # Human manager approval workflow
│   │   ├── customer_reports/  # Customer fraud reporting & confirmations
│   │   ├── watchlists/        # Blacklist/watchlist management
│   │   ├── imports/           # CSV dataset import & error reports
│   │   ├── simulation/        # Configurable synthetic transaction generator
│   │   ├── evaluations/       # Confusion matrix & precision/recall/F1 evaluation
│   │   ├── analytics/         # Role dashboards & 12 analytics endpoints
│   │   ├── reports/           # ReportLab PDF, openpyxl Excel, safe CSV exports
│   │   ├── notifications/     # In-app notifications & preferences
│   │   ├── audit/             # Correlation-ID audit logging
│   │   └── models/            # Normalized SQLAlchemy 2 relational models
│   ├── alembic/               # Database migrations
│   ├── tests/                 # Backend pytest suite
│   └── scripts/seed.py        # Idempotent synthetic data & dev credentials seeder
├── data/                      # Local SQLite database, uploads, exports
├── docs/                      # Architecture diagrams, ER schema, API reference
├── setup.ps1                  # Automated Windows setup
├── start.ps1                  # Start backend & frontend on localhost
├── stop.ps1                   # Stop FraudLens processes cleanly
├── seed.ps1                   # Re-run database seeding
└── test.ps1                   # Execute automated test suites
```

---

## 4. Windows Localhost Setup & Execution

### Prerequisites

- **Python 3.12 or 3.13** (or [`uv`](https://docs.astral.sh/uv/) package manager)
- **Node.js 20+** and **npm**
- **PowerShell 5.1+**

### Quick Setup (Automated)

```powershell
.\setup.ps1
.\start.ps1
```

If PowerShell script execution is restricted by Windows ExecutionPolicy, run with `-ExecutionPolicy Bypass`:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

### Manual Setup Alternative

```powershell
# 1. Copy environment file
copy .env.example .env

# 2. Backend setup
cd backend
uv venv .venv --python 3.13
uv pip install -r requirements.txt
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe scripts\seed.py

# 3. Frontend setup
cd ..\frontend
npm install

# 4. Run Backend (Terminal 1)
cd ..\backend
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000

# 5. Run Frontend (Terminal 2)
cd ..\frontend
npm run dev
```

### Local Application URLs

- **Frontend UI**: `http://localhost:5173`
- **Backend API**: `http://localhost:8000/api/v1`
- **Swagger Docs**: `http://localhost:8000/docs`

### Development Accounts

Running `setup.ps1` / `seed.py` generates secure local development passwords for all four roles and writes them to `data/dev_credentials.txt` (gitignored):

- **Administrator**: `admin@fraudlens.local`
- **Fraud Analyst**: `analyst@fraudlens.local`
- **Fraud Manager**: `manager@fraudlens.local`
- **Customer**: `customer@fraudlens.local`

Check the terminal output of `seed.ps1` or open `data/dev_credentials.txt` for the generated passwords.

---

## 5. Fraud Detection & Risk Scoring Methodology

### 18 Deterministic Detection Rules

1. `HIGH_VALUE_TXN` — Single transaction exceeding configurable monetary threshold.
2. `UNUSUAL_AMOUNT` — Z-score (`>= 2.5`) and Interquartile Range (`Q3 + 1.5*IQR`) deviation against customer history (skipped when history `< min_history`).
3. `TXN_VELOCITY` — Burst transaction count within short time window (e.g., 15 minutes).
4. `RAPID_REPEATED_PAYMENTS` — Repeated similar-amount payments within minutes.
5. `UNUSUAL_LOCATION` — Haversine distance from known trusted locations.
6. `IMPOSSIBLE_TRAVEL` — Haversine travel speed (`km/h`) between consecutive geo-tagged transactions (used as risk signal, not sole proof).
7. `NEW_UNRECOGNISED_DEVICE` — Device identifier absent from customer's trusted devices.
8. `UNUSUAL_TIME` — Activity during late-night hours outside customer's historical activity hours.
9. `SUSPICIOUS_MERCHANT_CATEGORY` — Elevated-risk merchant categories (`gambling`, `crypto_exchange`, `wire_remittance`, etc.).
10. `BLACKLISTED_ENTITY` — Active watchlist match on account, merchant, device, or IP.
11. `DUPLICATE_TXN` — Near-identical amount/recipient within short window (distinct from idempotent retry).
12. `DAILY_SPENDING_LIMIT` — Projected outflow approaching or exceeding daily limit.
13. `DORMANT_ACCOUNT_ACTIVITY` — Sudden significant transaction after extended inactivity.
14. `MULTIPLE_FAILED_TXNS` — Repeated failed transactions in prior 24 hours.
15. `RAPID_FUND_MOVEMENT` — High outflow ratio shortly after incoming deposit.
16. `UNUSUAL_RECIPIENT` — High-value transfer to a first-time recipient.
17. `TXN_FREQUENCY_DEVIATION` — Daily transaction count deviating sharply from historical daily average.
18. `ACCOUNT_RESTRICTION_VIOLATION` — Attempted activity on frozen/suspended/closed account.

### Category-Capped Scoring (0–100)

Each triggered rule contributes its configured `weight`, capped per category (`amount`, `velocity`, `location`, `device`, `pattern`, `entity`, `account`) via `system_settings.category_caps` to prevent correlated rules from artificially saturating the score.

| Score Range | Classification | Automated Policy |
|---|---|---|
| `0–29` | **Low Risk** | Normal processing |
| `30–59` | **Medium Risk** | Completed + monitoring alert |
| `60–79` | **High Risk** | Under review + fraud analyst investigation |
| `80–100` | **Critical Risk** | Placed `on_hold` (funds reserved in ledger) + urgent human review |

---

## 6. Testing

Run all automated test suites:

```powershell
.\test.ps1
```

Or individually:

- **Backend (Pytest)**: `cd backend; .venv\Scripts\pytest.exe -v`
- **Frontend (Vitest)**: `cd frontend; npm test`
- **End-to-End (Playwright)**: `cd frontend; npx playwright test`

---

## 7. Security Considerations & Limitations

- **No AI/ML**: Fraud scores are deterministic rule indicators, not calibrated fraud probabilities.
- **Simulated Banking Only**: Balances and reversals operate purely on local synthetic accounts.
- **Local Development Password Reset**: Because no external SMTP service is used, `/auth/forgot-password` returns a local expiring reset token in development mode.
- **Database Migration Path**: SQLAlchemy 2 models and Alembic migrations use standard relational types so `DATABASE_URL` can be switched from SQLite to PostgreSQL without schema rewrites.

## 8. Additional Documentation

- [System Architecture & Workflow Diagrams](docs/architecture_and_flows.md)
- [Database Schema & ER Diagram](docs/database_schema.md)
- [REST API Endpoint Reference](docs/api_reference.md)

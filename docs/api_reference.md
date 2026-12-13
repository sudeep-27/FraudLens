# FraudLens REST API Reference (`/api/v1`)

Interactive OpenAPI / Swagger UI is available at `http://localhost:8000/docs` when the backend is running.

| Prefix | Endpoints & Capabilities |
|---|---|
| `/api/v1/auth` | `POST /register`, `POST /login`, `POST /refresh`, `POST /logout`, `GET /me`, `PATCH /me`, `POST /change-password`, `POST /forgot-password`, `POST /reset-password`, `GET /activity` |
| `/api/v1/users` | `GET /`, `POST /`, `PATCH /{id}`, `GET /roles`, `GET /analysts` |
| `/api/v1/customers` | `GET /`, `POST /`, `GET /{id}`, `PATCH /{id}`, `POST /{id}/devices` |
| `/api/v1/accounts` | `GET /`, `POST /`, `GET /{id}`, `PATCH /{id}/status`, `PATCH /{id}/limits` |
| `/api/v1/merchants` | `GET /`, `POST /` |
| `/api/v1/transactions` | `GET /`, `POST /`, `GET /{id}`, `GET /{id}/receipt`, `GET /{id}/graph`, `POST /{id}/reverse`, `GET /export/csv`, `GET /stream/sse`, `WS /stream/ws` |
| `/api/v1/fraud-rules` | `GET /`, `GET /{id}`, `PATCH /{id}` |
| `/api/v1/risk-assessments` | `GET /`, `POST /recalculate/{transaction_id}` |
| `/api/v1/watchlists` | `GET /`, `POST /entries`, `PATCH /entries/{id}`, `DELETE /entries/{id}` |
| `/api/v1/alerts` | `GET /`, `GET /{id}`, `POST /{id}/assign`, `POST /bulk-assign`, `PATCH /{id}/status` |
| `/api/v1/investigations` | `GET /`, `POST /`, `GET /{id}`, `POST /{id}/link`, `POST /{id}/notes`, `POST /{id}/tasks`, `PATCH /{id}/tasks/{task_id}`, `POST /{id}/evidence`, `GET /{id}/evidence/{ev_id}/download`, `POST /{id}/request-confirmation`, `POST /{id}/recommend`, `PATCH /{id}/status` |
| `/api/v1/approvals` | `GET /`, `POST /`, `POST /{id}/decide` |
| `/api/v1/customer-reports` | `GET /`, `POST /`, `PATCH /{id}/respond`, `GET /confirmations`, `POST /confirmations/{id}/respond` |
| `/api/v1/notifications` | `GET /`, `PATCH /{id}/read`, `POST /read-all`, `GET /preferences`, `PUT /preferences` |
| `/api/v1/analytics` | `GET /dashboard`, `GET /overview` |
| `/api/v1/reports` | `GET /types`, `GET /generate` (`format=pdf|csv|xlsx`) |
| `/api/v1/imports` | `GET /template`, `POST /preview`, `POST /upload`, `GET /`, `GET /{batch_id}/errors/csv` |
| `/api/v1/simulation` | `POST /generate`, `POST /reset` |
| `/api/v1/evaluations` | `GET /`, `POST /run` |
| `/api/v1/audit-logs` | `GET /` |
| `/api/v1/settings` | `GET /`, `PUT /{key}` |
| `/api/v1/health` | `GET /` |

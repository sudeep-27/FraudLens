from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.bootstrap import ensure_bootstrap_data
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.exceptions import register_exception_handlers
from app.core.middleware import CorrelationIdMiddleware, RateLimitMiddleware

from app.auth.router import router as auth_router
from app.users.router import router as users_router
from app.customers.router import router as customers_router
from app.accounts.router import router as accounts_router
from app.merchants.router import router as merchants_router
from app.transactions.router import router as transactions_router
from app.fraud_detection.router import router as fraud_rules_router
from app.risk_engine.router import router as risk_router
from app.watchlists.router import router as watchlists_router
from app.alerts.router import router as alerts_router
from app.investigations.router import router as investigations_router
from app.approvals.router import router as approvals_router
from app.customer_reports.router import router as customer_reports_router
from app.imports.router import router as imports_router
from app.simulation.router import router as simulation_router
from app.evaluations.router import router as evaluations_router
from app.analytics.router import router as analytics_router
from app.reports.router import router as reports_router
from app.notifications.router import router as notifications_router
from app.audit.router import router as audit_router
from app.settings.router import router as settings_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_bootstrap_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="FraudLens API",
    description="Explainable Transaction Fraud Detection and Investigation System (Rule-Based & Statistical)",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(RateLimitMiddleware)
register_exception_handlers(app)

for r in [
    auth_router,
    users_router,
    customers_router,
    accounts_router,
    merchants_router,
    transactions_router,
    fraud_rules_router,
    risk_router,
    watchlists_router,
    alerts_router,
    investigations_router,
    approvals_router,
    customer_reports_router,
    imports_router,
    simulation_router,
    evaluations_router,
    analytics_router,
    reports_router,
    notifications_router,
    audit_router,
    settings_router,
]:
    app.include_router(r, prefix=settings.API_V1_PREFIX)

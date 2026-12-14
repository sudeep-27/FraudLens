import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.auth.router import CITY_COORDS
from app.core.bootstrap import ensure_bootstrap_data
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.models.auth import User
from app.models.customer import Account, Customer, Device, Merchant, TrustedLocation
from app.models.fraud import RiskAssessment, RuleEvaluation, Watchlist, WatchlistEntry
from app.models.investigation import (
    AlertAssignment,
    AlertHistory,
    ApprovalRequest,
    CaseAlert,
    CaseEvidence,
    CaseNote,
    CaseStatusHistory,
    CaseTask,
    CaseTransaction,
    CustomerConfirmation,
    CustomerFraudReport,
    FraudAlert,
    InvestigationCase,
)
from app.models.system import EvaluationRun, ImportBatch, ImportError
from app.models.transaction import LedgerEntry, Transaction
from app.transactions.service import process_transaction

router = APIRouter(prefix="/simulation", tags=["Transaction Simulator"])

SCENARIO_CITIES = [
    ("Mumbai", 19.0760, 72.8777),
    ("Delhi", 28.6139, 77.2090),
    ("Bengaluru", 12.9716, 77.5946),
    ("Hyderabad", 17.3850, 78.4867),
    ("Chennai", 13.0827, 80.2707),
    ("Pune", 18.5204, 73.8567),
]


class SimulationRunRequest(BaseModel):
    num_customers: int = Field(default=2, ge=0, le=20)
    num_transactions: int = Field(default=15, ge=1, le=200)
    suspicious_pct: int = Field(default=25, ge=0, le=100)
    seed: int = Field(default=42)
    days_back: int = Field(default=7, ge=1, le=90)
    scenarios: List[str] = Field(
        default_factory=lambda: [
            "high_value",
            "velocity_burst",
            "impossible_travel",
            "new_device",
            "suspicious_merchant",
        ]
    )


class DevResetRequest(BaseModel):
    confirm_phrase: str


@router.post("/generate")
def run_synthetic_simulation(
    body: SimulationRunRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin", "fraud_manager")),
):
    rng = random.Random(body.seed)
    now = datetime.now(timezone.utc)

    created_customers = 0
    for i in range(body.num_customers):
        cnt = db.query(Customer).count() + 1
        code = f"CUST-{cnt:05d}"
        city, lat, lon = rng.choice(SCENARIO_CITIES)
        email = f"sim.{body.seed}.{cnt}@synthetic.fraudlens.local"
        if db.query(Customer).filter(Customer.email == email).first():
            continue
        cust = Customer(
            customer_code=code,
            full_name=f"Simulated Customer {cnt}",
            email=email,
            phone=f"+91-98{rng.randint(10000000, 99999999)}",
            city=city,
            country="India",
            status="active",
            risk_classification="low",
        )
        db.add(cust)
        db.flush()
        db.add(
            TrustedLocation(
                customer_id=cust.id,
                city=city,
                country="India",
                latitude=lat,
                longitude=lon,
                is_primary=True,
                usage_count=5,
            )
        )
        dev_id = f"DEV-SIM-{cnt:04d}"
        db.add(
            Device(
                customer_id=cust.id,
                device_identifier=dev_id,
                device_name="Primary Mobile",
                device_type="mobile",
                is_trusted=True,
            )
        )
        acct_cnt = db.query(Account).count() + 1
        db.add(
            Account(
                account_number=f"FL-{10000000 + acct_cnt}",
                customer_id=cust.id,
                account_type="savings",
                currency="INR",
                balance_minor=50000000,  # ₹500,000
                available_balance_minor=50000000,
                daily_limit_minor=30000000,
                per_txn_limit_minor=20000000,
                status="active",
            )
        )
        created_customers += 1
    db.commit()

    accounts = db.query(Account).filter(Account.status == "active").all()
    if not accounts:
        raise AppException(400, "No active accounts available for simulation", "NO_ACCOUNTS")

    merchants = db.query(Merchant).all()
    wl_entries = db.query(WatchlistEntry).filter(WatchlistEntry.is_active.is_(True)).all()
    blacklisted_acct = next((e.entity_value for e in wl_entries if e.entity_type == "account"), None)

    generated = 0
    flagged = 0
    risk_breakdown = {"low": 0, "medium": 0, "high": 0, "critical": 0}

    for i in range(body.num_transactions):
        acct = rng.choice(accounts)
        cust = db.query(Customer).filter(Customer.id == acct.customer_id).first()
        trusted_dev = db.query(Device).filter(Device.customer_id == cust.id, Device.is_trusted.is_(True)).first()
        dev_id = trusted_dev.device_identifier if trusted_dev else f"DEV-{cust.customer_code}"

        is_suspicious = rng.randint(1, 100) <= body.suspicious_pct
        ts = now - timedelta(minutes=rng.randint(10, body.days_back * 1440))

        txn_type = rng.choice(["upi_payment", "card_payment", "merchant_payment", "bank_transfer", "online_payment"])
        payment_method = "upi" if txn_type == "upi_payment" else ("card" if txn_type == "card_payment" else "netbanking")
        city = cust.city
        lat, lon = CITY_COORDS.get(city.lower(), (19.0760, 72.8777))
        cat = rng.choice(["groceries", "utilities", "dining", "retail", "travel"])
        amt = Decimal(str(rng.randint(300, 8500)))
        recip_acct = f"EXT-{rng.randint(10000, 99999)}"
        recip_name = f"Synthetic Merchant {rng.randint(1, 30)}"
        label = "legitimate"

        if is_suspicious and body.scenarios:
            scenario = rng.choice(body.scenarios)
            label = f"fraud"
            if scenario == "high_value":
                amt = Decimal(str(rng.randint(65000, 145000)))
                dev_id = f"DEV-UNKNOWN-{rng.randint(100, 999)}"
            elif scenario == "impossible_travel":
                city = "London" if cust.city.lower() != "london" else "Singapore"
                lat, lon = CITY_COORDS[city.lower()]
                ts = now - timedelta(minutes=rng.randint(2, 15))
                amt = Decimal(str(rng.randint(25000, 75000)))
            elif scenario == "new_device":
                dev_id = f"DEV-UNRECOGNISED-{rng.randint(100, 999)}"
                amt = Decimal(str(rng.randint(15000, 60000)))
            elif scenario == "suspicious_merchant":
                cat = rng.choice(["gambling", "crypto_exchange", "wire_remittance"])
                amt = Decimal(str(rng.randint(20000, 85000)))
                dev_id = f"DEV-NEW-{rng.randint(10, 99)}"
            elif scenario == "velocity_burst":
                ts = now - timedelta(minutes=rng.randint(1, 8))
                amt = Decimal("18500.00")
            if blacklisted_acct and rng.random() < 0.25:
                recip_acct = blacklisted_acct

        # Ensure enough balance for simulation so transactions evaluate cleanly
        if acct.available_balance_minor < int(amt * 100) + 100000:
            acct.balance_minor += 50000000
            acct.available_balance_minor += 50000000
            db.flush()

        res = process_transaction(
            db,
            actor_user=admin,
            sender_account_id=acct.id,
            amount=amt,
            transaction_type=txn_type,
            payment_method=payment_method,
            recipient_account_number=recip_acct,
            recipient_name=recip_name,
            merchant_id=rng.choice(merchants).id if merchants and rng.random() < 0.4 else None,
            merchant_category=cat,
            location_city=city,
            location_country="United Kingdom" if city == "London" else ("Singapore" if city == "Singapore" else "India"),
            latitude=lat,
            longitude=lon,
            device_identifier=dev_id,
            description=f"Synthetic {label} transaction",
            transaction_timestamp=ts,
            is_simulated=True,
            synthetic_label=label,
            allow_fail_record=True,
        )
        txn = res["transaction"]
        generated += 1
        risk_breakdown[txn.risk_level] = risk_breakdown.get(txn.risk_level, 0) + 1
        if txn.risk_level != "low":
            flagged += 1

    record_audit_log(
        db,
        action="SIMULATION_EXECUTED",
        resource_type="simulation",
        user_id=admin.id,
        user_email=admin.email,
        updated_values={"generated": generated, "flagged": flagged, "seed": body.seed},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {
        "created_customers": created_customers,
        "generated_transactions": generated,
        "flagged_transactions": flagged,
        "risk_breakdown": risk_breakdown,
    }


@router.post("/reset")
def reset_development_database(
    body: DevResetRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
):
    if settings.APP_ENV != "development":
        raise AppException(403, "Database reset is restricted to development environment only", "DEV_ONLY")
    if body.confirm_phrase != "RESET FRAUDLENS DEV":
        raise AppException(400, "Confirmation phrase must equal 'RESET FRAUDLENS DEV'", "INVALID_CONFIRMATION")

    for model in [
        RuleEvaluation, RiskAssessment, AlertHistory, AlertAssignment,
        CaseAlert, CaseTransaction, CaseNote, CaseTask, CaseEvidence, CaseStatusHistory,
        ApprovalRequest, CustomerConfirmation, CustomerFraudReport,
        FraudAlert, InvestigationCase, LedgerEntry, Transaction,
        ImportError, ImportBatch, EvaluationRun,
    ]:
        db.query(model).delete()
    db.commit()
    ensure_bootstrap_data(db)
    record_audit_log(
        db,
        action="DEV_TRANSACTIONS_RESET",
        resource_type="system",
        user_id=admin.id,
        user_email=admin.email,
    )
    db.commit()
    return {"message": "Development transaction & investigation data reset successfully."}

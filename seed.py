import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

# Allow running directly as `python scripts/seed.py`
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.bootstrap import ensure_bootstrap_data
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models.auth import Role, User
from app.models.customer import Account, Customer, Device, Merchant, TrustedLocation
from app.models.fraud import Watchlist, WatchlistEntry
from app.models.investigation import (
    ApprovalRequest,
    CaseAlert,
    CaseNote,
    CaseStatusHistory,
    CaseTransaction,
    CustomerFraudReport,
    FraudAlert,
    InvestigationCase,
)
from app.models.transaction import Transaction
from app.transactions.service import process_transaction


def _gen_or_get_password(env_key: str) -> str:
    val = os.environ.get(env_key)
    if val:
        return val
    return f"FL-{secrets.token_urlsafe(9)}!"


def seed_database(force_reset: bool = False) -> dict:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_bootstrap_data(db)

        if db.query(User).count() > 0 and not force_reset:
            return {"status": "already_seeded", "users": db.query(User).count()}

        roles = {r.name: r for r in db.query(Role).all()}
        creds = {
            "admin": ("admin@fraudlens.local", "Arjun Mehta (Admin)", _gen_or_get_password("SEED_ADMIN_PASSWORD")),
            "fraud_analyst": ("analyst@fraudlens.local", "Priya Nair (Analyst)", _gen_or_get_password("SEED_ANALYST_PASSWORD")),
            "fraud_manager": ("manager@fraudlens.local", "Vikram Rao (Manager)", _gen_or_get_password("SEED_MANAGER_PASSWORD")),
            "customer": ("customer@fraudlens.local", "Rohan Sharma", _gen_or_get_password("SEED_CUSTOMER_PASSWORD")),
        }

        created_users = {}
        for role_name, (email, full_name, pwd) in creds.items():
            user = db.query(User).filter(User.email == email).first()
            if not user:
                user = User(
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(pwd),
                    role_id=roles[role_name].id,
                    phone="+91-9820011223",
                    department="Fraud Operations" if role_name != "customer" else "Retail Banking",
                    is_active=True,
                )
                db.add(user)
                db.flush()
            created_users[role_name] = (user, pwd)

        # Second analyst for realistic workload charts
        analyst2 = db.query(User).filter(User.email == "analyst2@fraudlens.local").first()
        if not analyst2:
            analyst2 = User(
                email="analyst2@fraudlens.local",
                full_name="Sneha Kulkarni (Analyst)",
                password_hash=hash_password(_gen_or_get_password("SEED_ANALYST2_PASSWORD")),
                role_id=roles["fraud_analyst"].id,
                phone="+91-9820044556",
                department="Fraud Operations",
                is_active=True,
            )
            db.add(analyst2)
            db.flush()

        # Merchants
        merchants_data = [
            ("MCH-00001", "Metro Fresh Mart", "groceries", "Mumbai", "low", True),
            ("MCH-00002", "GridPower Utilities", "utilities", "Mumbai", "low", True),
            ("MCH-00003", "SkyJet Airlines", "travel", "Delhi", "low", True),
            ("MCH-00004", "Apex Crypto Exchange", "crypto_exchange", "Singapore", "high", False),
            ("MCH-00005", "Royal Spin Casino", "gambling", "London", "critical", False),
            ("MCH-00006", "TechWorld Electronics", "retail", "Bengaluru", "low", True),
        ]
        merchants = {}
        for code, name, cat, city, risk, verified in merchants_data:
            m = db.query(Merchant).filter(Merchant.merchant_code == code).first()
            if not m:
                m = Merchant(
                    merchant_code=code, name=name, category=cat, city=city,
                    country="India" if city in ("Mumbai", "Delhi", "Bengaluru") else city,
                    risk_level=risk, is_verified=verified,
                )
                db.add(m)
                db.flush()
            merchants[code] = m

        # Watchlist entries
        wl = db.query(Watchlist).first()
        if wl and db.query(WatchlistEntry).count() == 0:
            db.add_all([
                WatchlistEntry(watchlist_id=wl.id, entity_type="account", entity_value="EXT-999001", reason="Known mule collection account", severity="critical", added_by=created_users["admin"][0].id),
                WatchlistEntry(watchlist_id=wl.id, entity_type="device", entity_value="DEV-BLACKLIST-77", reason="Linked to prior account takeover", severity="critical", added_by=created_users["admin"][0].id),
                WatchlistEntry(watchlist_id=wl.id, entity_type="merchant", entity_value="MCH-00005", reason="Unlicensed offshore gambling processor", severity="high", added_by=created_users["admin"][0].id),
            ])
            db.flush()

        # Customers & Accounts
        cust_user = created_users["customer"][0]
        customers_seed = [
            ("CUST-00001", cust_user.id, "Rohan Sharma", "customer@fraudlens.local", "+91-9820011223", "Mumbai", 19.0760, 72.8777, "DEV-ROHAN-IOS", Decimal("285000.00")),
            ("CUST-00002", None, "Ananya Iyer", "ananya.iyer@synthetic.local", "+91-9845022334", "Bengaluru", 12.9716, 77.5946, "DEV-ANANYA-AND", Decimal("420000.00")),
            ("CUST-00003", None, "Kabir Malhotra", "kabir.m@synthetic.local", "+91-9811033445", "Delhi", 28.6139, 77.2090, "DEV-KABIR-WEB", Decimal("650000.00")),
            ("CUST-00004", None, "Meera Deshmukh", "meera.d@synthetic.local", "+91-9822055667", "Pune", 18.5204, 73.8567, "DEV-MEERA-IOS", Decimal("190000.00")),
        ]
        cust_accounts = {}
        for idx, (code, uid, name, email, phone, city, lat, lon, dev, bal) in enumerate(customers_seed, start=1):
            c = db.query(Customer).filter(Customer.customer_code == code).first()
            if not c:
                c = Customer(
                    customer_code=code, user_id=uid, full_name=name, email=email,
                    phone=phone, city=city, country="India", status="active", risk_classification="low",
                )
                db.add(c)
                db.flush()
                db.add(TrustedLocation(customer_id=c.id, city=city, country="India", latitude=lat, longitude=lon, is_primary=True, usage_count=12))
                db.add(Device(customer_id=c.id, device_identifier=dev, device_name=f"{name.split()[0]}'s Primary Device", device_type="mobile", is_trusted=True))
                acct_num = f"FL-{10000000 + idx}"
                acct = Account(
                    account_number=acct_num, customer_id=c.id, account_type="savings", currency="INR",
                    balance_minor=int(bal * 100), available_balance_minor=int(bal * 100),
                    daily_limit_minor=25000000, per_txn_limit_minor=15000000, status="active",
                )
                db.add(acct)
                db.flush()
                if idx == 1:
                    # Second account for primary customer
                    acct2 = Account(
                        account_number="FL-10000099", customer_id=c.id, account_type="checking", currency="INR",
                        balance_minor=9500000, available_balance_minor=9500000,
                        daily_limit_minor=15000000, per_txn_limit_minor=7500000, status="active",
                    )
                    db.add(acct2)
                    db.flush()
            else:
                acct = db.query(Account).filter(Account.customer_id == c.id).first()
            cust_accounts[code] = (c, acct, dev, city, lat, lon)

        db.commit()

        # Process realistic synthetic transactions through the real fraud detection engine
        now = datetime.now(timezone.utc)
        admin_user = created_users["admin"][0]
        analyst_user = created_users["fraud_analyst"][0]
        manager_user = created_users["fraud_manager"][0]

        if db.query(Transaction).count() == 0:
            # 1. Baseline legitimate transactions for Rohan (CUST-00001)
            c1, a1, d1, city1, lat1, lon1 = cust_accounts["CUST-00001"]
            baseline_txns = [
                (Decimal("1250.00"), "merchant_payment", "card", "groceries", "MCH-00001", "Metro Fresh Mart", now - timedelta(days=6), "legitimate"),
                (Decimal("2400.00"), "upi_payment", "upi", "utilities", "MCH-00002", "GridPower Utilities", now - timedelta(days=5), "legitimate"),
                (Decimal("1800.00"), "merchant_payment", "card", "retail", "MCH-00006", "TechWorld Electronics", now - timedelta(days=4), "legitimate"),
                (Decimal("3200.00"), "upi_payment", "upi", "groceries", "MCH-00001", "Metro Fresh Mart", now - timedelta(days=2), "legitimate"),
                (Decimal("1500.00"), "card_payment", "card", "utilities", "MCH-00002", "GridPower Utilities", now - timedelta(days=1, hours=6), "legitimate"),
            ]
            for amt, tt, pm, cat, mcode, rname, ts, lbl in baseline_txns:
                process_transaction(
                    db, actor_user=cust_user, sender_account_id=a1.id, amount=amt,
                    transaction_type=tt, payment_method=pm, merchant_id=merchants[mcode].id,
                    merchant_category=cat, recipient_account_number=mcode, recipient_name=rname,
                    location_city=city1, latitude=lat1, longitude=lon1, device_identifier=d1,
                    description="Regular household spend", transaction_timestamp=ts,
                    is_simulated=True, synthetic_label=lbl, allow_fail_record=True,
                )

            # 2. Medium risk transaction for Rohan (unusual category + new device)
            med_res = process_transaction(
                db, actor_user=cust_user, sender_account_id=a1.id, amount=Decimal("18500.00"),
                transaction_type="online_payment", payment_method="card",
                merchant_id=merchants["MCH-00004"].id, merchant_category="crypto_exchange",
                recipient_account_number="MCH-00004", recipient_name="Apex Crypto Exchange",
                location_city="Mumbai", latitude=19.0760, longitude=72.8777,
                device_identifier="DEV-ROHAN-NEWLAPTOP",
                description="Online exchange transfer", transaction_timestamp=now - timedelta(hours=18),
                is_simulated=True, synthetic_label="fraud", allow_fail_record=True,
            )

            # 3. High risk transaction for Rohan (high value + new device + unusual city)
            high_res = process_transaction(
                db, actor_user=cust_user, sender_account_id=a1.id, amount=Decimal("62000.00"),
                transaction_type="bank_transfer", payment_method="netbanking",
                merchant_category="general", recipient_account_number="EXT-445566",
                recipient_name="Unknown Beneficiary", location_city="Delhi",
                latitude=28.6139, longitude=77.2090, device_identifier="DEV-UNKNOWN-901",
                description="Urgent transfer", transaction_timestamp=now - timedelta(hours=4),
                is_simulated=True, synthetic_label="fraud", allow_fail_record=True,
            )

            # 4. Critical risk transaction for Rohan (High value + impossible travel London + blacklisted + new device -> ON HOLD)
            crit_res = process_transaction(
                db, actor_user=cust_user, sender_account_id=a1.id, amount=Decimal("85000.00"),
                transaction_type="bank_transfer", payment_method="netbanking",
                merchant_category="wire_remittance", recipient_account_number="EXT-999001",
                recipient_name="Offshore Remittance", location_city="London", location_country="United Kingdom",
                latitude=51.5072, longitude=-0.1276, device_identifier="DEV-BLACKLIST-77",
                description="High-risk cross-border wire", transaction_timestamp=now - timedelta(minutes=25),
                is_simulated=True, synthetic_label="fraud", allow_fail_record=True,
            )

            # Baseline + scenarios for other customers
            c2, a2, d2, city2, lat2, lon2 = cust_accounts["CUST-00002"]
            for d_off, amt in [(5, "2100.00"), (3, "3400.00"), (2, "1950.00"), (1, "4100.00")]:
                process_transaction(
                    db, actor_user=admin_user, sender_account_id=a2.id, amount=Decimal(amt),
                    transaction_type="upi_payment", payment_method="upi", merchant_category="retail",
                    recipient_account_number="MCH-00006", recipient_name="TechWorld Electronics",
                    location_city=city2, latitude=lat2, longitude=lon2, device_identifier=d2,
                    transaction_timestamp=now - timedelta(days=d_off),
                    is_simulated=True, synthetic_label="legitimate", allow_fail_record=True,
                )
            ananya_crit = process_transaction(
                db, actor_user=admin_user, sender_account_id=a2.id, amount=Decimal("92000.00"),
                transaction_type="merchant_payment", payment_method="card",
                merchant_id=merchants["MCH-00005"].id, merchant_category="gambling",
                recipient_account_number="MCH-00005", recipient_name="Royal Spin Casino",
                location_city="London", location_country="United Kingdom",
                latitude=51.5072, longitude=-0.1276, device_identifier="DEV-UNKNOWN-404",
                transaction_timestamp=now - timedelta(hours=2),
                is_simulated=True, synthetic_label="fraud", allow_fail_record=True,
            )

            c3, a3, d3, city3, lat3, lon3 = cust_accounts["CUST-00003"]
            for d_off, amt in [(4, "8500.00"), (3, "12000.00"), (2, "9500.00")]:
                process_transaction(
                    db, actor_user=admin_user, sender_account_id=a3.id, amount=Decimal(amt),
                    transaction_type="bank_transfer", payment_method="netbanking", merchant_category="travel",
                    recipient_account_number="MCH-00003", recipient_name="SkyJet Airlines",
                    location_city=city3, latitude=lat3, longitude=lon3, device_identifier=d3,
                    transaction_timestamp=now - timedelta(days=d_off),
                    is_simulated=True, synthetic_label="legitimate", allow_fail_record=True,
                )
            kabir_high = process_transaction(
                db, actor_user=admin_user, sender_account_id=a3.id, amount=Decimal("68000.00"),
                transaction_type="card_payment", payment_method="card", merchant_category="travel",
                recipient_account_number="MCH-00003", recipient_name="SkyJet Airlines",
                location_city="Delhi", latitude=28.6139, longitude=77.2090,
                device_identifier=d3, description="International executive travel booking",
                transaction_timestamp=now - timedelta(days=1),
                is_simulated=True, synthetic_label="legitimate", allow_fail_record=True,
            )

            # Seed Investigation Cases:
            # Case 1: Open investigation with pending approval (from Ananya's critical txn)
            c1_case = InvestigationCase(
                case_number=f"CASE-{now.year}-00001",
                title="Critical Offshore Gambling & Impossible Travel Review",
                description="Automated alert escalated due to blacklisted merchant and London geolocation.",
                customer_id=c2.id,
                assigned_analyst_id=analyst_user.id,
                priority="critical",
                status="awaiting_approval",
                findings="Customer confirmed no travel to London; unrecognised device attempted ₹92,000 gambling charge.",
                recommended_action="permanent_block_transaction",
                deadline_at=now + timedelta(hours=8),
            )
            db.add(c1_case)
            db.flush()
            db.add(CaseTransaction(case_id=c1_case.id, transaction_id=ananya_crit["transaction"].id))
            if ananya_crit.get("alert"):
                db.add(CaseAlert(case_id=c1_case.id, alert_id=ananya_crit["alert"].id))
                ananya_crit["alert"].status = "awaiting_manager_approval"
            db.add(CaseNote(case_id=c1_case.id, author_id=analyst_user.id, note_type="finding", content="Verified device mismatch and blacklisted merchant MCH-00005."))
            db.add(CaseStatusHistory(case_id=c1_case.id, changed_by=analyst_user.id, previous_status="investigating", new_status="awaiting_approval", reason="Recommended permanent transaction block"))

            apr1 = ApprovalRequest(
                request_code=f"APR-{now.year}-00001",
                requested_action="permanent_block_transaction",
                requested_by=analyst_user.id,
                case_id=c1_case.id,
                transaction_id=ananya_crit["transaction"].id,
                account_id=a2.id,
                supporting_evidence="Risk score 88/100; impossible travel London + blacklisted merchant MCH-00005.",
                reason="Prevent unauthorized offshore gambling debit.",
                status="pending",
            )
            db.add(apr1)

            # Case 2: Open active investigation on Rohan's critical wire
            c2_case = InvestigationCase(
                case_number=f"CASE-{now.year}-00002",
                title="Rohan Sharma - Critical Wire Transfer Hold",
                description="Transaction placed on hold automatically due to score >= 80.",
                customer_id=c1.id,
                assigned_analyst_id=analyst_user.id,
                priority="critical",
                status="investigating",
                deadline_at=now + timedelta(hours=4),
            )
            db.add(c2_case)
            db.flush()
            db.add(CaseTransaction(case_id=c2_case.id, transaction_id=crit_res["transaction"].id))
            if crit_res.get("alert"):
                db.add(CaseAlert(case_id=c2_case.id, alert_id=crit_res["alert"].id))
                crit_res["alert"].status = "under_investigation"
            db.add(CaseStatusHistory(case_id=c2_case.id, changed_by=analyst_user.id, previous_status="open", new_status="investigating", reason="Assigned for urgent review"))

            # Case 3: False-positive resolved case (Kabir's legitimate travel booking)
            c3_case = InvestigationCase(
                case_number=f"CASE-{now.year}-00003",
                title="Kabir Malhotra - High-Value Airline Purchase",
                description="High-value rule triggered on corporate flight booking.",
                customer_id=c3.id,
                assigned_analyst_id=analyst2.id,
                assigned_manager_id=manager_user.id,
                priority="medium",
                status="legitimate_transaction",
                findings="Verified with customer; routine executive flight booking on trusted device.",
                recommended_action="mark_legitimate",
                resolution_summary="False positive - legitimate business travel.",
                deadline_at=now + timedelta(hours=24),
                resolved_at=now - timedelta(hours=2),
            )
            db.add(c3_case)
            db.flush()
            db.add(CaseTransaction(case_id=c3_case.id, transaction_id=kabir_high["transaction"].id))
            if kabir_high.get("alert"):
                db.add(CaseAlert(case_id=c3_case.id, alert_id=kabir_high["alert"].id))
                kabir_high["alert"].status = "false_positive"
                kabir_high["alert"].resolution_notes = "Confirmed legitimate airline purchase."

            # Case 4: Resolved confirmed fraud case
            c4_case = InvestigationCase(
                case_number=f"CASE-{now.year}-00004",
                title="Confirmed Fraud - Unrecognised Device Transfer",
                description="High-value transfer from Delhi on unrecognised device.",
                customer_id=c1.id,
                assigned_analyst_id=analyst2.id,
                assigned_manager_id=manager_user.id,
                priority="high",
                status="confirmed_fraud",
                findings="Device DEV-UNKNOWN-901 confirmed unauthorised by customer.",
                recommended_action="reverse_transaction",
                resolution_summary="Manager approved reversal and customer credential reset.",
                deadline_at=now + timedelta(hours=12),
                resolved_at=now - timedelta(hours=1),
            )
            db.add(c4_case)
            db.flush()
            db.add(CaseTransaction(case_id=c4_case.id, transaction_id=high_res["transaction"].id))
            if high_res.get("alert"):
                db.add(CaseAlert(case_id=c4_case.id, alert_id=high_res["alert"].id))
                high_res["alert"].status = "resolved"

            # Seed Customer Fraud Report
            db.add(
                CustomerFraudReport(
                    reference_number=f"RPT-{now.year}-00001",
                    customer_id=c1.id,
                    transaction_id=med_res["transaction"].id,
                    case_id=c2_case.id,
                    category="unauthorised_transaction",
                    description="I did not authorise this crypto exchange transaction from a new laptop.",
                    status="under_review",
                )
            )
            db.commit()

        # Persist local dev credentials outside git for convenience
        cred_file = PROJECT_ROOT / "data" / "dev_credentials.txt"
        cred_lines = ["FraudLens Local Development Accounts\n", "=" * 45 + "\n"]
        for role_name, (u, pwd) in created_users.items():
            cred_lines.append(f"{role_name.upper():15s} | Email: {u.email:28s} | Password: {pwd}\n")
        cred_file.write_text("".join(cred_lines), encoding="utf-8")

        return {
            "status": "seeded",
            "credentials": {r: {"email": u.email, "password": p} for r, (u, p) in created_users.items()},
            "credentials_file": str(cred_file),
        }
    finally:
        db.close()


if __name__ == "__main__":
    result = seed_database()
    print("Seed result:", result["status"])
    if "credentials" in result:
        for role, info in result["credentials"].items():
            print(f"  [{role}] {info['email']} / {info['password']}")

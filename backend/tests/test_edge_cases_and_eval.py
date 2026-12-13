from datetime import datetime, timedelta, timezone
from tests.conftest import auth_headers

from app.core.security import safe_csv_cell
from app.fraud_detection.engine import evaluate_transaction_risk
from app.models.customer import Account, Customer
from app.models.transaction import Transaction


def test_sparse_history_dormant_time_recipient_and_csv_formula_safety(db_session):
    now = datetime.now(timezone.utc)
    # 1. CSV formula injection prevention
    assert safe_csv_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert safe_csv_cell("+1234") == "'+1234"
    assert safe_csv_cell("-1234") == "'-1234"
    assert safe_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert safe_csv_cell("Normal Text") == "Normal Text"

    # 2. New customer with zero history should NOT be flagged as fraudulent solely due to limited history
    new_cust = Customer(
        customer_code="CUST-NEW-01",
        full_name="Brand New User",
        email="newuser@test.local",
        phone="+91-9800000099",
        city="Mumbai",
        country="India",
        status="active",
    )
    db_session.add(new_cust)
    db_session.flush()
    new_acct = Account(
        account_number="FL-NEW-001",
        customer_id=new_cust.id,
        account_type="savings",
        currency="INR",
        balance_minor=10000000,
        available_balance_minor=10000000,
        status="active",
    )
    db_session.add(new_acct)
    db_session.flush()
    first_txn = Transaction(
        transaction_ref="TXN-FIRST-1",
        customer_id=new_cust.id,
        sender_account_id=new_acct.id,
        amount_minor=150000,
        currency="INR",
        transaction_type="upi_payment",
        payment_method="upi",
        merchant_category="groceries",
        transaction_timestamp=now,
        location_city="Mumbai",
        device_identifier="DEV-BRAND-NEW",
        status="processing",
    )
    db_session.add(first_txn)
    db_session.flush()
    eval_new = evaluate_transaction_risk(db_session, first_txn, new_acct, new_cust)
    assert eval_new.risk_level == "low"
    assert eval_new.statistical_baseline["has_sufficient_history"] is False

    # 3. Dormant Account + Unusual Time + Unusual Recipient
    dormant_cust = Customer(
        customer_code="CUST-DORM-01",
        full_name="Dormant User",
        email="dormant@test.local",
        phone="+91-9800000088",
        city="Mumbai",
        country="India",
        status="active",
    )
    db_session.add(dormant_cust)
    db_session.flush()
    dormant_acct = Account(
        account_number="FL-DORM-001",
        customer_id=dormant_cust.id,
        account_type="savings",
        currency="INR",
        balance_minor=20000000,
        available_balance_minor=20000000,
        status="active",
    )
    db_session.add(dormant_acct)
    db_session.flush()
    # Add 4 historical txns at 14:00 UTC > 90 days ago
    for i in range(4):
        db_session.add(
            Transaction(
                transaction_ref=f"TXN-DORM-HIST-{i}",
                customer_id=dormant_cust.id,
                sender_account_id=dormant_acct.id,
                recipient_account_number="EXT-OLD-FRIEND",
                amount_minor=200000,
                currency="INR",
                transaction_type="bank_transfer",
                payment_method="netbanking",
                merchant_category="general",
                transaction_timestamp=(now - timedelta(days=95 + i)).replace(hour=14, minute=0),
                location_city="Mumbai",
                status="completed",
            )
        )
    db_session.flush()
    wake_ts = now.replace(hour=2, minute=15)
    wake_txn = Transaction(
        transaction_ref="TXN-DORM-WAKE",
        customer_id=dormant_cust.id,
        sender_account_id=dormant_acct.id,
        recipient_account_number="EXT-BRAND-NEW-RECIPIENT",
        amount_minor=2500000,  # ₹25,000
        currency="INR",
        transaction_type="bank_transfer",
        payment_method="netbanking",
        merchant_category="general",
        transaction_timestamp=wake_ts,
        location_city="Mumbai",
        status="processing",
    )
    db_session.add(wake_txn)
    db_session.flush()
    eval_dorm = evaluate_transaction_risk(db_session, wake_txn, dormant_acct, dormant_cust)
    dorm_codes = {r["rule_code"] for r in eval_dorm.explanation_details["triggered_rules"]}
    assert {"DORMANT_ACCOUNT_ACTIVITY", "UNUSUAL_TIME", "UNUSUAL_RECIPIENT"}.issubset(dorm_codes)
    db_session.commit()


def test_simulation_evaluation_and_customer_fraud_report(client, staff_tokens):
    # Run synthetic simulation
    sim = client.post(
        "/api/v1/simulation/generate",
        json={"num_customers": 1, "num_transactions": 12, "suspicious_pct": 40, "seed": 77, "days_back": 5},
        headers=auth_headers(staff_tokens["admin"]),
    )
    assert sim.status_code == 200
    assert sim.json()["generated_transactions"] == 12

    # Run evaluation on labelled synthetic dataset
    ev = client.post(
        "/api/v1/evaluations/run",
        json={"run_name": "Pytest Eval", "risk_threshold": 50},
        headers=auth_headers(staff_tokens["fraud_manager"]),
    )
    assert ev.status_code == 200
    assert ev.json()["total_evaluated"] >= 12
    assert "confusion_matrix" in ev.json()

    # Analytics & Settings checks
    an = client.get("/api/v1/analytics/overview?days=30", headers=auth_headers(staff_tokens["fraud_manager"]))
    assert an.status_code == 200
    assert "daily_transactions" in an.json()

    st = client.get("/api/v1/settings", headers=auth_headers(staff_tokens["admin"]))
    assert st.status_code == 200
    assert len(st.json()) >= 4

    # Customer fraud report auto-opens investigation case
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Reporter Cust",
            "email": "reporter@test.local",
            "password": "Password123!",
            "phone": "+91-9800011122",
            "city": "Mumbai",
            "country": "India",
        },
    )
    cust_tok = client.post("/api/v1/auth/login", json={"email": "reporter@test.local", "password": "Password123!"}).json()["access_token"]
    acct = client.post(
        "/api/v1/accounts",
        json={"account_type": "savings", "initial_deposit": "20000.00"},
        headers=auth_headers(cust_tok),
    ).json()
    txn = client.post(
        "/api/v1/transactions",
        json={
            "sender_account_id": acct["id"],
            "amount": "1500.00",
            "transaction_type": "upi_payment",
            "payment_method": "upi",
            "location_city": "Mumbai",
        },
        headers=auth_headers(cust_tok),
    ).json()["transaction"]

    rpt = client.post(
        "/api/v1/customer-reports",
        data={
            "transaction_id": txn["id"],
            "category": "unauthorised_transaction",
            "description": "Did not make this UPI payment",
        },
        headers=auth_headers(cust_tok),
    )
    assert rpt.status_code == 201
    assert rpt.json()["case_number"].startswith("CASE-")

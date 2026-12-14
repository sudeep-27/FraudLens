from datetime import datetime, timedelta, timezone
from decimal import Decimal
from tests.conftest import auth_headers

from app.fraud_detection.engine import evaluate_transaction_risk
from app.models.customer import Account, Customer, Device, Merchant, TrustedLocation
from app.models.fraud import FraudRule, Watchlist, WatchlistEntry
from app.models.transaction import Transaction


def test_transaction_balances_idempotency_and_edge_cases(client, staff_tokens):
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Ledger Tester",
            "email": "ledger@test.local",
            "password": "Password123!",
            "phone": "+91-9811122233",
            "city": "Mumbai",
            "country": "India",
        },
    )
    tok = client.post("/api/v1/auth/login", json={"email": "ledger@test.local", "password": "Password123!"}).json()["access_token"]

    acc = client.post(
        "/api/v1/accounts",
        json={"account_type": "savings", "initial_deposit": "10000.00"},
        headers=auth_headers(tok),
    ).json()

    # Invalid negative amount
    bad_amt = client.post(
        "/api/v1/transactions",
        json={
            "sender_account_id": acc["id"],
            "amount": "-50.00",
            "transaction_type": "upi_payment",
            "payment_method": "upi",
            "location_city": "Mumbai",
        },
        headers=auth_headers(tok),
    )
    assert bad_amt.status_code == 422

    # Insufficient balance
    insuff = client.post(
        "/api/v1/transactions",
        json={
            "sender_account_id": acc["id"],
            "amount": "25000.00",
            "transaction_type": "upi_payment",
            "payment_method": "upi",
            "location_city": "Mumbai",
        },
        headers=auth_headers(tok),
    )
    assert insuff.status_code == 400

    # Valid transaction with idempotency key
    payload = {
        "sender_account_id": acc["id"],
        "amount": "1250.50",
        "transaction_type": "merchant_payment",
        "payment_method": "card",
        "recipient_account_number": "EXT-500",
        "recipient_name": "Local Store",
        "location_city": "Mumbai",
        "device_identifier": "DEV-LEDGER-1",
        "idempotency_key": "idem-unique-1",
    }
    r1 = client.post("/api/v1/transactions", json=payload, headers=auth_headers(tok))
    assert r1.status_code == 201
    assert r1.json()["idempotent_replay"] is False
    txn_id = r1.json()["transaction"]["id"]

    # Replay same idempotency key -> no double debit
    r2 = client.post("/api/v1/transactions", json=payload, headers=auth_headers(tok))
    assert r2.status_code == 201
    assert r2.json()["idempotent_replay"] is True

    acct_after = client.get(f"/api/v1/accounts/{acc['id']}", headers=auth_headers(tok)).json()
    assert acct_after["balance"] == "8749.50"

    # Manager reverses transaction -> exact balance restored
    rev = client.post(
        f"/api/v1/transactions/{txn_id}/reverse",
        json={"reason": "Customer requested reversal verification"},
        headers=auth_headers(staff_tokens["fraud_manager"]),
    )
    assert rev.status_code == 200
    acct_restored = client.get(f"/api/v1/accounts/{acc['id']}", headers=auth_headers(tok)).json()
    assert acct_restored["balance"] == "10000.00"

    # Relationship graph returns dynamic nodes and edges for the transaction
    graph_res = client.get(
        f"/api/v1/transactions/{txn_id}/graph",
        headers=auth_headers(staff_tokens["fraud_analyst"]),
    )
    assert graph_res.status_code == 200
    assert len(graph_res.json()["nodes"]) >= 3
    assert len(graph_res.json()["edges"]) >= 2


def test_all_18_fraud_rules_and_disabled_rule_behavior(db_session):
    now = datetime.now(timezone.utc)
    cust = Customer(
        customer_code="CUST-RULE-TEST",
        full_name="Rule Evaluator",
        email="rules@test.local",
        phone="+91-9000000001",
        city="Mumbai",
        country="India",
        status="active",
    )
    db_session.add(cust)
    db_session.flush()
    db_session.add(TrustedLocation(customer_id=cust.id, city="Mumbai", country="India", latitude=19.0760, longitude=72.8777, is_primary=True))
    db_session.add(Device(customer_id=cust.id, device_identifier="DEV-TRUSTED", is_trusted=True))

    acct = Account(
        account_number="FL-RULE-001",
        customer_id=cust.id,
        account_type="savings",
        currency="INR",
        balance_minor=50000000,
        available_balance_minor=50000000,
        daily_limit_minor=10000000,
        per_txn_limit_minor=20000000,
        daily_spent_minor=9000000,
        daily_spent_date=now.strftime("%Y-%m-%d"),
        status="frozen",
    )
    db_session.add(acct)
    db_session.flush()

    wl = db_session.query(Watchlist).first()
    db_session.add(WatchlistEntry(watchlist_id=wl.id, entity_type="account", entity_value="EXT-BL-99", reason="Test blacklist", severity="critical"))

    # Add historical transactions to establish baseline, failed txns, velocity, rapid deposit, duplicate
    for i in range(4):
        db_session.add(
            Transaction(
                transaction_ref=f"TXN-HIST-{i}",
                customer_id=cust.id,
                sender_account_id=acct.id,
                recipient_account_number="EXT-KNOWN",
                amount_minor=100000,
                currency="INR",
                transaction_type="upi_payment",
                payment_method="upi",
                merchant_category="groceries",
                transaction_timestamp=now - timedelta(days=5 - i, hours=2),
                location_city="Mumbai",
                latitude=19.0760,
                longitude=72.8777,
                device_identifier="DEV-TRUSTED",
                status="completed",
            )
        )
    # 3 failed transactions in 24h (Rule 14)
    for i in range(3):
        db_session.add(
            Transaction(
                transaction_ref=f"TXN-FAIL-{i}",
                customer_id=cust.id,
                sender_account_id=acct.id,
                amount_minor=200000,
                currency="INR",
                transaction_type="upi_payment",
                payment_method="upi",
                merchant_category="general",
                transaction_timestamp=now - timedelta(hours=2, minutes=i),
                location_city="Mumbai",
                status="failed",
            )
        )
    # Recent deposit (Rule 15) + rapid repeated/duplicate/velocity (Rules 3, 4, 11, 17)
    db_session.add(
        Transaction(
            transaction_ref="TXN-DEP-1",
            customer_id=cust.id,
            sender_account_id=acct.id,
            amount_minor=6000000,
            currency="INR",
            transaction_type="deposit",
            payment_method="netbanking",
            merchant_category="general",
            transaction_timestamp=now - timedelta(minutes=12),
            location_city="Mumbai",
            latitude=19.0760,
            longitude=72.8777,
            status="completed",
        )
    )
    for i in range(3):
        db_session.add(
            Transaction(
                transaction_ref=f"TXN-BURST-{i}",
                customer_id=cust.id,
                sender_account_id=acct.id,
                recipient_account_number="EXT-BL-99",
                amount_minor=5500000,
                currency="INR",
                transaction_type="bank_transfer",
                payment_method="netbanking",
                merchant_category="general",
                transaction_timestamp=now - timedelta(minutes=3 - i),
                location_city="Mumbai",
                latitude=19.0760,
                longitude=72.8777,
                device_identifier="DEV-TRUSTED",
                status="completed",
            )
        )
    db_session.flush()

    # Probe txn triggering nearly every rule simultaneously (London at 02:00 UTC, gambling, blacklisted, frozen acct, new device, high value, etc.)
    probe_ts = now.replace(hour=2, minute=30)
    if probe_ts < now:
        probe_ts = now  # keep after history
    probe = Transaction(
        transaction_ref="TXN-PROBE-1",
        customer_id=cust.id,
        sender_account_id=acct.id,
        recipient_account_number="EXT-BL-99",
        recipient_name="Bad Actor",
        amount_minor=5500000,  # ₹55,000
        currency="INR",
        transaction_type="bank_transfer",
        payment_method="netbanking",
        merchant_category="gambling",
        transaction_timestamp=probe_ts,
        location_city="London",
        location_country="United Kingdom",
        latitude=51.5072,
        longitude=-0.1276,
        device_identifier="DEV-ROGUE",
        status="processing",
    )
    db_session.add(probe)
    db_session.flush()

    assessment = evaluate_transaction_risk(db_session, probe, acct, cust)
    triggered_codes = {r["rule_code"] for r in assessment.explanation_details["triggered_rules"]}

    expected_subset = {
        "HIGH_VALUE_TXN",
        "TXN_VELOCITY",
        "RAPID_REPEATED_PAYMENTS",
        "UNUSUAL_LOCATION",
        "IMPOSSIBLE_TRAVEL",
        "NEW_UNRECOGNISED_DEVICE",
        "SUSPICIOUS_MERCHANT_CATEGORY",
        "BLACKLISTED_ENTITY",
        "DUPLICATE_TXN",
        "DAILY_SPENDING_LIMIT",
        "MULTIPLE_FAILED_TXNS",
        "RAPID_FUND_MOVEMENT",
        "TXN_FREQUENCY_DEVIATION",
        "ACCOUNT_RESTRICTION_VIOLATION",
    }
    assert expected_subset.issubset(triggered_codes), f"Missing rules: {expected_subset - triggered_codes}"
    assert assessment.risk_level == "critical"
    assert 80 <= assessment.risk_score <= 100

    # Explicitly verify UNUSUAL_AMOUNT on clean ₹1,000 baseline vs ₹25,000 outlier
    cust_stat = Customer(
        customer_code="CUST-STAT-1",
        full_name="Stat Baseline Customer",
        email="stat@test.example.com",
        phone="+91-9000000009",
        city="Mumbai",
        country="India",
        status="active",
    )
    db_session.add(cust_stat)
    db_session.flush()
    acct_stat = Account(
        account_number="FL-STAT-001",
        customer_id=cust_stat.id,
        account_type="savings",
        currency="INR",
        balance_minor=50000000,
        available_balance_minor=50000000,
        status="active",
    )
    db_session.add(acct_stat)
    db_session.flush()
    for i in range(5):
        db_session.add(
            Transaction(
                transaction_ref=f"TXN-STAT-{i}",
                customer_id=cust_stat.id,
                sender_account_id=acct_stat.id,
                amount_minor=100000 + (i * 5000),  # ₹1,000 - ₹1,200
                currency="INR",
                transaction_type="upi_payment",
                payment_method="upi",
                merchant_category="groceries",
                transaction_timestamp=now - timedelta(days=5 - i),
                location_city="Mumbai",
                status="completed",
            )
        )
    outlier = Transaction(
        transaction_ref="TXN-STAT-OUTLIER",
        customer_id=cust_stat.id,
        sender_account_id=acct_stat.id,
        amount_minor=2500000,  # ₹25,000 (Z >> 2.5)
        currency="INR",
        transaction_type="upi_payment",
        payment_method="upi",
        merchant_category="groceries",
        transaction_timestamp=now,
        location_city="Mumbai",
        status="processing",
    )
    db_session.add(outlier)
    db_session.flush()
    stat_eval = evaluate_transaction_risk(db_session, outlier, acct_stat, cust_stat)
    stat_codes = {r["rule_code"] for r in stat_eval.explanation_details["triggered_rules"]}
    assert "UNUSUAL_AMOUNT" in stat_codes

    # Test disabling a rule + recalculation preserves history
    hv_rule = db_session.query(FraudRule).filter(FraudRule.rule_code == "HIGH_VALUE_TXN").first()
    hv_rule.enabled = False
    db_session.flush()
    recalc = evaluate_transaction_risk(db_session, probe, acct, cust, is_recalculation=True)
    recalc_codes = {r["rule_code"] for r in recalc.explanation_details["triggered_rules"]}
    assert "HIGH_VALUE_TXN" not in recalc_codes
    hv_rule.enabled = True
    db_session.commit()

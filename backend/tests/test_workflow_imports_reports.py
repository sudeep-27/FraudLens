from tests.conftest import auth_headers


def test_full_e2e_investigation_approval_csv_and_reports(client, staff_tokens):
    # 1. Customer registers and logs in
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "E2E Customer",
            "email": "e2e@test.local",
            "password": "Password123!",
            "phone": "+91-9876500001",
            "city": "Mumbai",
            "country": "India",
        },
    )
    cust_tok = client.post("/api/v1/auth/login", json={"email": "e2e@test.local", "password": "Password123!"}).json()["access_token"]

    # 2. Admin opens a high-limit synthetic account for the customer
    customers = client.get("/api/v1/customers", params={"search": "e2e@test.local"}, headers=auth_headers(staff_tokens["admin"])).json()["items"]
    cust_id = customers[0]["id"]
    acct = client.post(
        "/api/v1/accounts",
        json={
            "customer_id": cust_id,
            "account_type": "savings",
            "initial_deposit": "200000.00",
            "daily_limit": "500000.00",
            "per_txn_limit": "200000.00",
        },
        headers=auth_headers(staff_tokens["admin"]),
    ).json()

    # Add a trusted baseline device + small transaction first
    client.post(
        f"/api/v1/customers/{cust_id}/devices",
        json={"device_identifier": "DEV-E2E-TRUSTED", "is_trusted": True},
        headers=auth_headers(cust_tok),
    )

    # 3. Customer submits critical transaction (high value + unknown device + London + gambling)
    txn_res = client.post(
        "/api/v1/transactions",
        json={
            "sender_account_id": acct["id"],
            "amount": "90000.00",
            "transaction_type": "online_payment",
            "payment_method": "card",
            "merchant_category": "gambling",
            "recipient_account_number": "EXT-OFFSHORE",
            "recipient_name": "Offshore Bet",
            "location_city": "London",
            "location_country": "United Kingdom",
            "device_identifier": "DEV-UNKNOWN-HACKER",
        },
        headers=auth_headers(cust_tok),
    )
    assert txn_res.status_code == 201
    txn = txn_res.json()["transaction"]
    alert_id = txn_res.json()["alert_id"]
    assert txn["risk_level"] in ("high", "critical")
    assert alert_id is not None

    # 4. Analyst opens an investigation case from the alert
    case_res = client.post(
        "/api/v1/investigations",
        json={
            "title": "E2E Critical Investigation",
            "customer_id": cust_id,
            "priority": "critical",
            "alert_ids": [alert_id],
            "transaction_ids": [txn["id"]],
        },
        headers=auth_headers(staff_tokens["fraud_analyst"]),
    )
    assert case_res.status_code == 201
    case_id = case_res.json()["id"]

    # 5. Analyst requests customer confirmation
    conf_req = client.post(
        f"/api/v1/investigations/{case_id}/request-confirmation",
        json={"transaction_id": txn["id"], "alert_id": alert_id, "prompt_message": "Confirm if you initiated ₹90,000 in London"},
        headers=auth_headers(staff_tokens["fraud_analyst"]),
    )
    assert conf_req.status_code == 201
    conf_id = conf_req.json()["id"]

    # 6. Customer disputes as fraud
    disp = client.post(
        f"/api/v1/customer-reports/confirmations/{conf_id}/respond",
        json={"decision": "disputed_fraud", "customer_note": "Never visited London"},
        headers=auth_headers(cust_tok),
    )
    assert disp.status_code == 200

    # 7. Analyst recommends permanent block -> creates pending approval
    rec = client.post(
        f"/api/v1/investigations/{case_id}/recommend",
        json={
            "findings": "Customer disputed London gambling charge from unknown device.",
            "recommended_action": "permanent_block_transaction",
            "transaction_id": txn["id"],
            "account_id": acct["id"],
        },
        headers=auth_headers(staff_tokens["fraud_analyst"]),
    )
    assert rec.status_code == 200
    approval_id = rec.json()["approval_request"]["id"]

    # Self-approval or analyst approval must fail
    assert (
        client.post(
            f"/api/v1/approvals/{approval_id}/decide",
            json={"decision": "approved", "decision_comments": "Self approve"},
            headers=auth_headers(staff_tokens["fraud_analyst"]),
        ).status_code
        == 403
    )

    # 8. Manager approves -> transaction permanently blocked
    dec = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        json={"decision": "approved", "decision_comments": "Verified fraud evidence"},
        headers=auth_headers(staff_tokens["fraud_manager"]),
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved"

    # Repeated approval attempt must fail
    rep = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        json={"decision": "approved", "decision_comments": "Repeat"},
        headers=auth_headers(staff_tokens["fraud_manager"]),
    )
    assert rep.status_code == 400

    # Verify transaction is now blocked and customer received notifications
    txn_after = client.get(f"/api/v1/transactions/{txn['id']}", headers=auth_headers(cust_tok)).json()
    assert txn_after["status"] == "blocked"
    notifs = client.get("/api/v1/notifications", headers=auth_headers(cust_tok)).json()
    assert notifs["total"] >= 1

    # 9. Test CSV import (with 1 valid historical row and 1 invalid row)
    csv_content = (
        "account_number,amount,transaction_type,payment_method,merchant_category,location_city,device_identifier,synthetic_label\n"
        f"{acct['account_number']},3500.00,merchant_payment,card,groceries,Mumbai,DEV-E2E-TRUSTED,legitimate\n"
        "INVALID-ACCT,not_a_number,merchant_payment,card,retail,Mumbai,DEV-1,fraud\n"
    ).encode("utf-8")
    imp = client.post(
        "/api/v1/imports/upload",
        files={"file": ("test.csv", csv_content, "text/csv")},
        data={"import_type": "transactions", "run_fraud_evaluation": "true"},
        headers=auth_headers(staff_tokens["admin"]),
    )
    assert imp.status_code == 201
    assert imp.json()["imported_rows"] == 1
    assert imp.json()["error_rows"] == 1

    # 10. Test Report Generation (PDF & XLSX & CSV)
    for fmt in ("pdf", "xlsx", "csv"):
        rep_res = client.get(
            f"/api/v1/reports/generate?report_type=investigation_cases&format={fmt}&case_id={case_id}",
            headers=auth_headers(staff_tokens["fraud_manager"]),
        )
        assert rep_res.status_code == 200
        assert len(rep_res.content) > 50

    # 11. Test Audit Log recorded actions
    aud = client.get("/api/v1/audit-logs", headers=auth_headers(staff_tokens["admin"])).json()
    assert aud["total"] > 0

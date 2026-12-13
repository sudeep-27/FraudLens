from tests.conftest import auth_headers


def test_registration_login_refresh_and_password_reset(client):
    # Register new customer
    r = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Customer One",
            "email": "cust1@test.local",
            "password": "StrongPassword123!",
            "phone": "+91-9876543210",
            "city": "Mumbai",
            "country": "India",
        },
    )
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "customer"

    # Login
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "cust1@test.local", "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200
    data = login_res.json()
    access = data["access_token"]
    refresh = data["refresh_token"]

    # Refresh token rotation
    ref_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref_res.status_code == 200
    new_refresh = ref_res.json()["refresh_token"]
    assert new_refresh != refresh

    # Reuse old rotated refresh token -> rejected
    reuse_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert reuse_res.status_code == 401

    # Forgot & Reset password
    fp = client.post("/api/v1/auth/forgot-password", json={"email": "cust1@test.local"})
    assert fp.status_code == 200
    reset_tok = fp.json()["local_reset_token"]
    rp = client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tok, "new_password": "NewStrongPassword456!"},
    )
    assert rp.status_code == 200

    # Verify new password works
    login2 = client.post(
        "/api/v1/auth/login",
        json={"email": "cust1@test.local", "password": "NewStrongPassword456!"},
    )
    assert login2.status_code == 200


def test_failed_login_lockout_and_rbac_isolation(client, staff_tokens):
    # Register two customers for isolation check
    for idx in (2, 3):
        client.post(
            "/api/v1/auth/register",
            json={
                "full_name": f"Cust {idx}",
                "email": f"cust{idx}@test.local",
                "password": "Password123!",
                "phone": "+91-9999900000",
                "city": "Pune",
                "country": "India",
            },
        )

    c2_login = client.post("/api/v1/auth/login", json={"email": "cust2@test.local", "password": "Password123!"})
    c3_login = client.post("/api/v1/auth/login", json={"email": "cust3@test.local", "password": "Password123!"})
    c2_tok = c2_login.json()["access_token"]
    c3_tok = c3_login.json()["access_token"]

    # Cust 2 creates account
    acc2 = client.post(
        "/api/v1/accounts",
        json={"account_type": "savings", "initial_deposit": "10000.00"},
        headers=auth_headers(c2_tok),
    )
    assert acc2.status_code == 201
    acc2_id = acc2.json()["id"]

    # Cust 3 cannot inspect Cust 2's account
    forbidden = client.get(f"/api/v1/accounts/{acc2_id}", headers=auth_headers(c3_tok))
    assert forbidden.status_code == 403

    # Customer cannot access staff/admin routes
    assert client.get("/api/v1/users", headers=auth_headers(c2_tok)).status_code == 403
    assert client.get("/api/v1/fraud-rules", headers=auth_headers(c2_tok)).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=auth_headers(c2_tok)).status_code == 403

    # Analyst cannot create users or approve requests
    assert client.get("/api/v1/users", headers=auth_headers(staff_tokens["fraud_analyst"])).status_code == 403

    # Lockout after 5 failed attempts on cust3
    for _ in range(5):
        res = client.post("/api/v1/auth/login", json={"email": "cust3@test.local", "password": "WrongPassword!"})
        assert res.status_code == 401
    locked = client.post("/api/v1/auth/login", json={"email": "cust3@test.local", "password": "Password123!"})
    assert locked.status_code == 423

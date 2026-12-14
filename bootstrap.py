from sqlalchemy.orm import Session
from app.models.auth import Permission, Role, RolePermission
from app.models.fraud import FraudRule, FraudRuleVersion, Watchlist
from app.models.system import SystemSetting

DEFAULT_ROLES = [
    ("admin", "System Administrator with full governance, rules, and user access"),
    ("fraud_analyst", "Fraud Analyst investigating alerts, cases, and evidence"),
    ("fraud_manager", "Fraud Manager supervising analysts and approving sensitive actions"),
    ("customer", "Retail or commercial banking customer with self-service access"),
]

DEFAULT_PERMISSIONS = [
    "users:manage",
    "rules:manage",
    "settings:manage",
    "transactions:read_all",
    "transactions:create",
    "alerts:read",
    "alerts:assign",
    "cases:manage",
    "approvals:request",
    "approvals:decide",
    "reports:export",
    "audit:read",
    "simulation:run",
    "imports:run",
]

ROLE_PERMS_MAP = {
    "admin": DEFAULT_PERMISSIONS,
    "fraud_manager": [
        "transactions:read_all",
        "alerts:read",
        "alerts:assign",
        "cases:manage",
        "approvals:decide",
        "reports:export",
        "audit:read",
    ],
    "fraud_analyst": [
        "transactions:read_all",
        "alerts:read",
        "cases:manage",
        "approvals:request",
        "reports:export",
    ],
    "customer": ["transactions:create"],
}

DEFAULT_FRAUD_RULES = [
    {
        "rule_code": "HIGH_VALUE_TXN",
        "name": "High-value transaction",
        "category": "amount",
        "description": "Flags single transactions exceeding the configured monetary threshold (default ₹50,000).",
        "threshold_config": {"threshold_minor": 5000000},
        "weight": 25,
        "severity": "high",
    },
    {
        "rule_code": "UNUSUAL_AMOUNT",
        "name": "Unusual transaction amount",
        "category": "amount",
        "description": "Detects statistical outliers against customer historical mean/median using Z-score and IQR.",
        "threshold_config": {"z_score_threshold": 2.5, "iqr_multiplier": 1.5, "min_history": 3},
        "weight": 20,
        "severity": "medium",
    },
    {
        "rule_code": "TXN_VELOCITY",
        "name": "Transaction velocity",
        "category": "velocity",
        "description": "Detects abnormally high transaction counts within a short configurable time window.",
        "threshold_config": {"max_txns_window": 4, "window_minutes": 15},
        "weight": 20,
        "severity": "high",
    },
    {
        "rule_code": "RAPID_REPEATED_PAYMENTS",
        "name": "Rapid repeated payments",
        "category": "velocity",
        "description": "Identifies repeated payments of similar amounts within minutes.",
        "threshold_config": {"min_repeats": 2, "window_minutes": 10, "amount_tolerance_pct": 10},
        "weight": 22,
        "severity": "high",
    },
    {
        "rule_code": "UNUSUAL_LOCATION",
        "name": "Unusual transaction location",
        "category": "location",
        "description": "Flags transactions originating far from the customer's known trusted locations.",
        "threshold_config": {"distance_km_threshold": 500},
        "weight": 22,
        "severity": "medium",
    },
    {
        "rule_code": "IMPOSSIBLE_TRAVEL",
        "name": "Impossible travel",
        "category": "location",
        "description": "Computes Haversine distance and travel speed between consecutive transactions.",
        "threshold_config": {"max_speed_kmh": 900, "min_distance_km": 150},
        "weight": 28,
        "severity": "critical",
    },
    {
        "rule_code": "NEW_UNRECOGNISED_DEVICE",
        "name": "New or unrecognised device",
        "category": "device",
        "description": "Identifies transactions initiated from an unknown or untrusted device identifier.",
        "threshold_config": {"require_trusted": True},
        "weight": 20,
        "severity": "medium",
    },
    {
        "rule_code": "UNUSUAL_TIME",
        "name": "Unusual transaction time",
        "category": "pattern",
        "description": "Flags activity occurring during atypical late-night hours compared to customer baseline.",
        "threshold_config": {"odd_hours_start": 0, "odd_hours_end": 5, "min_history": 4},
        "weight": 12,
        "severity": "low",
    },
    {
        "rule_code": "SUSPICIOUS_MERCHANT_CATEGORY",
        "name": "Suspicious merchant category",
        "category": "entity",
        "description": "Evaluates transactions against configured elevated-risk merchant categories.",
        "threshold_config": {
            "high_risk_categories": [
                "gambling",
                "crypto_exchange",
                "wire_remittance",
                "adult_services",
                "prepaid_cards",
            ]
        },
        "weight": 18,
        "severity": "high",
    },
    {
        "rule_code": "BLACKLISTED_ENTITY",
        "name": "Blacklisted entity",
        "category": "entity",
        "description": "Matches merchants, recipient accounts, devices, and IPs against active watchlists.",
        "threshold_config": {
            "check_merchant": True,
            "check_account": True,
            "check_device": True,
            "check_ip": True,
        },
        "weight": 40,
        "severity": "critical",
    },
    {
        "rule_code": "DUPLICATE_TXN",
        "name": "Duplicate transaction",
        "category": "pattern",
        "description": "Detects near-duplicate transactions by amount and recipient within a tight window.",
        "threshold_config": {"window_minutes": 5},
        "weight": 15,
        "severity": "medium",
    },
    {
        "rule_code": "DAILY_SPENDING_LIMIT",
        "name": "Daily spending limit",
        "category": "amount",
        "description": "Flags transactions approaching or exceeding configured daily spending limits.",
        "threshold_config": {"warning_pct": 85, "exceed_pct": 100},
        "weight": 20,
        "severity": "high",
    },
    {
        "rule_code": "DORMANT_ACCOUNT_ACTIVITY",
        "name": "Dormant account activity",
        "category": "account",
        "description": "Detects sudden high-value activity on accounts inactive for an extended period.",
        "threshold_config": {"dormant_days": 60, "min_amount_minor": 500000},
        "weight": 18,
        "severity": "medium",
    },
    {
        "rule_code": "MULTIPLE_FAILED_TXNS",
        "name": "Multiple failed transactions",
        "category": "pattern",
        "description": "Detects patterns of repeated failed attempts preceding a transaction.",
        "threshold_config": {"min_failed_count": 3, "window_hours": 24},
        "weight": 20,
        "severity": "high",
    },
    {
        "rule_code": "RAPID_FUND_MOVEMENT",
        "name": "Rapid fund movement",
        "category": "velocity",
        "description": "Flags rapid outbound transfers shortly after receiving incoming deposits or credits.",
        "threshold_config": {"window_minutes": 45, "outflow_ratio_pct": 75},
        "weight": 24,
        "severity": "high",
    },
    {
        "rule_code": "UNUSUAL_RECIPIENT",
        "name": "Unusual recipient activity",
        "category": "pattern",
        "description": "Flags large transfers sent to a first-time or unverified recipient.",
        "threshold_config": {"new_recipient_high_amount_minor": 2000000},
        "weight": 15,
        "severity": "medium",
    },
    {
        "rule_code": "TXN_FREQUENCY_DEVIATION",
        "name": "Transaction frequency deviation",
        "category": "velocity",
        "description": "Compares today's transaction count against the customer's historical daily average.",
        "threshold_config": {"multiplier": 3.0, "min_baseline_days": 2},
        "weight": 16,
        "severity": "medium",
    },
    {
        "rule_code": "ACCOUNT_RESTRICTION_VIOLATION",
        "name": "Account restriction violation",
        "category": "account",
        "description": "Detects transaction attempts against suspended, frozen, or restricted accounts.",
        "threshold_config": {"block_statuses": ["frozen", "suspended", "closed"]},
        "weight": 35,
        "severity": "critical",
    },
]

DEFAULT_SETTINGS = {
    "risk_thresholds": {"low_max": 29, "medium_max": 59, "high_max": 79, "critical_min": 80},
    "category_caps": {
        "amount": 40,
        "velocity": 40,
        "location": 35,
        "device": 25,
        "pattern": 35,
        "entity": 45,
        "account": 40,
    },
    "sla_hours": {"critical": 4, "high": 12, "medium": 24, "low": 48},
    "auto_assign_alerts": {"enabled": True},
    "critical_rule_requires_approval": {"enabled": False},
}


def ensure_bootstrap_data(db: Session) -> None:
    # 1. Roles
    role_map: dict[str, Role] = {}
    for name, desc in DEFAULT_ROLES:
        r = db.query(Role).filter(Role.name == name).first()
        if not r:
            r = Role(name=name, description=desc)
            db.add(r)
            db.flush()
        role_map[name] = r

    # 2. Permissions
    perm_map: dict[str, Permission] = {}
    for code in DEFAULT_PERMISSIONS:
        p = db.query(Permission).filter(Permission.code == code).first()
        if not p:
            p = Permission(code=code, description=code.replace(":", " "))
            db.add(p)
            db.flush()
        perm_map[code] = p

    for role_name, perms in ROLE_PERMS_MAP.items():
        role = role_map[role_name]
        for code in perms:
            perm = perm_map[code]
            exists = (
                db.query(RolePermission)
                .filter(RolePermission.role_id == role.id, RolePermission.permission_id == perm.id)
                .first()
            )
            if not exists:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))

    # 3. 18 Fraud Rules
    for r_data in DEFAULT_FRAUD_RULES:
        existing = db.query(FraudRule).filter(FraudRule.rule_code == r_data["rule_code"]).first()
        if not existing:
            rule = FraudRule(
                rule_code=r_data["rule_code"],
                name=r_data["name"],
                category=r_data["category"],
                description=r_data["description"],
                threshold_config=r_data["threshold_config"],
                weight=r_data["weight"],
                severity=r_data["severity"],
                enabled=True,
                version=1,
            )
            db.add(rule)
            db.flush()
            db.add(
                FraudRuleVersion(
                    rule_id=rule.id,
                    version=1,
                    threshold_config=rule.threshold_config,
                    weight=rule.weight,
                    severity=rule.severity,
                    enabled=rule.enabled,
                    change_reason="Initial rule configuration",
                )
            )

    # 4. System Settings
    for key, val in DEFAULT_SETTINGS.items():
        s = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if not s:
            db.add(SystemSetting(key=key, value=val, description=f"Default {key} setting"))

    # 5. Default Watchlist
    wl = db.query(Watchlist).filter(Watchlist.name == "Global Fraud Blacklist").first()
    if not wl:
        db.add(
            Watchlist(
                name="Global Fraud Blacklist",
                list_type="blacklist",
                description="Locally maintained watchlist of known fraudulent accounts, merchants, devices, and IPs",
                is_active=True,
            )
        )

    db.commit()

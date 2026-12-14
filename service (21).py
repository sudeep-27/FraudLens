from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.auth.router import CITY_COORDS
from app.core.bootstrap import DEFAULT_SETTINGS
from app.core.exceptions import AppException
from app.core.security import from_minor_units, sanitize_text, to_minor_units
from app.fraud_detection.engine import evaluate_transaction_risk
from app.models.auth import Role, User
from app.models.customer import Account, Customer, Device, Merchant, TrustedLocation
from app.models.investigation import AlertAssignment, AlertHistory, FraudAlert
from app.models.system import SystemSetting
from app.models.transaction import LedgerEntry, Transaction
from app.notifications.service import create_notification, notify_roles
from app.transactions.realtime import monitor_hub


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _next_txn_ref(db: Session, year: int) -> str:
    cnt = db.query(Transaction).count() + 1
    ref = f"TXN-{year}-{cnt:06d}"
    while db.query(Transaction).filter(Transaction.transaction_ref == ref).first():
        cnt += 1
        ref = f"TXN-{year}-{cnt:06d}"
    return ref


def _next_alert_code(db: Session, year: int) -> str:
    cnt = db.query(FraudAlert).count() + 1
    code = f"ALT-{year}-{cnt:05d}"
    while db.query(FraudAlert).filter(FraudAlert.alert_code == code).first():
        cnt += 1
        code = f"ALT-{year}-{cnt:05d}"
    return code


def _select_least_loaded_analyst(db: Session) -> Optional[User]:
    analysts = (
        db.query(User)
        .join(Role, User.role_id == Role.id)
        .filter(Role.name == "fraud_analyst", User.is_active.is_(True))
        .all()
    )
    if not analysts:
        return None
    open_statuses = ["new", "assigned", "under_investigation", "awaiting_customer_confirmation"]
    counts = dict(
        db.query(FraudAlert.assigned_analyst_id, func.count(FraudAlert.id))
        .filter(FraudAlert.status.in_(open_statuses), FraudAlert.assigned_analyst_id.isnot(None))
        .group_by(FraudAlert.assigned_analyst_id)
        .all()
    )
    return min(analysts, key=lambda a: counts.get(a.id, 0))


def _create_alert_if_needed(
    db: Session,
    txn: Transaction,
    risk_score: int,
    risk_level: str,
    triggered_rules: list,
) -> Optional[FraudAlert]:
    if risk_level == "low":
        return None
    # Duplicate alert prevention
    existing = db.query(FraudAlert).filter(FraudAlert.transaction_id == txn.id).first()
    if existing:
        return existing

    sla_row = db.query(SystemSetting).filter(SystemSetting.key == "sla_hours").first()
    sla_cfg = sla_row.value if sla_row else DEFAULT_SETTINGS["sla_hours"]
    hours = int(sla_cfg.get(risk_level, 24))
    now = datetime.now(timezone.utc)

    auto_row = db.query(SystemSetting).filter(SystemSetting.key == "auto_assign_alerts").first()
    auto_enabled = bool((auto_row.value if auto_row else DEFAULT_SETTINGS["auto_assign_alerts"]).get("enabled", True))
    analyst = _select_least_loaded_analyst(db) if auto_enabled else None

    alert = FraudAlert(
        alert_code=_next_alert_code(db, now.year),
        transaction_id=txn.id,
        customer_id=txn.customer_id,
        alert_category="critical_hold" if risk_level == "critical" else ("fraud_review" if risk_level == "high" else "monitoring"),
        risk_score=risk_score,
        severity=risk_level,
        triggered_rules=triggered_rules,
        assigned_analyst_id=analyst.id if analyst else None,
        deadline_at=now + timedelta(hours=hours),
        status="assigned" if analyst else "new",
    )
    db.add(alert)
    db.flush()

    db.add(
        AlertHistory(
            alert_id=alert.id,
            action="alert_created",
            new_status=alert.status,
            details=f"Automatically generated for {risk_level} risk score ({risk_score}/100).",
        )
    )
    if analyst:
        db.add(
            AlertAssignment(
                alert_id=alert.id,
                analyst_id=analyst.id,
                assignment_type="auto",
                reason="Automatic workload-balanced assignment",
            )
        )
        create_notification(
            db,
            user_id=analyst.id,
            category="new_alert",
            title=f"New {risk_level.upper()} Fraud Alert {alert.alert_code}",
            message=f"Transaction {txn.transaction_ref} scored {risk_score}/100 and was assigned to you.",
            severity=risk_level if risk_level in ("high", "critical") else "warning",
            resource_type="alert",
            resource_id=alert.id,
        )

    if risk_level == "critical":
        notify_roles(
            db,
            roles=["fraud_manager", "admin"],
            category="critical_transaction",
            title=f"Critical Transaction On Hold: {txn.transaction_ref}",
            message=f"Amount {txn.currency} {from_minor_units(txn.amount_minor)} scored {risk_score}/100.",
            severity="critical",
            resource_type="transaction",
            resource_id=txn.id,
        )
    return alert


def process_transaction(
    db: Session,
    *,
    actor_user: Optional[User],
    sender_account_id: str,
    amount: Decimal,
    transaction_type: str,
    payment_method: str,
    recipient_account_number: Optional[str] = None,
    recipient_name: Optional[str] = None,
    merchant_id: Optional[str] = None,
    merchant_category: str = "general",
    location_city: Optional[str] = None,
    location_country: str = "India",
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    device_identifier: Optional[str] = None,
    ip_address: Optional[str] = None,
    description: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    transaction_timestamp: Optional[datetime] = None,
    is_simulated: bool = False,
    synthetic_label: Optional[str] = None,
    allow_fail_record: bool = False,
) -> dict:
    # 1. Idempotency check
    if idempotency_key:
        existing_txn = db.query(Transaction).filter(Transaction.idempotency_key == idempotency_key).first()
        if existing_txn:
            alert = db.query(FraudAlert).filter(FraudAlert.transaction_id == existing_txn.id).first()
            return {"transaction": existing_txn, "alert": alert, "idempotent_replay": True}

    account = db.query(Account).filter(Account.id == sender_account_id).first()
    if not account:
        raise AppException(404, "Sender account not found", "ACCOUNT_NOT_FOUND")

    customer = db.query(Customer).filter(Customer.id == account.customer_id).first()
    if not customer:
        raise AppException(404, "Customer not found", "CUSTOMER_NOT_FOUND")

    amount_minor = to_minor_units(amount)
    if amount_minor <= 0:
        raise AppException(400, "Transaction amount must be greater than zero", "INVALID_AMOUNT")

    merchant: Optional[Merchant] = None
    if merchant_id:
        merchant = db.query(Merchant).filter(Merchant.id == merchant_id).first()
        if merchant and merchant_category == "general":
            merchant_category = merchant.category

    recipient_account: Optional[Account] = None
    if recipient_account_number:
        recipient_account = db.query(Account).filter(Account.account_number == recipient_account_number).first()
        if recipient_account and recipient_account.id == account.id and transaction_type != "deposit":
            raise AppException(400, "Cannot transfer to the same account", "SAME_ACCOUNT_TRANSFER")

    ts = _ensure_utc(transaction_timestamp) if transaction_timestamp else datetime.now(timezone.utc)
    city = sanitize_text(location_city) or customer.city
    if latitude is None or longitude is None:
        coords = CITY_COORDS.get(city.lower(), (19.0760, 72.8777))
        latitude, longitude = coords

    txn = Transaction(
        transaction_ref=_next_txn_ref(db, ts.year),
        idempotency_key=idempotency_key,
        customer_id=customer.id,
        sender_account_id=account.id,
        recipient_account_id=recipient_account.id if recipient_account else None,
        recipient_account_number=sanitize_text(recipient_account_number),
        recipient_name=sanitize_text(recipient_name) or (merchant.name if merchant else None),
        merchant_id=merchant.id if merchant else None,
        amount_minor=amount_minor,
        currency=account.currency,
        transaction_type=transaction_type,
        payment_method=payment_method,
        merchant_category=merchant_category.strip().lower(),
        transaction_timestamp=ts,
        location_city=city,
        location_country=sanitize_text(location_country) or customer.country,
        latitude=latitude,
        longitude=longitude,
        device_identifier=sanitize_text(device_identifier),
        ip_address=ip_address,
        status="processing",
        description=sanitize_text(description),
        is_simulated=is_simulated,
        synthetic_label=synthetic_label,
    )
    db.add(txn)
    db.flush()

    # Check pre-conditions (account restriction / balance / per-txn limit)
    is_deposit = transaction_type == "deposit"
    today_str = ts.strftime("%Y-%m-%d")
    if account.daily_spent_date != today_str:
        account.daily_spent_minor = 0
        account.daily_spent_date = today_str

    failure_msg: Optional[str] = None
    if account.status != "active" or customer.status in ("suspended", "closed"):
        failure_msg = f"Account or customer status is {account.status}/{customer.status}"
    elif not is_deposit and amount_minor > account.available_balance_minor:
        failure_msg = "Insufficient available balance"
    elif not is_deposit and amount_minor > account.per_txn_limit_minor:
        failure_msg = f"Exceeds per-transaction limit of {account.currency} {from_minor_units(account.per_txn_limit_minor)}"
    elif not is_deposit and (account.daily_spent_minor + amount_minor) > account.daily_limit_minor:
        failure_msg = f"Exceeds daily spending limit of {account.currency} {from_minor_units(account.daily_limit_minor)}"

    # Always run fraud evaluation so restricted/limit attempts are scored & recorded!
    assessment = evaluate_transaction_risk(db, txn, account, customer, merchant)

    if failure_msg:
        txn.status = "blocked" if account.status != "active" else "failed"
        txn.failure_reason = failure_msg
        alert = _create_alert_if_needed(
            db, txn, assessment.risk_score, assessment.risk_level, txn.triggered_rules_summary
        )
        record_audit_log(
            db,
            action="TRANSACTION_FAILED_OR_BLOCKED",
            resource_type="transaction",
            resource_id=txn.id,
            user_id=actor_user.id if actor_user else None,
            user_email=actor_user.email if actor_user else None,
            updated_values={"status": txn.status, "reason": failure_msg, "risk_score": assessment.risk_score},
            ip_address=ip_address,
        )
        db.commit()
        if not allow_fail_record:
            raise AppException(400, failure_msg, "TRANSACTION_REJECTED")
        _publish_realtime(txn, alert)
        return {"transaction": txn, "assessment": assessment, "alert": alert, "idempotent_replay": False}

    # Atomic balance & ledger execution according to risk policy
    if assessment.risk_level == "critical":
        txn.status = "on_hold"
        if not is_deposit:
            account.available_balance_minor -= amount_minor
            db.add(
                LedgerEntry(
                    transaction_id=txn.id,
                    account_id=account.id,
                    entry_type="hold",
                    amount_minor=amount_minor,
                    balance_after_minor=account.available_balance_minor,
                    currency=account.currency,
                    description=f"Fraud risk hold for {txn.transaction_ref} (score {assessment.risk_score})",
                )
            )
    else:
        if assessment.risk_level == "high":
            txn.status = "under_review"
        else:
            txn.status = "completed"

        if is_deposit:
            account.balance_minor += amount_minor
            account.available_balance_minor += amount_minor
            db.add(
                LedgerEntry(
                    transaction_id=txn.id,
                    account_id=account.id,
                    entry_type="credit",
                    amount_minor=amount_minor,
                    balance_after_minor=account.balance_minor,
                    currency=account.currency,
                    description=f"Deposit {txn.transaction_ref}",
                )
            )
        else:
            account.balance_minor -= amount_minor
            account.available_balance_minor -= amount_minor
            account.daily_spent_minor += amount_minor
            db.add(
                LedgerEntry(
                    transaction_id=txn.id,
                    account_id=account.id,
                    entry_type="debit",
                    amount_minor=amount_minor,
                    balance_after_minor=account.balance_minor,
                    currency=account.currency,
                    description=f"{transaction_type} {txn.transaction_ref}",
                )
            )
            if recipient_account and recipient_account.status == "active":
                recipient_account.balance_minor += amount_minor
                recipient_account.available_balance_minor += amount_minor
                recipient_account.last_activity_at = ts
                db.add(
                    LedgerEntry(
                        transaction_id=txn.id,
                        account_id=recipient_account.id,
                        entry_type="credit",
                        amount_minor=amount_minor,
                        balance_after_minor=recipient_account.balance_minor,
                        currency=recipient_account.currency,
                        description=f"Transfer received {txn.transaction_ref} from {account.account_number}",
                    )
                )

    account.last_activity_at = ts

    # Enroll device/location only on low risk so suspicious attempts don't pollute trust baseline
    if assessment.risk_level == "low":
        if txn.device_identifier:
            dev = (
                db.query(Device)
                .filter(Device.customer_id == customer.id, Device.device_identifier == txn.device_identifier)
                .first()
            )
            if not dev:
                has_any = db.query(Device).filter(Device.customer_id == customer.id).count()
                if has_any == 0:
                    db.add(
                        Device(
                            customer_id=customer.id,
                            device_identifier=txn.device_identifier,
                            device_name=txn.device_identifier,
                            is_trusted=True,
                        )
                    )
            else:
                dev.last_seen_at = ts
        loc = (
            db.query(TrustedLocation)
            .filter(TrustedLocation.customer_id == customer.id, TrustedLocation.city == city)
            .first()
        )
        if loc:
            loc.usage_count += 1

    alert = _create_alert_if_needed(
        db, txn, assessment.risk_score, assessment.risk_level, txn.triggered_rules_summary
    )

    if customer.user_id and assessment.risk_level in ("high", "critical"):
        create_notification(
            db,
            user_id=customer.user_id,
            category="critical_transaction",
            title=f"Transaction {txn.transaction_ref} flagged ({assessment.risk_level})",
            message=(
                f"Your {transaction_type.replace('_', ' ')} of {txn.currency} {from_minor_units(txn.amount_minor)} "
                f"is currently {txn.status.replace('_', ' ')}."
            ),
            severity=assessment.risk_level,
            resource_type="transaction",
            resource_id=txn.id,
        )

    record_audit_log(
        db,
        action="TRANSACTION_CREATED",
        resource_type="transaction",
        resource_id=txn.id,
        user_id=actor_user.id if actor_user else None,
        user_email=actor_user.email if actor_user else None,
        updated_values={
            "transaction_ref": txn.transaction_ref,
            "amount": str(from_minor_units(txn.amount_minor)),
            "status": txn.status,
            "risk_score": assessment.risk_score,
            "risk_level": assessment.risk_level,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(txn)
    _publish_realtime(txn, alert)
    return {"transaction": txn, "assessment": assessment, "alert": alert, "idempotent_replay": False}


def _publish_realtime(txn: Transaction, alert: Optional[FraudAlert]) -> None:
    monitor_hub.publish_sync(
        {
            "event": "transaction_processed",
            "transaction_id": txn.id,
            "transaction_ref": txn.transaction_ref,
            "amount": str(from_minor_units(txn.amount_minor)),
            "currency": txn.currency,
            "transaction_type": txn.transaction_type,
            "status": txn.status,
            "risk_score": txn.risk_score,
            "risk_level": txn.risk_level,
            "location_city": txn.location_city,
            "alert_id": alert.id if alert else None,
            "alert_code": alert.alert_code if alert else None,
            "timestamp": txn.transaction_timestamp.isoformat(),
        }
    )


def reverse_transaction_atomic(
    db: Session,
    txn: Transaction,
    actor_user: User,
    reason: str,
) -> Transaction:
    if txn.status == "reversed":
        raise AppException(400, "Transaction has already been reversed", "ALREADY_REVERSED")
    if txn.status in ("failed", "blocked"):
        raise AppException(400, "Failed or blocked transactions cannot be reversed", "INVALID_REVERSAL")

    account = db.query(Account).filter(Account.id == txn.sender_account_id).first()
    if not account:
        raise AppException(404, "Sender account not found", "ACCOUNT_NOT_FOUND")

    prev_status = txn.status
    if prev_status == "on_hold":
        # Release hold back to available balance
        if txn.transaction_type != "deposit":
            account.available_balance_minor += txn.amount_minor
            db.add(
                LedgerEntry(
                    transaction_id=txn.id,
                    account_id=account.id,
                    entry_type="release",
                    amount_minor=txn.amount_minor,
                    balance_after_minor=account.available_balance_minor,
                    currency=account.currency,
                    description=f"Hold released and reversed for {txn.transaction_ref}: {reason}",
                )
            )
    else:
        # Reverse debit/credit
        if txn.transaction_type == "deposit":
            if account.balance_minor < txn.amount_minor:
                raise AppException(400, "Insufficient balance to reverse deposit", "INSUFFICIENT_BALANCE")
            account.balance_minor -= txn.amount_minor
            account.available_balance_minor = max(0, account.available_balance_minor - txn.amount_minor)
            db.add(
                LedgerEntry(
                    transaction_id=txn.id,
                    account_id=account.id,
                    entry_type="reversal_debit",
                    amount_minor=txn.amount_minor,
                    balance_after_minor=account.balance_minor,
                    currency=account.currency,
                    description=f"Deposit reversal {txn.transaction_ref}: {reason}",
                )
            )
        else:
            account.balance_minor += txn.amount_minor
            account.available_balance_minor += txn.amount_minor
            db.add(
                LedgerEntry(
                    transaction_id=txn.id,
                    account_id=account.id,
                    entry_type="reversal_credit",
                    amount_minor=txn.amount_minor,
                    balance_after_minor=account.balance_minor,
                    currency=account.currency,
                    description=f"Reversal credit for {txn.transaction_ref}: {reason}",
                )
            )
            if txn.recipient_account_id:
                rec = db.query(Account).filter(Account.id == txn.recipient_account_id).first()
                if rec and rec.balance_minor >= txn.amount_minor:
                    rec.balance_minor -= txn.amount_minor
                    rec.available_balance_minor = max(0, rec.available_balance_minor - txn.amount_minor)
                    db.add(
                        LedgerEntry(
                            transaction_id=txn.id,
                            account_id=rec.id,
                            entry_type="reversal_debit",
                            amount_minor=txn.amount_minor,
                            balance_after_minor=rec.balance_minor,
                            currency=rec.currency,
                            description=f"Reversal debit for {txn.transaction_ref}: {reason}",
                        )
                    )

    txn.status = "reversed"
    customer = db.query(Customer).filter(Customer.id == txn.customer_id).first()
    if customer and customer.user_id:
        create_notification(
            db,
            user_id=customer.user_id,
            category="approval_decision",
            title=f"Transaction {txn.transaction_ref} reversed",
            message=f"Amount {txn.currency} {from_minor_units(txn.amount_minor)} has been reversed. Reason: {reason}",
            severity="info",
            resource_type="transaction",
            resource_id=txn.id,
        )
    record_audit_log(
        db,
        action="TRANSACTION_REVERSED",
        resource_type="transaction",
        resource_id=txn.id,
        user_id=actor_user.id,
        user_email=actor_user.email,
        previous_values={"status": prev_status},
        updated_values={"status": "reversed", "reason": reason},
    )
    db.flush()
    return txn

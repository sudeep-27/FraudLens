from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import get_current_user, get_customer_for_user, require_roles
from app.core.exceptions import AppException
from app.core.security import from_minor_units, sanitize_text, to_minor_units
from app.models.auth import User
from app.models.customer import Account, Customer
from app.models.transaction import LedgerEntry
from app.notifications.service import create_notification

router = APIRouter(prefix="/accounts", tags=["Accounts"])


class CreateAccountRequest(BaseModel):
    customer_id: Optional[str] = None
    account_type: str = Field(default="savings", pattern="^(savings|checking|current|business)$")
    currency: str = Field(default="INR", pattern="^(INR|USD|EUR|GBP)$")
    initial_deposit: Decimal = Field(default=Decimal("25000.00"), ge=Decimal("0.00"), le=Decimal("10000000.00"))
    daily_limit: Decimal = Field(default=Decimal("200000.00"), gt=Decimal("0.00"))
    per_txn_limit: Decimal = Field(default=Decimal("100000.00"), gt=Decimal("0.00"))


class AccountStatusUpdateRequest(BaseModel):
    status: str = Field(pattern="^(active|frozen|suspended|closed)$")
    reason: str = Field(min_length=3, max_length=255)


class AccountLimitsUpdateRequest(BaseModel):
    daily_limit: Decimal = Field(gt=Decimal("0.00"))
    per_txn_limit: Decimal = Field(gt=Decimal("0.00"))


def _serialize_account(a: Account, customer: Optional[Customer] = None) -> dict:
    return {
        "id": a.id,
        "account_number": a.account_number,
        "customer_id": a.customer_id,
        "customer_name": customer.full_name if customer else None,
        "customer_code": customer.customer_code if customer else None,
        "account_type": a.account_type,
        "currency": a.currency,
        "balance": str(from_minor_units(a.balance_minor)),
        "available_balance": str(from_minor_units(a.available_balance_minor)),
        "daily_limit": str(from_minor_units(a.daily_limit_minor)),
        "per_txn_limit": str(from_minor_units(a.per_txn_limit_minor)),
        "daily_spent": str(from_minor_units(a.daily_spent_minor)),
        "daily_spent_date": a.daily_spent_date,
        "status": a.status,
        "restriction_reason": a.restriction_reason,
        "opened_at": a.opened_at.isoformat(),
        "last_activity_at": a.last_activity_at.isoformat() if a.last_activity_at else None,
    }


@router.get("")
def list_accounts(
    customer_id: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Account)
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        if not my_cust:
            return {"total": 0, "page": page, "page_size": page_size, "items": []}
        q = q.filter(Account.customer_id == my_cust.id)
    else:
        if customer_id:
            q = q.filter(Account.customer_id == customer_id)
        if status_filter:
            q = q.filter(Account.status == status_filter)
        if search:
            like = f"%{search}%"
            q = q.filter(Account.account_number.ilike(like))

    total = q.count()
    accounts = q.order_by(desc(Account.created_at)).offset((page - 1) * page_size).limit(page_size).all()
    cust_ids = list({a.customer_id for a in accounts})
    cust_map = {c.id: c for c in db.query(Customer).filter(Customer.id.in_(cust_ids)).all()} if cust_ids else {}
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_account(a, cust_map.get(a.customer_id)) for a in accounts],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_account(
    body: CreateAccountRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_name = current_user.role.name
    if role_name == "customer":
        customer = get_customer_for_user(db, current_user)
        if not customer:
            raise AppException(400, "Customer profile not found", "NO_CUSTOMER_PROFILE")
        # Cap self-service simulated starter deposit to ₹100,000
        if body.initial_deposit > Decimal("100000.00"):
            raise AppException(400, "Customer self-service opening deposit cannot exceed 100,000.00", "DEPOSIT_LIMIT")
    elif role_name in ("admin", "fraud_manager"):
        if not body.customer_id:
            raise AppException(400, "customer_id is required", "CUSTOMER_REQUIRED")
        customer = db.query(Customer).filter(Customer.id == body.customer_id).first()
        if not customer:
            raise AppException(404, "Customer not found", "NOT_FOUND")
    else:
        raise AppException(403, "Only administrators, managers, or the customer can open accounts", "FORBIDDEN")

    cnt = db.query(Account).count() + 1
    acct_num = f"FL-{10000000 + cnt}"
    while db.query(Account).filter(Account.account_number == acct_num).first():
        cnt += 1
        acct_num = f"FL-{10000000 + cnt}"

    init_minor = to_minor_units(body.initial_deposit)
    acct = Account(
        account_number=acct_num,
        customer_id=customer.id,
        account_type=body.account_type,
        currency=body.currency,
        balance_minor=init_minor,
        available_balance_minor=init_minor,
        daily_limit_minor=to_minor_units(body.daily_limit),
        per_txn_limit_minor=to_minor_units(body.per_txn_limit),
        status="active",
        last_activity_at=datetime.now(timezone.utc),
    )
    db.add(acct)
    db.flush()

    record_audit_log(
        db,
        action="ACCOUNT_CREATED",
        resource_type="account",
        resource_id=acct.id,
        user_id=current_user.id,
        user_email=current_user.email,
        updated_values={
            "account_number": acct.account_number,
            "customer_id": customer.id,
            "initial_deposit": str(body.initial_deposit),
        },
        ip_address=request.client.host if request.client else None,
    )
    if customer.user_id:
        create_notification(
            db,
            user_id=customer.user_id,
            category="account_restriction",
            title="New Synthetic Account Opened",
            message=f"Account {acct.account_number} ({acct.account_type}) is active with balance {acct.currency} {body.initial_deposit}.",
            severity="info",
            resource_type="account",
            resource_id=acct.id,
        )
    db.commit()
    db.refresh(acct)
    return _serialize_account(acct, customer)


@router.get("/{account_id}")
def get_account_detail(
    account_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    acct = db.query(Account).filter(Account.id == account_id).first()
    if not acct:
        raise AppException(404, "Account not found", "NOT_FOUND")
    customer = db.query(Customer).filter(Customer.id == acct.customer_id).first()
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        if not my_cust or acct.customer_id != my_cust.id:
            raise AppException(403, "Access denied to account", "FORBIDDEN")

    ledger = (
        db.query(LedgerEntry)
        .filter(LedgerEntry.account_id == acct.id)
        .order_by(desc(LedgerEntry.created_at))
        .limit(50)
        .all()
    )
    res = _serialize_account(acct, customer)
    res["ledger_entries"] = [
        {
            "id": le.id,
            "transaction_id": le.transaction_id,
            "entry_type": le.entry_type,
            "amount": str(from_minor_units(le.amount_minor)),
            "balance_after": str(from_minor_units(le.balance_after_minor)),
            "currency": le.currency,
            "description": le.description,
            "created_at": le.created_at.isoformat(),
        }
        for le in ledger
    ]
    return res


@router.patch("/{account_id}/status")
def update_account_status(
    account_id: str,
    body: AccountStatusUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    manager: User = Depends(require_roles("admin", "fraud_manager")),
):
    acct = db.query(Account).filter(Account.id == account_id).first()
    if not acct:
        raise AppException(404, "Account not found", "NOT_FOUND")
    prev = {"status": acct.status, "restriction_reason": acct.restriction_reason}
    acct.status = body.status
    acct.restriction_reason = None if body.status == "active" else sanitize_text(body.reason)

    customer = db.query(Customer).filter(Customer.id == acct.customer_id).first()
    if customer and customer.user_id:
        create_notification(
            db,
            user_id=customer.user_id,
            category="account_restriction",
            title=f"Account {acct.account_number} status updated to {acct.status}",
            message=f"Reason: {body.reason}",
            severity="high" if body.status in ("frozen", "suspended") else "info",
            resource_type="account",
            resource_id=acct.id,
        )

    record_audit_log(
        db,
        action="ACCOUNT_STATUS_CHANGED",
        resource_type="account",
        resource_id=acct.id,
        user_id=manager.id,
        user_email=manager.email,
        previous_values=prev,
        updated_values={"status": acct.status, "reason": body.reason},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(acct)
    return _serialize_account(acct, customer)


@router.patch("/{account_id}/limits")
def update_account_limits(
    account_id: str,
    body: AccountLimitsUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin", "fraud_manager")),
):
    acct = db.query(Account).filter(Account.id == account_id).first()
    if not acct:
        raise AppException(404, "Account not found", "NOT_FOUND")
    prev = {
        "daily_limit": str(from_minor_units(acct.daily_limit_minor)),
        "per_txn_limit": str(from_minor_units(acct.per_txn_limit_minor)),
    }
    acct.daily_limit_minor = to_minor_units(body.daily_limit)
    acct.per_txn_limit_minor = to_minor_units(body.per_txn_limit)
    record_audit_log(
        db,
        action="ACCOUNT_LIMITS_UPDATED",
        resource_type="account",
        resource_id=acct.id,
        user_id=admin.id,
        user_email=admin.email,
        previous_values=prev,
        updated_values={"daily_limit": str(body.daily_limit), "per_txn_limit": str(body.per_txn_limit)},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(acct)
    customer = db.query(Customer).filter(Customer.id == acct.customer_id).first()
    return _serialize_account(acct, customer)

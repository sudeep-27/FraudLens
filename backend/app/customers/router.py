from typing import Optional
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.auth.router import CITY_COORDS
from app.auth.schemas import EmailAddress
from app.core.database import get_db
from app.core.deps import get_current_user, get_customer_for_user, require_roles
from app.core.exceptions import AppException
from app.core.security import from_minor_units, sanitize_text
from app.models.auth import User
from app.models.customer import Account, Customer, Device, TrustedLocation
from app.models.transaction import Transaction

router = APIRouter(prefix="/customers", tags=["Customers"])


class CustomerCreateRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailAddress
    phone: str = Field(min_length=6, max_length=30)
    city: str = Field(min_length=2, max_length=100)
    country: str = Field(default="India", min_length=2, max_length=100)
    risk_classification: str = Field(default="low", pattern="^(low|medium|high|critical)$")
    notes: Optional[str] = Field(default=None, max_length=1000)


class CustomerUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone: Optional[str] = Field(default=None, min_length=6, max_length=30)
    city: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    status: Optional[str] = Field(default=None, pattern="^(active|restricted|suspended|closed)$")
    risk_classification: Optional[str] = Field(default=None, pattern="^(low|medium|high|critical)$")
    notes: Optional[str] = Field(default=None, max_length=1000)


class DeviceCreateRequest(BaseModel):
    device_identifier: str = Field(min_length=3, max_length=120)
    device_name: Optional[str] = Field(default=None, max_length=120)
    device_type: str = Field(default="mobile", max_length=40)
    os_info: Optional[str] = Field(default=None, max_length=80)
    is_trusted: bool = True


def _serialize_customer(c: Customer, db: Session) -> dict:
    accounts = db.query(Account).filter(Account.customer_id == c.id).all()
    total_balance_minor = sum(a.balance_minor for a in accounts)
    txn_count = db.query(Transaction).filter(Transaction.customer_id == c.id).count()
    return {
        "id": c.id,
        "customer_code": c.customer_code,
        "user_id": c.user_id,
        "full_name": c.full_name,
        "email": c.email,
        "phone": c.phone,
        "city": c.city,
        "country": c.country,
        "status": c.status,
        "risk_classification": c.risk_classification,
        "fraud_history_count": c.fraud_history_count,
        "account_count": len(accounts),
        "total_balance": str(from_minor_units(total_balance_minor)),
        "transaction_count": txn_count,
        "notes": c.notes,
        "created_at": c.created_at.isoformat(),
    }


@router.get("")
def list_customers(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    risk: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Customer)
    if current_user.role.name == "customer":
        q = q.filter(Customer.user_id == current_user.id)
    else:
        if status_filter:
            q = q.filter(Customer.status == status_filter)
        if risk:
            q = q.filter(Customer.risk_classification == risk)
        if search:
            like = f"%{search}%"
            q = q.filter(
                (Customer.full_name.ilike(like))
                | (Customer.email.ilike(like))
                | (Customer.customer_code.ilike(like))
                | (Customer.city.ilike(like))
            )
    total = q.count()
    items = (
        q.order_by(desc(Customer.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_customer(c, db) for c in items],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_customer(
    body: CustomerCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles("admin", "fraud_manager")),
):
    email_norm = body.email.strip().lower()
    if db.query(Customer).filter(Customer.email == email_norm).first():
        raise AppException(409, "Customer with this email already exists", "CUSTOMER_EXISTS")

    cnt = db.query(Customer).count() + 1
    code = f"CUST-{cnt:05d}"
    while db.query(Customer).filter(Customer.customer_code == code).first():
        cnt += 1
        code = f"CUST-{cnt:05d}"

    c = Customer(
        customer_code=code,
        full_name=sanitize_text(body.full_name) or body.full_name,
        email=email_norm,
        phone=sanitize_text(body.phone) or body.phone,
        city=sanitize_text(body.city) or body.city,
        country=sanitize_text(body.country) or "India",
        risk_classification=body.risk_classification,
        notes=sanitize_text(body.notes),
    )
    db.add(c)
    db.flush()

    coords = CITY_COORDS.get(c.city.lower(), (19.0760, 72.8777))
    db.add(
        TrustedLocation(
            customer_id=c.id,
            city=c.city,
            country=c.country,
            latitude=coords[0],
            longitude=coords[1],
            is_primary=True,
            usage_count=1,
        )
    )
    record_audit_log(
        db,
        action="CUSTOMER_CREATED",
        resource_type="customer",
        resource_id=c.id,
        user_id=staff.id,
        user_email=staff.email,
        updated_values={"customer_code": c.customer_code, "email": c.email},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(c)
    return _serialize_customer(c, db)


@router.get("/{customer_id}")
def get_customer_detail(
    customer_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise AppException(404, "Customer not found", "NOT_FOUND")
    if current_user.role.name == "customer" and c.user_id != current_user.id:
        raise AppException(403, "Access denied to customer profile", "FORBIDDEN")

    accounts = db.query(Account).filter(Account.customer_id == c.id).all()
    devices = db.query(Device).filter(Device.customer_id == c.id).order_by(desc(Device.last_seen_at)).all()
    locations = (
        db.query(TrustedLocation)
        .filter(TrustedLocation.customer_id == c.id)
        .order_by(desc(TrustedLocation.is_primary), desc(TrustedLocation.usage_count))
        .all()
    )
    recent_txns = (
        db.query(Transaction)
        .filter(Transaction.customer_id == c.id)
        .order_by(desc(Transaction.transaction_timestamp))
        .limit(20)
        .all()
    )
    data = _serialize_customer(c, db)
    data["accounts"] = [
        {
            "id": a.id,
            "account_number": a.account_number,
            "account_type": a.account_type,
            "currency": a.currency,
            "balance": str(from_minor_units(a.balance_minor)),
            "available_balance": str(from_minor_units(a.available_balance_minor)),
            "daily_limit": str(from_minor_units(a.daily_limit_minor)),
            "per_txn_limit": str(from_minor_units(a.per_txn_limit_minor)),
            "status": a.status,
            "restriction_reason": a.restriction_reason,
            "opened_at": a.opened_at.isoformat(),
        }
        for a in accounts
    ]
    data["devices"] = [
        {
            "id": d.id,
            "device_identifier": d.device_identifier,
            "device_name": d.device_name,
            "device_type": d.device_type,
            "os_info": d.os_info,
            "is_trusted": d.is_trusted,
            "first_seen_at": d.first_seen_at.isoformat(),
            "last_seen_at": d.last_seen_at.isoformat(),
        }
        for d in devices
    ]
    data["trusted_locations"] = [
        {
            "id": l.id,
            "city": l.city,
            "country": l.country,
            "latitude": l.latitude,
            "longitude": l.longitude,
            "is_primary": l.is_primary,
            "usage_count": l.usage_count,
        }
        for l in locations
    ]
    data["recent_transactions"] = [
        {
            "id": t.id,
            "transaction_ref": t.transaction_ref,
            "amount": str(from_minor_units(t.amount_minor)),
            "currency": t.currency,
            "transaction_type": t.transaction_type,
            "status": t.status,
            "risk_score": t.risk_score,
            "risk_level": t.risk_level,
            "location_city": t.location_city,
            "transaction_timestamp": t.transaction_timestamp.isoformat(),
        }
        for t in recent_txns
    ]
    return data


@router.patch("/{customer_id}")
def update_customer(
    customer_id: str,
    body: CustomerUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "fraud_manager", "fraud_analyst")),
):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise AppException(404, "Customer not found", "NOT_FOUND")

    prev = {"status": c.status, "risk_classification": c.risk_classification}
    if body.status is not None and body.status != c.status and current_user.role.name == "fraud_analyst":
        raise AppException(403, "Analysts must use the approval workflow to change customer status", "APPROVAL_REQUIRED")

    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, sanitize_text(v) if isinstance(v, str) else v)

    record_audit_log(
        db,
        action="CUSTOMER_UPDATED",
        resource_type="customer",
        resource_id=c.id,
        user_id=current_user.id,
        user_email=current_user.email,
        previous_values=prev,
        updated_values={"status": c.status, "risk_classification": c.risk_classification},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(c)
    return _serialize_customer(c, db)


@router.post("/{customer_id}/devices", status_code=status.HTTP_201_CREATED)
def add_customer_device(
    customer_id: str,
    body: DeviceCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise AppException(404, "Customer not found", "NOT_FOUND")
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        if not my_cust or my_cust.id != customer_id:
            raise AppException(403, "Access denied", "FORBIDDEN")

    existing = (
        db.query(Device)
        .filter(Device.customer_id == customer_id, Device.device_identifier == body.device_identifier)
        .first()
    )
    if existing:
        existing.is_trusted = body.is_trusted
        existing.device_name = sanitize_text(body.device_name) or existing.device_name
        db.commit()
        db.refresh(existing)
        return {
            "id": existing.id,
            "device_identifier": existing.device_identifier,
            "device_name": existing.device_name,
            "is_trusted": existing.is_trusted,
        }

    dev = Device(
        customer_id=customer_id,
        device_identifier=sanitize_text(body.device_identifier) or body.device_identifier,
        device_name=sanitize_text(body.device_name) or body.device_identifier,
        device_type=body.device_type,
        os_info=sanitize_text(body.os_info),
        is_trusted=body.is_trusted,
    )
    db.add(dev)
    record_audit_log(
        db,
        action="DEVICE_REGISTERED",
        resource_type="device",
        resource_id=dev.id,
        user_id=current_user.id,
        user_email=current_user.email,
        updated_values={"customer_id": customer_id, "device_identifier": dev.device_identifier, "is_trusted": dev.is_trusted},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(dev)
    return {
        "id": dev.id,
        "device_identifier": dev.device_identifier,
        "device_name": dev.device_name,
        "device_type": dev.device_type,
        "is_trusted": dev.is_trusted,
    }

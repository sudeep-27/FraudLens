from typing import Optional
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.exceptions import AppException
from app.core.security import sanitize_text
from app.models.auth import User
from app.models.customer import Merchant

router = APIRouter(prefix="/merchants", tags=["Merchants"])


class MerchantCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    category: str = Field(min_length=2, max_length=80)
    city: Optional[str] = Field(default=None, max_length=100)
    country: str = Field(default="India", max_length=100)
    risk_level: str = Field(default="low", pattern="^(low|medium|high|critical)$")
    is_verified: bool = True


@router.get("")
def list_merchants(
    category: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(Merchant)
    if category:
        q = q.filter(Merchant.category == category)
    if search:
        like = f"%{search}%"
        q = q.filter((Merchant.name.ilike(like)) | (Merchant.merchant_code.ilike(like)))
    items = q.order_by(desc(Merchant.created_at)).limit(200).all()
    return [
        {
            "id": m.id,
            "merchant_code": m.merchant_code,
            "name": m.name,
            "category": m.category,
            "city": m.city,
            "country": m.country,
            "risk_level": m.risk_level,
            "is_verified": m.is_verified,
        }
        for m in items
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_merchant(
    body: MerchantCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin", "fraud_manager")),
):
    cnt = db.query(Merchant).count() + 1
    code = f"MCH-{cnt:05d}"
    while db.query(Merchant).filter(Merchant.merchant_code == code).first():
        cnt += 1
        code = f"MCH-{cnt:05d}"

    m = Merchant(
        merchant_code=code,
        name=sanitize_text(body.name) or body.name,
        category=body.category.strip().lower(),
        city=sanitize_text(body.city),
        country=sanitize_text(body.country) or "India",
        risk_level=body.risk_level,
        is_verified=body.is_verified,
    )
    db.add(m)
    record_audit_log(
        db,
        action="MERCHANT_CREATED",
        resource_type="merchant",
        resource_id=m.id,
        user_id=admin.id,
        user_email=admin.email,
        updated_values={"merchant_code": m.merchant_code, "name": m.name, "category": m.category},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(m)
    return {
        "id": m.id,
        "merchant_code": m.merchant_code,
        "name": m.name,
        "category": m.category,
        "city": m.city,
        "country": m.country,
        "risk_level": m.risk_level,
        "is_verified": m.is_verified,
    }

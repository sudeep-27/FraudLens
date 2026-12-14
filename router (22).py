from typing import Optional
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session, joinedload

from app.audit.service import record_audit_log
from app.auth.schemas import EmailAddress
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import hash_password, sanitize_text
from app.models.auth import Role, User

router = APIRouter(prefix="/users", tags=["Users"])


class CreateUserRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailAddress
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern="^(admin|fraud_analyst|fraud_manager|customer)$")
    phone: Optional[str] = Field(default=None, max_length=30)
    department: Optional[str] = Field(default=None, max_length=100)


class UpdateUserRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    role: Optional[str] = Field(default=None, pattern="^(admin|fraud_analyst|fraud_manager|customer)$")
    phone: Optional[str] = Field(default=None, max_length=30)
    department: Optional[str] = Field(default=None, max_length=100)
    is_active: Optional[bool] = None
    unlock: Optional[bool] = None


def _serialize_user(u: User) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role.name if u.role else "",
        "phone": u.phone,
        "department": u.department,
        "is_active": u.is_active,
        "failed_login_attempts": u.failed_login_attempts,
        "locked_until": u.locked_until.isoformat() if u.locked_until else None,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "created_at": u.created_at.isoformat(),
    }


@router.get("/roles")
def list_roles(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles("admin", "fraud_manager")),
):
    roles = db.query(Role).options(joinedload(Role.role_permissions)).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "description": r.description,
            "permissions": [rp.permission.code for rp in r.role_permissions],
        }
        for r in roles
    ]


@router.get("/analysts")
def list_analysts(
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_manager", "fraud_analyst")),
):
    users = (
        db.query(User)
        .join(Role, User.role_id == Role.id)
        .options(joinedload(User.role))
        .filter(Role.name.in_(["fraud_analyst", "fraud_manager"]), User.is_active.is_(True))
        .all()
    )
    return [_serialize_user(u) for u in users]


@router.get("")
def list_users(
    role: Optional[str] = None,
    is_active: Optional[bool] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles("admin")),
):
    q = db.query(User).options(joinedload(User.role)).join(Role, User.role_id == Role.id)
    if role:
        q = q.filter(Role.name == role)
    if is_active is not None:
        q = q.filter(User.is_active.is_(is_active))
    if search:
        like = f"%{search}%"
        q = q.filter((User.email.ilike(like)) | (User.full_name.ilike(like)))
    total = q.count()
    items = (
        q.order_by(desc(User.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "page": page, "page_size": page_size, "items": [_serialize_user(u) for u in items]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(
    body: CreateUserRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
):
    email_norm = body.email.strip().lower()
    if db.query(User).filter(User.email == email_norm).first():
        raise AppException(409, "User email already exists", "EMAIL_EXISTS")
    role = db.query(Role).filter(Role.name == body.role).first()
    if not role:
        raise AppException(400, "Invalid role", "INVALID_ROLE")

    user = User(
        email=email_norm,
        full_name=sanitize_text(body.full_name) or body.full_name,
        password_hash=hash_password(body.password),
        role_id=role.id,
        phone=sanitize_text(body.phone),
        department=sanitize_text(body.department),
        is_active=True,
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        action="USER_CREATED",
        resource_type="user",
        resource_id=user.id,
        user_id=admin.id,
        user_email=admin.email,
        updated_values={"email": user.email, "role": role.name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(user)
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user.id).first()
    return _serialize_user(user)


@router.patch("/{user_id}")
def update_user(
    user_id: str,
    body: UpdateUserRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
):
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    if not user:
        raise AppException(404, "User not found", "NOT_FOUND")

    prev = {"role": user.role.name if user.role else None, "is_active": user.is_active}
    if body.full_name is not None:
        user.full_name = sanitize_text(body.full_name) or user.full_name
    if body.phone is not None:
        user.phone = sanitize_text(body.phone)
    if body.department is not None:
        user.department = sanitize_text(body.department)
    if body.is_active is not None:
        if user.id == admin.id and not body.is_active:
            raise AppException(400, "Administrators cannot deactivate their own account", "SELF_DEACTIVATE")
        user.is_active = body.is_active
    if body.unlock:
        user.locked_until = None
        user.failed_login_attempts = 0
    if body.role is not None:
        role = db.query(Role).filter(Role.name == body.role).first()
        if not role:
            raise AppException(400, "Invalid role", "INVALID_ROLE")
        user.role_id = role.id

    db.flush()
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user.id).first()
    record_audit_log(
        db,
        action="USER_UPDATED",
        resource_type="user",
        resource_id=user.id,
        user_id=admin.id,
        user_email=admin.email,
        previous_values=prev,
        updated_values={"role": user.role.name if user.role else None, "is_active": user.is_active},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return _serialize_user(user)

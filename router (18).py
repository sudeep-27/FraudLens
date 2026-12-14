from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.models.auth import User
from app.models.system import SystemSetting

router = APIRouter(tags=["System Settings & Health"])


class SettingUpdateRequest(BaseModel):
    value: dict
    description: str | None = None


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(__import__("sqlalchemy").text("SELECT 1"))
    return {"status": "healthy", "service": "FraudLens API"}


@router.get("/settings")
def list_settings(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles("admin", "fraud_manager")),
):
    rows = db.query(SystemSetting).order_by(SystemSetting.key).all()
    return [
        {
            "key": r.key,
            "value": r.value,
            "description": r.description,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]


@router.put("/settings/{key}")
def update_setting(
    key: str,
    body: SettingUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
):
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if not row:
        raise AppException(404, f"Setting '{key}' not found", "NOT_FOUND")
    prev = row.value
    row.value = body.value
    if body.description is not None:
        row.description = body.description
    row.updated_by = admin.id
    record_audit_log(
        db,
        action="SYSTEM_SETTING_UPDATED",
        resource_type="system_setting",
        resource_id=row.key,
        user_id=admin.id,
        user_email=admin.email,
        previous_values=prev,
        updated_values=body.value,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(row)
    return {"key": row.key, "value": row.value, "description": row.description}

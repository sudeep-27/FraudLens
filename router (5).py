from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.models.auth import User
from app.models.system import AuditLog

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("")
def list_audit_logs(
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    user_id: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("admin", "fraud_manager")),
):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action == action)
    if resource_type:
        q = q.filter(AuditLog.resource_type == resource_type)
    if user_id:
        q = q.filter(AuditLog.user_id == user_id)
    if date_from:
        q = q.filter(AuditLog.created_at >= date_from)
    if date_to:
        q = q.filter(AuditLog.created_at <= date_to)
    if search:
        like = f"%{search}%"
        q = q.filter(
            (AuditLog.action.ilike(like))
            | (AuditLog.resource_type.ilike(like))
            | (AuditLog.resource_id.ilike(like))
            | (AuditLog.user_email.ilike(like))
        )
    total = q.count()
    items = (
        q.order_by(desc(AuditLog.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": item.id,
                "user_id": item.user_id,
                "user_email": item.user_email,
                "action": item.action,
                "resource_type": item.resource_type,
                "resource_id": item.resource_id,
                "previous_values": item.previous_values,
                "updated_values": item.updated_values,
                "correlation_id": item.correlation_id,
                "ip_address": item.ip_address,
                "created_at": item.created_at.isoformat(),
            }
            for item in items
        ],
    }

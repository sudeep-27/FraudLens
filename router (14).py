from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.exceptions import AppException
from app.models.auth import User
from app.models.system import Notification, NotificationPreference

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class PreferencesUpdate(BaseModel):
    new_alerts: Optional[bool] = None
    case_assignments: Optional[bool] = None
    critical_transactions: Optional[bool] = None
    approval_updates: Optional[bool] = None
    customer_reports: Optional[bool] = None
    account_restrictions: Optional[bool] = None


@router.get("")
def list_notifications(
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Notification).filter(Notification.user_id == current_user.id)
    unread_count = q.filter(Notification.is_read.is_(False)).count()
    if unread_only:
        q = q.filter(Notification.is_read.is_(False))
    total = q.count()
    items = (
        q.order_by(desc(Notification.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "unread_count": unread_count,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": n.id,
                "category": n.category,
                "title": n.title,
                "message": n.message,
                "severity": n.severity,
                "resource_type": n.resource_type,
                "resource_id": n.resource_id,
                "is_read": n.is_read,
                "read_at": n.read_at.isoformat() if n.read_at else None,
                "created_at": n.created_at.isoformat(),
            }
            for n in items
        ],
    }


@router.patch("/{notification_id}/read")
def mark_read(
    notification_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    notif = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == current_user.id)
        .first()
    )
    if not notif:
        raise AppException(404, "Notification not found", "NOT_FOUND")
    notif.is_read = True
    notif.read_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "ok", "id": notif.id}


@router.post("/read-all")
def mark_all_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    now = datetime.now(timezone.utc)
    (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .update({"is_read": True, "read_at": now}, synchronize_session=False)
    )
    db.commit()
    return {"status": "ok"}


@router.get("/preferences")
def get_preferences(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pref = (
        db.query(NotificationPreference)
        .filter(NotificationPreference.user_id == current_user.id)
        .first()
    )
    if not pref:
        pref = NotificationPreference(user_id=current_user.id)
        db.add(pref)
        db.commit()
        db.refresh(pref)
    return {
        "new_alerts": pref.new_alerts,
        "case_assignments": pref.case_assignments,
        "critical_transactions": pref.critical_transactions,
        "approval_updates": pref.approval_updates,
        "customer_reports": pref.customer_reports,
        "account_restrictions": pref.account_restrictions,
    }


@router.put("/preferences")
def update_preferences(
    body: PreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pref = (
        db.query(NotificationPreference)
        .filter(NotificationPreference.user_id == current_user.id)
        .first()
    )
    if not pref:
        pref = NotificationPreference(user_id=current_user.id)
        db.add(pref)
    for field, val in body.model_dump(exclude_none=True).items():
        setattr(pref, field, val)
    db.commit()
    db.refresh(pref)
    return {
        "new_alerts": pref.new_alerts,
        "case_assignments": pref.case_assignments,
        "critical_transactions": pref.critical_transactions,
        "approval_updates": pref.approval_updates,
        "customer_reports": pref.customer_reports,
        "account_restrictions": pref.account_restrictions,
    }

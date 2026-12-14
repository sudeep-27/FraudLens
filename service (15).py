from typing import Optional
from sqlalchemy.orm import Session
from app.models.auth import Role, User
from app.models.system import Notification, NotificationPreference

CATEGORY_TO_PREF = {
    "new_alert": "new_alerts",
    "case_assignment": "case_assignments",
    "critical_transaction": "critical_transactions",
    "approval_decision": "approval_updates",
    "pending_approval": "approval_updates",
    "customer_report": "customer_reports",
    "customer_confirmation": "customer_reports",
    "account_restriction": "account_restrictions",
    "case_resolution": "case_assignments",
    "overdue_case": "case_assignments",
}


def create_notification(
    db: Session,
    *,
    user_id: str,
    category: str,
    title: str,
    message: str,
    severity: str = "info",
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
) -> Optional[Notification]:
    pref = db.query(NotificationPreference).filter(NotificationPreference.user_id == user_id).first()
    if pref:
        field = CATEGORY_TO_PREF.get(category)
        if field and not getattr(pref, field, True):
            return None

    notif = Notification(
        user_id=user_id,
        category=category,
        title=title,
        message=message,
        severity=severity,
        resource_type=resource_type,
        resource_id=resource_id,
    )
    db.add(notif)
    db.flush()
    return notif


def notify_roles(
    db: Session,
    *,
    roles: list[str],
    category: str,
    title: str,
    message: str,
    severity: str = "info",
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
) -> None:
    users = (
        db.query(User)
        .join(Role, User.role_id == Role.id)
        .filter(Role.name.in_(roles), User.is_active.is_(True))
        .all()
    )
    for u in users:
        create_notification(
            db,
            user_id=u.id,
            category=category,
            title=title,
            message=message,
            severity=severity,
            resource_type=resource_type,
            resource_id=resource_id,
        )

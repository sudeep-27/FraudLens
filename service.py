from typing import Any, Optional
from sqlalchemy.orm import Session
from app.core.middleware import get_correlation_id
from app.models.system import AuditLog

SENSITIVE_KEYS = {"password", "password_hash", "access_token", "refresh_token", "token", "secret"}


def _scrub(data: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if data is None:
        return None
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in SENSITIVE_KEYS:
            cleaned[k] = "[REDACTED]"
        elif isinstance(v, dict):
            cleaned[k] = _scrub(v)
        else:
            cleaned[k] = v
    return cleaned


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    user_id: Optional[str] = None,
    user_email: Optional[str] = None,
    previous_values: Optional[dict[str, Any]] = None,
    updated_values: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> AuditLog:
    log = AuditLog(
        user_id=user_id,
        user_email=user_email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        previous_values=_scrub(previous_values),
        updated_values=_scrub(updated_values),
        correlation_id=get_correlation_id(),
        ip_address=ip_address,
    )
    db.add(log)
    db.flush()
    return log

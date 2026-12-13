from typing import Optional
from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import sanitize_text
from app.models.auth import User
from app.models.fraud import Watchlist, WatchlistEntry

router = APIRouter(prefix="/watchlists", tags=["Watchlists"])


class WatchlistEntryCreate(BaseModel):
    watchlist_id: Optional[str] = None
    entity_type: str = Field(pattern="^(merchant|account|device|ip|location)$")
    entity_value: str = Field(min_length=2, max_length=150)
    reason: str = Field(min_length=3, max_length=255)
    severity: str = Field(default="high", pattern="^(low|medium|high|critical)$")


class WatchlistEntryUpdate(BaseModel):
    is_active: Optional[bool] = None
    reason: Optional[str] = Field(default=None, max_length=255)
    severity: Optional[str] = Field(default=None, pattern="^(low|medium|high|critical)$")


@router.get("")
def list_watchlists(
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    lists = db.query(Watchlist).all()
    entries = db.query(WatchlistEntry).order_by(desc(WatchlistEntry.created_at)).all()
    return {
        "watchlists": [
            {
                "id": w.id,
                "name": w.name,
                "list_type": w.list_type,
                "description": w.description,
                "is_active": w.is_active,
            }
            for w in lists
        ],
        "entries": [
            {
                "id": e.id,
                "watchlist_id": e.watchlist_id,
                "entity_type": e.entity_type,
                "entity_value": e.entity_value,
                "reason": e.reason,
                "severity": e.severity,
                "is_active": e.is_active,
                "created_at": e.created_at.isoformat(),
            }
            for e in entries
        ],
    }


@router.post("/entries", status_code=status.HTTP_201_CREATED)
def add_watchlist_entry(
    body: WatchlistEntryCreate,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles("admin", "fraud_manager")),
):
    wl = (
        db.query(Watchlist).filter(Watchlist.id == body.watchlist_id).first()
        if body.watchlist_id
        else db.query(Watchlist).first()
    )
    if not wl:
        wl = Watchlist(name="Global Fraud Blacklist", list_type="blacklist", is_active=True)
        db.add(wl)
        db.flush()

    entry = WatchlistEntry(
        watchlist_id=wl.id,
        entity_type=body.entity_type,
        entity_value=sanitize_text(body.entity_value) or body.entity_value,
        reason=sanitize_text(body.reason) or body.reason,
        severity=body.severity,
        is_active=True,
        added_by=staff.id,
    )
    db.add(entry)
    record_audit_log(
        db,
        action="WATCHLIST_ENTRY_ADDED",
        resource_type="watchlist_entry",
        resource_id=entry.id,
        user_id=staff.id,
        user_email=staff.email,
        updated_values={"entity_type": entry.entity_type, "entity_value": entry.entity_value, "reason": entry.reason},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(entry)
    return {
        "id": entry.id,
        "watchlist_id": entry.watchlist_id,
        "entity_type": entry.entity_type,
        "entity_value": entry.entity_value,
        "reason": entry.reason,
        "severity": entry.severity,
        "is_active": entry.is_active,
        "created_at": entry.created_at.isoformat(),
    }


@router.patch("/entries/{entry_id}")
def update_watchlist_entry(
    entry_id: str,
    body: WatchlistEntryUpdate,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles("admin", "fraud_manager")),
):
    entry = db.query(WatchlistEntry).filter(WatchlistEntry.id == entry_id).first()
    if not entry:
        raise AppException(404, "Watchlist entry not found", "NOT_FOUND")
    if body.is_active is not None:
        entry.is_active = body.is_active
    if body.reason is not None:
        entry.reason = sanitize_text(body.reason) or entry.reason
    if body.severity is not None:
        entry.severity = body.severity
    record_audit_log(
        db,
        action="WATCHLIST_ENTRY_UPDATED",
        resource_type="watchlist_entry",
        resource_id=entry.id,
        user_id=staff.id,
        user_email=staff.email,
        updated_values=body.model_dump(exclude_none=True),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"id": entry.id, "is_active": entry.is_active, "reason": entry.reason, "severity": entry.severity}


@router.delete("/entries/{entry_id}")
def delete_watchlist_entry(
    entry_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin", "fraud_manager")),
):
    entry = db.query(WatchlistEntry).filter(WatchlistEntry.id == entry_id).first()
    if not entry:
        raise AppException(404, "Watchlist entry not found", "NOT_FOUND")
    val = entry.entity_value
    db.delete(entry)
    record_audit_log(
        db,
        action="WATCHLIST_ENTRY_DELETED",
        resource_type="watchlist_entry",
        resource_id=entry_id,
        user_id=admin.id,
        user_email=admin.email,
        previous_values={"entity_value": val},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"status": "deleted"}

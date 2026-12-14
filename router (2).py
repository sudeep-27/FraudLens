from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import from_minor_units, sanitize_text
from app.models.auth import User
from app.models.customer import Customer
from app.models.fraud import RiskAssessment
from app.models.investigation import AlertAssignment, AlertHistory, CaseAlert, FraudAlert
from app.models.transaction import Transaction
from app.notifications.service import create_notification

router = APIRouter(prefix="/alerts", tags=["Fraud Alerts"])

VALID_ALERT_TRANSITIONS = {
    "new": {"assigned", "under_investigation", "escalated", "false_positive", "closed"},
    "assigned": {"under_investigation", "awaiting_customer_confirmation", "awaiting_manager_approval", "escalated", "resolved", "false_positive", "closed"},
    "under_investigation": {"awaiting_customer_confirmation", "awaiting_manager_approval", "escalated", "resolved", "false_positive", "closed"},
    "awaiting_customer_confirmation": {"under_investigation", "awaiting_manager_approval", "escalated", "resolved", "false_positive"},
    "awaiting_manager_approval": {"resolved", "escalated", "under_investigation", "closed"},
    "escalated": {"under_investigation", "awaiting_manager_approval", "resolved", "closed"},
    "resolved": {"closed", "under_investigation"},
    "false_positive": {"closed", "under_investigation"},
    "closed": {"under_investigation"},
}


class AssignAlertRequest(BaseModel):
    analyst_id: str
    reason: Optional[str] = Field(default=None, max_length=255)


class BulkAssignRequest(BaseModel):
    alert_ids: List[str] = Field(min_length=1)
    analyst_id: str
    reason: Optional[str] = Field(default=None, max_length=255)


class AlertStatusRequest(BaseModel):
    status: str = Field(
        pattern="^(new|assigned|under_investigation|awaiting_customer_confirmation|awaiting_manager_approval|escalated|resolved|false_positive|closed)$"
    )
    notes: str = Field(min_length=3, max_length=500)


def _is_overdue(alert: FraudAlert) -> bool:
    if alert.status in ("resolved", "false_positive", "closed"):
        return False
    dl = alert.deadline_at.replace(tzinfo=timezone.utc) if alert.deadline_at.tzinfo is None else alert.deadline_at
    return dl < datetime.now(timezone.utc)


def _serialize_alert(a: FraudAlert, txn: Optional[Transaction], cust: Optional[Customer], analyst: Optional[User]) -> dict:
    return {
        "id": a.id,
        "alert_code": a.alert_code,
        "transaction_id": a.transaction_id,
        "transaction_ref": txn.transaction_ref if txn else None,
        "transaction_amount": str(from_minor_units(txn.amount_minor)) if txn else None,
        "transaction_currency": txn.currency if txn else "INR",
        "transaction_status": txn.status if txn else None,
        "customer_id": a.customer_id,
        "customer_name": cust.full_name if cust else None,
        "alert_category": a.alert_category,
        "risk_score": a.risk_score,
        "severity": a.severity,
        "triggered_rules": a.triggered_rules,
        "assigned_analyst_id": a.assigned_analyst_id,
        "assigned_analyst_name": analyst.full_name if analyst else None,
        "deadline_at": a.deadline_at.isoformat(),
        "is_overdue": _is_overdue(a),
        "status": a.status,
        "resolution_notes": a.resolution_notes,
        "created_at": a.created_at.isoformat(),
    }


@router.get("")
def list_alerts(
    severity: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    assigned_analyst_id: Optional[str] = None,
    overdue_only: bool = False,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    q = db.query(FraudAlert)
    if severity:
        q = q.filter(FraudAlert.severity == severity)
    if status_filter:
        q = q.filter(FraudAlert.status == status_filter)
    if assigned_analyst_id:
        q = q.filter(FraudAlert.assigned_analyst_id == assigned_analyst_id)
    elif current_user.role.name == "fraud_analyst" and assigned_analyst_id == "me":
        q = q.filter(FraudAlert.assigned_analyst_id == current_user.id)
    if overdue_only:
        q = q.filter(
            FraudAlert.deadline_at < datetime.now(timezone.utc),
            FraudAlert.status.notin_(["resolved", "false_positive", "closed"]),
        )
    if search:
        like = f"%{search}%"
        q = q.filter((FraudAlert.alert_code.ilike(like)) | (FraudAlert.alert_category.ilike(like)))

    total = q.count()
    items = (
        q.order_by(desc(FraudAlert.risk_score), desc(FraudAlert.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    txn_ids = [a.transaction_id for a in items]
    cust_ids = [a.customer_id for a in items]
    user_ids = [a.assigned_analyst_id for a in items if a.assigned_analyst_id]
    txn_map = {t.id: t for t in db.query(Transaction).filter(Transaction.id.in_(txn_ids)).all()} if txn_ids else {}
    cust_map = {c.id: c for c in db.query(Customer).filter(Customer.id.in_(cust_ids)).all()} if cust_ids else {}
    user_map = {u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            _serialize_alert(
                a,
                txn_map.get(a.transaction_id),
                cust_map.get(a.customer_id),
                user_map.get(a.assigned_analyst_id) if a.assigned_analyst_id else None,
            )
            for a in items
        ],
    }


@router.get("/{alert_id}")
def get_alert_detail(
    alert_id: str,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    a = db.query(FraudAlert).filter(FraudAlert.id == alert_id).first()
    if not a:
        raise AppException(404, "Alert not found", "NOT_FOUND")
    txn = db.query(Transaction).filter(Transaction.id == a.transaction_id).first()
    cust = db.query(Customer).filter(Customer.id == a.customer_id).first()
    analyst = db.query(User).filter(User.id == a.assigned_analyst_id).first() if a.assigned_analyst_id else None
    assessment = (
        db.query(RiskAssessment)
        .filter(RiskAssessment.transaction_id == a.transaction_id)
        .order_by(desc(RiskAssessment.evaluated_at))
        .first()
    )
    history = db.query(AlertHistory).filter(AlertHistory.alert_id == a.id).order_by(desc(AlertHistory.created_at)).all()
    assignments = db.query(AlertAssignment).filter(AlertAssignment.alert_id == a.id).order_by(desc(AlertAssignment.assigned_at)).all()
    linked_cases = db.query(CaseAlert).filter(CaseAlert.alert_id == a.id).all()

    data = _serialize_alert(a, txn, cust, analyst)
    data["assessment"] = (
        {
            "id": assessment.id,
            "risk_score": assessment.risk_score,
            "risk_level": assessment.risk_level,
            "explanation_summary": assessment.explanation_summary,
            "explanation_details": assessment.explanation_details,
            "statistical_baseline": assessment.statistical_baseline,
        }
        if assessment
        else None
    )
    data["history"] = [
        {
            "id": h.id,
            "action": h.action,
            "previous_status": h.previous_status,
            "new_status": h.new_status,
            "details": h.details,
            "created_at": h.created_at.isoformat(),
        }
        for h in history
    ]
    data["assignments"] = [
        {
            "id": x.id,
            "analyst_id": x.analyst_id,
            "assignment_type": x.assignment_type,
            "reason": x.reason,
            "assigned_at": x.assigned_at.isoformat(),
        }
        for x in assignments
    ]
    data["linked_case_ids"] = [lc.case_id for lc in linked_cases]
    return data


@router.post("/{alert_id}/assign")
def assign_alert(
    alert_id: str,
    body: AssignAlertRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_manager", "fraud_analyst")),
):
    a = db.query(FraudAlert).filter(FraudAlert.id == alert_id).first()
    if not a:
        raise AppException(404, "Alert not found", "NOT_FOUND")
    analyst = db.query(User).filter(User.id == body.analyst_id, User.is_active.is_(True)).first()
    if not analyst:
        raise AppException(404, "Target analyst not found or inactive", "ANALYST_NOT_FOUND")

    prev_status = a.status
    prev_analyst = a.assigned_analyst_id
    a.assigned_analyst_id = analyst.id
    if a.status == "new":
        a.status = "assigned"

    db.add(
        AlertAssignment(
            alert_id=a.id,
            analyst_id=analyst.id,
            assigned_by=actor.id,
            assignment_type="reassign" if prev_analyst else "manual",
            reason=sanitize_text(body.reason) or "Manual assignment",
        )
    )
    db.add(
        AlertHistory(
            alert_id=a.id,
            actor_id=actor.id,
            action="alert_assigned",
            previous_status=prev_status,
            new_status=a.status,
            details=f"Assigned to {analyst.full_name}. {body.reason or ''}",
        )
    )
    create_notification(
        db,
        user_id=analyst.id,
        category="case_assignment",
        title=f"Alert {a.alert_code} assigned to you",
        message=f"Severity: {a.severity.upper()} (Risk {a.risk_score}/100).",
        severity=a.severity if a.severity in ("high", "critical") else "info",
        resource_type="alert",
        resource_id=a.id,
    )
    record_audit_log(
        db,
        action="ALERT_ASSIGNED",
        resource_type="fraud_alert",
        resource_id=a.id,
        user_id=actor.id,
        user_email=actor.email,
        previous_values={"assigned_analyst_id": prev_analyst},
        updated_values={"assigned_analyst_id": analyst.id},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"status": "ok", "alert_id": a.id, "assigned_analyst_id": analyst.id, "alert_status": a.status}


@router.post("/bulk-assign")
def bulk_assign_alerts(
    body: BulkAssignRequest,
    request: Request,
    db: Session = Depends(get_db),
    manager: User = Depends(require_roles("admin", "fraud_manager")),
):
    analyst = db.query(User).filter(User.id == body.analyst_id, User.is_active.is_(True)).first()
    if not analyst:
        raise AppException(404, "Target analyst not found", "ANALYST_NOT_FOUND")
    alerts = db.query(FraudAlert).filter(FraudAlert.id.in_(body.alert_ids)).all()
    for a in alerts:
        prev = a.status
        a.assigned_analyst_id = analyst.id
        if a.status == "new":
            a.status = "assigned"
        db.add(
            AlertAssignment(
                alert_id=a.id,
                analyst_id=analyst.id,
                assigned_by=manager.id,
                assignment_type="manual",
                reason=sanitize_text(body.reason) or "Bulk assignment",
            )
        )
        db.add(
            AlertHistory(
                alert_id=a.id,
                actor_id=manager.id,
                action="bulk_assigned",
                previous_status=prev,
                new_status=a.status,
                details=f"Bulk assigned to {analyst.full_name}",
            )
        )
    create_notification(
        db,
        user_id=analyst.id,
        category="case_assignment",
        title=f"{len(alerts)} Alerts Bulk Assigned",
        message=f"Manager {manager.full_name} assigned {len(alerts)} fraud alerts to you.",
        severity="info",
    )
    record_audit_log(
        db,
        action="ALERTS_BULK_ASSIGNED",
        resource_type="fraud_alert",
        user_id=manager.id,
        user_email=manager.email,
        updated_values={"count": len(alerts), "analyst_id": analyst.id},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"assigned_count": len(alerts)}


@router.patch("/{alert_id}/status")
def update_alert_status(
    alert_id: str,
    body: AlertStatusRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    a = db.query(FraudAlert).filter(FraudAlert.id == alert_id).first()
    if not a:
        raise AppException(404, "Alert not found", "NOT_FOUND")
    allowed = VALID_ALERT_TRANSITIONS.get(a.status, set())
    if body.status != a.status and body.status not in allowed:
        raise AppException(
            400,
            f"Invalid alert status transition from '{a.status}' to '{body.status}'",
            "INVALID_STATUS_TRANSITION",
        )
    prev = a.status
    a.status = body.status
    a.resolution_notes = sanitize_text(body.notes)
    db.add(
        AlertHistory(
            alert_id=a.id,
            actor_id=actor.id,
            action="status_changed",
            previous_status=prev,
            new_status=body.status,
            details=body.notes,
        )
    )
    record_audit_log(
        db,
        action="ALERT_STATUS_UPDATED",
        resource_type="fraud_alert",
        resource_id=a.id,
        user_id=actor.id,
        user_email=actor.email,
        previous_values={"status": prev},
        updated_values={"status": body.status, "notes": body.notes},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"id": a.id, "status": a.status}

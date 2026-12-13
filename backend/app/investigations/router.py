from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import from_minor_units, safe_resolve_upload_path, sanitize_text
from app.models.auth import User
from app.models.customer import Customer
from app.models.investigation import (
    AlertHistory,
    ApprovalRequest,
    CaseAlert,
    CaseEvidence,
    CaseNote,
    CaseStatusHistory,
    CaseTask,
    CaseTransaction,
    CustomerConfirmation,
    FraudAlert,
    InvestigationCase,
)
from app.models.transaction import Transaction
from app.notifications.service import create_notification, notify_roles

router = APIRouter(prefix="/investigations", tags=["Investigations"])

ALLOWED_EVIDENCE_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".csv", ".json"}
VALID_CASE_TRANSITIONS = {
    "open": {"assigned", "investigating", "awaiting_information", "awaiting_approval", "escalated", "legitimate_transaction", "resolved", "closed"},
    "assigned": {"investigating", "awaiting_information", "awaiting_approval", "escalated", "legitimate_transaction", "resolved", "closed"},
    "investigating": {"awaiting_information", "awaiting_approval", "escalated", "confirmed_fraud", "legitimate_transaction", "resolved", "closed"},
    "awaiting_information": {"investigating", "awaiting_approval", "escalated", "legitimate_transaction", "resolved"},
    "awaiting_approval": {"confirmed_fraud", "legitimate_transaction", "investigating", "escalated", "resolved", "closed"},
    "escalated": {"investigating", "awaiting_approval", "confirmed_fraud", "legitimate_transaction", "resolved", "closed"},
    "confirmed_fraud": {"resolved", "closed", "reopened"},
    "legitimate_transaction": {"resolved", "closed", "reopened"},
    "resolved": {"closed", "reopened"},
    "closed": {"reopened"},
    "reopened": {"investigating", "awaiting_approval", "escalated", "resolved", "closed"},
}


class CreateCaseRequest(BaseModel):
    title: str = Field(min_length=4, max_length=200)
    description: Optional[str] = None
    customer_id: str
    priority: str = Field(default="high", pattern="^(low|medium|high|critical)$")
    alert_ids: List[str] = Field(default_factory=list)
    transaction_ids: List[str] = Field(default_factory=list)
    assigned_analyst_id: Optional[str] = None


class CaseNoteCreate(BaseModel):
    note_type: str = Field(default="internal", pattern="^(internal|finding|decision)$")
    content: str = Field(min_length=2, max_length=3000)


class CaseTaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: Optional[str] = None


class CaseTaskUpdate(BaseModel):
    is_completed: bool


class LinkItemsRequest(BaseModel):
    transaction_ids: List[str] = Field(default_factory=list)
    alert_ids: List[str] = Field(default_factory=list)


class RequestConfirmationBody(BaseModel):
    transaction_id: str
    alert_id: Optional[str] = None
    prompt_message: str = Field(min_length=5, max_length=1000)


class SubmitRecommendationBody(BaseModel):
    findings: str = Field(min_length=5, max_length=3000)
    recommended_action: str = Field(
        pattern="^(permanent_block_transaction|suspend_account|freeze_account|reactivate_account|close_confirmed_fraud_case|reverse_transaction|mark_legitimate)$"
    )
    transaction_id: Optional[str] = None
    account_id: Optional[str] = None
    supporting_evidence: Optional[str] = None


class CaseStatusUpdateBody(BaseModel):
    status: str = Field(
        pattern="^(open|assigned|investigating|awaiting_information|awaiting_approval|confirmed_fraud|legitimate_transaction|escalated|resolved|closed|reopened)$"
    )
    reason: str = Field(min_length=3, max_length=1000)
    resolution_summary: Optional[str] = None


def _next_case_number(db: Session) -> str:
    cnt = db.query(InvestigationCase).count() + 1
    num = f"CASE-{datetime.now(timezone.utc).year}-{cnt:05d}"
    while db.query(InvestigationCase).filter(InvestigationCase.case_number == num).first():
        cnt += 1
        num = f"CASE-{datetime.now(timezone.utc).year}-{cnt:05d}"
    return num


def _serialize_case(c: InvestigationCase, cust: Optional[Customer], analyst: Optional[User], manager: Optional[User]) -> dict:
    dl = c.deadline_at.replace(tzinfo=timezone.utc) if c.deadline_at.tzinfo is None else c.deadline_at
    overdue = c.status not in ("resolved", "closed") and dl < datetime.now(timezone.utc)
    return {
        "id": c.id,
        "case_number": c.case_number,
        "title": c.title,
        "description": c.description,
        "customer_id": c.customer_id,
        "customer_name": cust.full_name if cust else None,
        "assigned_analyst_id": c.assigned_analyst_id,
        "assigned_analyst_name": analyst.full_name if analyst else None,
        "assigned_manager_id": c.assigned_manager_id,
        "assigned_manager_name": manager.full_name if manager else None,
        "priority": c.priority,
        "status": c.status,
        "findings": c.findings,
        "recommended_action": c.recommended_action,
        "resolution_summary": c.resolution_summary,
        "deadline_at": c.deadline_at.isoformat(),
        "is_overdue": overdue,
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
        "closed_at": c.closed_at.isoformat() if c.closed_at else None,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }


@router.get("")
def list_cases(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    priority: Optional[str] = None,
    assigned_analyst_id: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    q = db.query(InvestigationCase)
    if status_filter:
        q = q.filter(InvestigationCase.status == status_filter)
    if priority:
        q = q.filter(InvestigationCase.priority == priority)
    if assigned_analyst_id:
        q = q.filter(InvestigationCase.assigned_analyst_id == assigned_analyst_id)
    if search:
        like = f"%{search}%"
        q = q.filter((InvestigationCase.case_number.ilike(like)) | (InvestigationCase.title.ilike(like)))

    total = q.count()
    items = q.order_by(desc(InvestigationCase.created_at)).offset((page - 1) * page_size).limit(page_size).all()
    cust_ids = list({c.customer_id for c in items})
    user_ids = list({u for c in items for u in (c.assigned_analyst_id, c.assigned_manager_id) if u})
    cust_map = {x.id: x for x in db.query(Customer).filter(Customer.id.in_(cust_ids)).all()} if cust_ids else {}
    user_map = {x.id: x for x in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            _serialize_case(
                c,
                cust_map.get(c.customer_id),
                user_map.get(c.assigned_analyst_id) if c.assigned_analyst_id else None,
                user_map.get(c.assigned_manager_id) if c.assigned_manager_id else None,
            )
            for c in items
        ],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_case(
    body: CreateCaseRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    cust = db.query(Customer).filter(Customer.id == body.customer_id).first()
    if not cust:
        raise AppException(404, "Customer not found", "CUSTOMER_NOT_FOUND")

    analyst_id = body.assigned_analyst_id or (actor.id if actor.role.name == "fraud_analyst" else None)
    sla_h = {"critical": 8, "high": 24, "medium": 48, "low": 72}.get(body.priority, 24)
    now = datetime.now(timezone.utc)

    case = InvestigationCase(
        case_number=_next_case_number(db),
        title=sanitize_text(body.title) or body.title,
        description=sanitize_text(body.description),
        customer_id=cust.id,
        assigned_analyst_id=analyst_id,
        priority=body.priority,
        status="investigating" if analyst_id else "open",
        deadline_at=now + timedelta(hours=sla_h),
    )
    db.add(case)
    db.flush()

    txn_ids = set(body.transaction_ids)
    for aid in body.alert_ids:
        alert = db.query(FraudAlert).filter(FraudAlert.id == aid).first()
        if alert:
            db.add(CaseAlert(case_id=case.id, alert_id=alert.id))
            txn_ids.add(alert.transaction_id)
            prev_a = alert.status
            alert.status = "under_investigation"
            if analyst_id and not alert.assigned_analyst_id:
                alert.assigned_analyst_id = analyst_id
            db.add(
                AlertHistory(
                    alert_id=alert.id,
                    actor_id=actor.id,
                    action="linked_to_case",
                    previous_status=prev_a,
                    new_status="under_investigation",
                    details=f"Linked to investigation {case.case_number}",
                )
            )

    for tid in txn_ids:
        if db.query(Transaction).filter(Transaction.id == tid).first():
            db.add(CaseTransaction(case_id=case.id, transaction_id=tid))

    # Default investigation checklist tasks
    for task_title in [
        "Verify transaction details and rule evidence",
        "Inspect customer historical baseline & device fingerprint",
        "Confirm or request customer verification if ambiguous",
        "Document findings and submit recommendation",
    ]:
        db.add(CaseTask(case_id=case.id, title=task_title, assigned_to=analyst_id))

    db.add(
        CaseStatusHistory(
            case_id=case.id,
            changed_by=actor.id,
            previous_status=None,
            new_status=case.status,
            reason="Investigation case created",
        )
    )
    record_audit_log(
        db,
        action="CASE_CREATED",
        resource_type="investigation_case",
        resource_id=case.id,
        user_id=actor.id,
        user_email=actor.email,
        updated_values={"case_number": case.case_number, "priority": case.priority},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(case)
    analyst = db.query(User).filter(User.id == case.assigned_analyst_id).first() if case.assigned_analyst_id else None
    return _serialize_case(case, cust, analyst, None)


@router.get("/{case_id}")
def get_case_detail(
    case_id: str,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Investigation case not found", "NOT_FOUND")

    cust = db.query(Customer).filter(Customer.id == c.customer_id).first()
    analyst = db.query(User).filter(User.id == c.assigned_analyst_id).first() if c.assigned_analyst_id else None
    manager = db.query(User).filter(User.id == c.assigned_manager_id).first() if c.assigned_manager_id else None

    ct_ids = [ct.transaction_id for ct in c.case_transactions]
    ca_ids = [ca.alert_id for ca in c.case_alerts]
    txns = db.query(Transaction).filter(Transaction.id.in_(ct_ids)).all() if ct_ids else []
    alerts = db.query(FraudAlert).filter(FraudAlert.id.in_(ca_ids)).all() if ca_ids else []
    notes = db.query(CaseNote).filter(CaseNote.case_id == c.id).order_by(desc(CaseNote.created_at)).all()
    author_ids = list({n.author_id for n in notes})
    author_map = {u.id: u.full_name for u in db.query(User).filter(User.id.in_(author_ids)).all()} if author_ids else {}
    tasks = db.query(CaseTask).filter(CaseTask.case_id == c.id).order_by(CaseTask.created_at).all()
    evidences = db.query(CaseEvidence).filter(CaseEvidence.case_id == c.id).order_by(desc(CaseEvidence.created_at)).all()
    history = db.query(CaseStatusHistory).filter(CaseStatusHistory.case_id == c.id).order_by(desc(CaseStatusHistory.created_at)).all()
    approvals = db.query(ApprovalRequest).filter(ApprovalRequest.case_id == c.id).order_by(desc(ApprovalRequest.created_at)).all()
    confirmations = db.query(CustomerConfirmation).filter(CustomerConfirmation.case_id == c.id).all()

    data = _serialize_case(c, cust, analyst, manager)
    data["customer"] = {
        "id": cust.id,
        "customer_code": cust.customer_code,
        "full_name": cust.full_name,
        "email": cust.email,
        "city": cust.city,
        "country": cust.country,
        "status": cust.status,
        "risk_classification": cust.risk_classification,
        "fraud_history_count": cust.fraud_history_count,
    } if cust else None
    data["transactions"] = [
        {
            "id": t.id,
            "transaction_ref": t.transaction_ref,
            "sender_account_id": t.sender_account_id,
            "amount": str(from_minor_units(t.amount_minor)),
            "currency": t.currency,
            "transaction_type": t.transaction_type,
            "status": t.status,
            "risk_score": t.risk_score,
            "risk_level": t.risk_level,
            "triggered_rules_summary": t.triggered_rules_summary,
            "location_city": t.location_city,
            "transaction_timestamp": t.transaction_timestamp.isoformat(),
        }
        for t in txns
    ]
    data["alerts"] = [
        {
            "id": a.id,
            "alert_code": a.alert_code,
            "risk_score": a.risk_score,
            "severity": a.severity,
            "status": a.status,
            "transaction_id": a.transaction_id,
        }
        for a in alerts
    ]
    data["notes"] = [
        {
            "id": n.id,
            "author_id": n.author_id,
            "author_name": author_map.get(n.author_id, "Staff"),
            "note_type": n.note_type,
            "content": n.content,
            "created_at": n.created_at.isoformat(),
        }
        for n in notes
    ]
    data["tasks"] = [
        {
            "id": tk.id,
            "title": tk.title,
            "description": tk.description,
            "is_completed": tk.is_completed,
            "completed_at": tk.completed_at.isoformat() if tk.completed_at else None,
        }
        for tk in tasks
    ]
    data["evidence"] = [
        {
            "id": ev.id,
            "file_name": ev.file_name,
            "content_type": ev.content_type,
            "file_size_bytes": ev.file_size_bytes,
            "description": ev.description,
            "created_at": ev.created_at.isoformat(),
        }
        for ev in evidences
    ]
    data["status_history"] = [
        {
            "id": sh.id,
            "previous_status": sh.previous_status,
            "new_status": sh.new_status,
            "reason": sh.reason,
            "created_at": sh.created_at.isoformat(),
        }
        for sh in history
    ]
    data["approvals"] = [
        {
            "id": ap.id,
            "request_code": ap.request_code,
            "requested_action": ap.requested_action,
            "status": ap.status,
            "reason": ap.reason,
            "decision_comments": ap.decision_comments,
            "created_at": ap.created_at.isoformat(),
        }
        for ap in approvals
    ]
    data["customer_confirmations"] = [
        {
            "id": cc.id,
            "transaction_id": cc.transaction_id,
            "prompt_message": cc.prompt_message,
            "status": cc.status,
            "customer_note": cc.customer_note,
            "responded_at": cc.responded_at.isoformat() if cc.responded_at else None,
        }
        for cc in confirmations
    ]
    return data


@router.post("/{case_id}/link")
def link_case_items(
    case_id: str,
    body: LinkItemsRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Case not found", "NOT_FOUND")

    added_txns = 0
    for tid in body.transaction_ids:
        exists = db.query(CaseTransaction).filter(CaseTransaction.case_id == c.id, CaseTransaction.transaction_id == tid).first()
        if not exists and db.query(Transaction).filter(Transaction.id == tid).first():
            db.add(CaseTransaction(case_id=c.id, transaction_id=tid))
            added_txns += 1

    added_alerts = 0
    for aid in body.alert_ids:
        exists = db.query(CaseAlert).filter(CaseAlert.case_id == c.id, CaseAlert.alert_id == aid).first()
        if not exists:
            alert = db.query(FraudAlert).filter(FraudAlert.id == aid).first()
            if alert:
                db.add(CaseAlert(case_id=c.id, alert_id=aid))
                added_alerts += 1

    record_audit_log(
        db,
        action="CASE_ITEMS_LINKED",
        resource_type="investigation_case",
        resource_id=c.id,
        user_id=actor.id,
        user_email=actor.email,
        updated_values={"added_txns": added_txns, "added_alerts": added_alerts},
    )
    db.commit()
    return {"added_transactions": added_txns, "added_alerts": added_alerts}


@router.post("/{case_id}/notes", status_code=status.HTTP_201_CREATED)
def add_case_note(
    case_id: str,
    body: CaseNoteCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Case not found", "NOT_FOUND")
    note = CaseNote(
        case_id=c.id,
        author_id=actor.id,
        note_type=body.note_type,
        content=sanitize_text(body.content) or body.content,
        is_internal=True,
    )
    db.add(note)
    record_audit_log(
        db,
        action="CASE_NOTE_ADDED",
        resource_type="investigation_case",
        resource_id=c.id,
        user_id=actor.id,
        user_email=actor.email,
        updated_values={"note_type": body.note_type},
    )
    db.commit()
    db.refresh(note)
    return {
        "id": note.id,
        "author_name": actor.full_name,
        "note_type": note.note_type,
        "content": note.content,
        "created_at": note.created_at.isoformat(),
    }


@router.post("/{case_id}/tasks", status_code=status.HTTP_201_CREATED)
def add_case_task(
    case_id: str,
    body: CaseTaskCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Case not found", "NOT_FOUND")
    t = CaseTask(
        case_id=c.id,
        title=sanitize_text(body.title) or body.title,
        description=sanitize_text(body.description),
        assigned_to=c.assigned_analyst_id or actor.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return {"id": t.id, "title": t.title, "is_completed": t.is_completed}


@router.patch("/{case_id}/tasks/{task_id}")
def toggle_case_task(
    case_id: str,
    task_id: str,
    body: CaseTaskUpdate,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    t = db.query(CaseTask).filter(CaseTask.id == task_id, CaseTask.case_id == case_id).first()
    if not t:
        raise AppException(404, "Task not found", "NOT_FOUND")
    t.is_completed = body.is_completed
    t.completed_at = datetime.now(timezone.utc) if body.is_completed else None
    db.commit()
    return {"id": t.id, "is_completed": t.is_completed}


@router.post("/{case_id}/evidence", status_code=status.HTTP_201_CREATED)
async def upload_case_evidence(
    case_id: str,
    file: UploadFile = File(...),
    description: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Case not found", "NOT_FOUND")

    orig_name = Path(file.filename or "evidence.txt").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EVIDENCE_EXTS:
        raise AppException(400, f"Unsupported evidence file type '{ext}'", "INVALID_FILE_TYPE")

    content = await file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise AppException(400, f"File exceeds max size of {settings.MAX_UPLOAD_SIZE_MB}MB", "FILE_TOO_LARGE")

    safe_name = f"{uuid.uuid4().hex}_{orig_name}"
    dest = safe_resolve_upload_path(settings.upload_path, safe_name)
    dest.write_bytes(content)

    ev = CaseEvidence(
        case_id=c.id,
        uploaded_by=actor.id,
        file_name=orig_name,
        stored_path=str(dest),
        content_type=file.content_type or "application/octet-stream",
        file_size_bytes=len(content),
        description=sanitize_text(description),
    )
    db.add(ev)
    record_audit_log(
        db,
        action="CASE_EVIDENCE_UPLOADED",
        resource_type="case_evidence",
        resource_id=ev.id,
        user_id=actor.id,
        user_email=actor.email,
        updated_values={"case_id": c.id, "file_name": orig_name, "size": len(content)},
    )
    db.commit()
    db.refresh(ev)
    return {"id": ev.id, "file_name": ev.file_name, "file_size_bytes": ev.file_size_bytes}


@router.get("/{case_id}/evidence/{evidence_id}/download")
def download_case_evidence(
    case_id: str,
    evidence_id: str,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    ev = db.query(CaseEvidence).filter(CaseEvidence.id == evidence_id, CaseEvidence.case_id == case_id).first()
    if not ev:
        raise AppException(404, "Evidence not found", "NOT_FOUND")
    p = Path(ev.stored_path).resolve()
    if not p.exists():
        raise AppException(404, "Evidence file missing on disk", "FILE_MISSING")
    return FileResponse(path=str(p), filename=ev.file_name, media_type=ev.content_type)


@router.post("/{case_id}/request-confirmation", status_code=status.HTTP_201_CREATED)
def request_customer_confirmation(
    case_id: str,
    body: RequestConfirmationBody,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Case not found", "NOT_FOUND")
    cust = db.query(Customer).filter(Customer.id == c.customer_id).first()
    if not cust:
        raise AppException(404, "Customer not found", "NOT_FOUND")

    conf = CustomerConfirmation(
        customer_id=cust.id,
        transaction_id=body.transaction_id,
        alert_id=body.alert_id,
        case_id=c.id,
        requested_by=actor.id,
        prompt_message=sanitize_text(body.prompt_message) or body.prompt_message,
        status="pending",
    )
    db.add(conf)

    prev = c.status
    c.status = "awaiting_information"
    db.add(
        CaseStatusHistory(
            case_id=c.id,
            changed_by=actor.id,
            previous_status=prev,
            new_status="awaiting_information",
            reason="Requested customer confirmation for flagged transaction",
        )
    )
    if cust.user_id:
        create_notification(
            db,
            user_id=cust.user_id,
            category="customer_confirmation",
            title="Action Required: Confirm Flagged Transaction",
            message=body.prompt_message,
            severity="high",
            resource_type="transaction",
            resource_id=body.transaction_id,
        )
    record_audit_log(
        db,
        action="CUSTOMER_CONFIRMATION_REQUESTED",
        resource_type="investigation_case",
        resource_id=c.id,
        user_id=actor.id,
        user_email=actor.email,
        updated_values={"transaction_id": body.transaction_id},
    )
    db.commit()
    db.refresh(conf)
    return {"id": conf.id, "status": conf.status}


@router.post("/{case_id}/recommend")
def submit_recommendation(
    case_id: str,
    body: SubmitRecommendationBody,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Case not found", "NOT_FOUND")

    c.findings = sanitize_text(body.findings) or body.findings
    c.recommended_action = body.recommended_action
    prev = c.status

    if body.recommended_action == "mark_legitimate":
        c.status = "legitimate_transaction"
        c.resolution_summary = c.findings
        c.resolved_at = datetime.now(timezone.utc)
        for ca in c.case_alerts:
            al = db.query(FraudAlert).filter(FraudAlert.id == ca.alert_id).first()
            if al:
                al.status = "false_positive"
                al.resolution_notes = c.findings
        db.add(
            CaseStatusHistory(
                case_id=c.id,
                changed_by=actor.id,
                previous_status=prev,
                new_status="legitimate_transaction",
                reason=f"Marked legitimate: {body.findings[:200]}",
            )
        )
        record_audit_log(
            db,
            action="CASE_MARKED_LEGITIMATE",
            resource_type="investigation_case",
            resource_id=c.id,
            user_id=actor.id,
            user_email=actor.email,
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        return {"case_status": c.status, "approval_request": None}

    # Sensitive action -> requires manager approval
    txn_id = body.transaction_id or (c.case_transactions[0].transaction_id if c.case_transactions else None)
    acct_id = body.account_id
    if not acct_id and txn_id:
        txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
        if txn:
            acct_id = txn.sender_account_id

    cnt = db.query(ApprovalRequest).count() + 1
    req_code = f"APR-{datetime.now(timezone.utc).year}-{cnt:05d}"
    while db.query(ApprovalRequest).filter(ApprovalRequest.request_code == req_code).first():
        cnt += 1
        req_code = f"APR-{datetime.now(timezone.utc).year}-{cnt:05d}"

    approval = ApprovalRequest(
        request_code=req_code,
        requested_action=body.recommended_action,
        requested_by=actor.id,
        case_id=c.id,
        transaction_id=txn_id,
        account_id=acct_id,
        supporting_evidence=sanitize_text(body.supporting_evidence) or c.findings,
        reason=c.findings,
        status="pending",
    )
    db.add(approval)
    c.status = "awaiting_approval"

    for ca in c.case_alerts:
        al = db.query(FraudAlert).filter(FraudAlert.id == ca.alert_id).first()
        if al:
            al.status = "awaiting_manager_approval"

    db.add(
        CaseStatusHistory(
            case_id=c.id,
            changed_by=actor.id,
            previous_status=prev,
            new_status="awaiting_approval",
            reason=f"Submitted for manager approval ({body.recommended_action}): {body.findings[:200]}",
        )
    )
    notify_roles(
        db,
        roles=["fraud_manager", "admin"],
        category="pending_approval",
        title=f"Approval Requested: {req_code}",
        message=f"{actor.full_name} recommended '{body.recommended_action}' for case {c.case_number}.",
        severity="high",
        resource_type="approval_request",
        resource_id=approval.id,
    )
    record_audit_log(
        db,
        action="APPROVAL_REQUESTED",
        resource_type="approval_request",
        resource_id=approval.id,
        user_id=actor.id,
        user_email=actor.email,
        updated_values={"request_code": req_code, "action": body.recommended_action, "case_id": c.id},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(approval)
    return {
        "case_status": c.status,
        "approval_request": {
            "id": approval.id,
            "request_code": approval.request_code,
            "requested_action": approval.requested_action,
            "status": approval.status,
        },
    }


@router.patch("/{case_id}/status")
def update_case_status(
    case_id: str,
    body: CaseStatusUpdateBody,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
    if not c:
        raise AppException(404, "Case not found", "NOT_FOUND")
    allowed = VALID_CASE_TRANSITIONS.get(c.status, set())
    if body.status != c.status and body.status not in allowed:
        raise AppException(400, f"Invalid case transition '{c.status}' -> '{body.status}'", "INVALID_TRANSITION")

    # Closing confirmed fraud requires manager/admin
    if body.status in ("confirmed_fraud", "closed") and c.status == "confirmed_fraud" and actor.role.name == "fraud_analyst":
        raise AppException(403, "Manager approval required to close confirmed fraud cases", "MANAGER_REQUIRED")
    if body.status == "reopened" and actor.role.name not in ("admin", "fraud_manager"):
        raise AppException(403, "Only fraud managers or administrators can reopen closed cases", "MANAGER_REQUIRED")

    prev = c.status
    c.status = body.status
    if body.resolution_summary:
        c.resolution_summary = sanitize_text(body.resolution_summary)
    now = datetime.now(timezone.utc)
    if body.status in ("resolved", "confirmed_fraud", "legitimate_transaction") and not c.resolved_at:
        c.resolved_at = now
    if body.status == "closed":
        c.closed_at = now
        for ca in c.case_alerts:
            al = db.query(FraudAlert).filter(FraudAlert.id == ca.alert_id).first()
            if al and al.status not in ("resolved", "false_positive", "closed"):
                al.status = "closed"

    db.add(
        CaseStatusHistory(
            case_id=c.id,
            changed_by=actor.id,
            previous_status=prev,
            new_status=body.status,
            reason=sanitize_text(body.reason) or body.reason,
        )
    )
    record_audit_log(
        db,
        action="CASE_STATUS_UPDATED",
        resource_type="investigation_case",
        resource_id=c.id,
        user_id=actor.id,
        user_email=actor.email,
        previous_values={"status": prev},
        updated_values={"status": body.status, "reason": body.reason},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"id": c.id, "status": c.status}

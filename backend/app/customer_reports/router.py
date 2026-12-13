from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user, get_customer_for_user, require_roles
from app.core.exceptions import AppException
from app.core.security import from_minor_units, safe_resolve_upload_path, sanitize_text
from app.models.auth import User
from app.models.customer import Customer
from app.models.investigation import (
    CaseAlert,
    CaseStatusHistory,
    CaseTransaction,
    CustomerConfirmation,
    CustomerFraudReport,
    FraudAlert,
    InvestigationCase,
)
from app.models.transaction import Transaction
from app.notifications.service import notify_roles

router = APIRouter(prefix="/customer-reports", tags=["Customer Fraud Reporting"])


class ConfirmationResponseBody(BaseModel):
    decision: str = Field(pattern="^(confirmed_legitimate|disputed_fraud)$")
    customer_note: Optional[str] = Field(default=None, max_length=1000)


class ReportResponseBody(BaseModel):
    customer_response: str = Field(min_length=2, max_length=1000)


@router.get("")
def list_customer_reports(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(CustomerFraudReport)
    if current_user.role.name == "customer":
        cust = get_customer_for_user(db, current_user)
        if not cust:
            return []
        q = q.filter(CustomerFraudReport.customer_id == cust.id)

    reports = q.order_by(desc(CustomerFraudReport.created_at)).limit(100).all()
    txn_ids = [r.transaction_id for r in reports]
    txn_map = {t.id: t for t in db.query(Transaction).filter(Transaction.id.in_(txn_ids)).all()} if txn_ids else {}
    case_ids = [r.case_id for r in reports if r.case_id]
    case_map = {c.id: c for c in db.query(InvestigationCase).filter(InvestigationCase.id.in_(case_ids)).all()} if case_ids else {}

    return [
        {
            "id": r.id,
            "reference_number": r.reference_number,
            "customer_id": r.customer_id,
            "transaction_id": r.transaction_id,
            "transaction_ref": txn_map[r.transaction_id].transaction_ref if r.transaction_id in txn_map else None,
            "transaction_amount": str(from_minor_units(txn_map[r.transaction_id].amount_minor)) if r.transaction_id in txn_map else None,
            "category": r.category,
            "description": r.description,
            "evidence_file_name": r.evidence_file_name,
            "status": r.status,
            "case_number": case_map[r.case_id].case_number if r.case_id and r.case_id in case_map else None,
            "case_status": case_map[r.case_id].status if r.case_id and r.case_id in case_map else None,
            "customer_response": r.customer_response,
            "created_at": r.created_at.isoformat(),
        }
        for r in reports
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_fraud_report(
    request: Request,
    transaction_id: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    evidence: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("customer", "admin")),
):
    txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not txn:
        raise AppException(404, "Transaction not found", "TRANSACTION_NOT_FOUND")
    if current_user.role.name == "customer":
        cust = get_customer_for_user(db, current_user)
        if not cust or txn.customer_id != cust.id:
            raise AppException(403, "You can only report your own transactions", "FORBIDDEN")
    else:
        cust = db.query(Customer).filter(Customer.id == txn.customer_id).first()

    stored_name = None
    stored_path = None
    if evidence and evidence.filename:
        orig_name = Path(evidence.filename).name
        ext = Path(orig_name).suffix.lower()
        if ext not in {".pdf", ".png", ".jpg", ".jpeg", ".txt"}:
            raise AppException(400, "Unsupported evidence file type", "INVALID_FILE_TYPE")
        content = await evidence.read()
        if len(content) > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
            raise AppException(400, "File too large", "FILE_TOO_LARGE")
        dest = safe_resolve_upload_path(settings.upload_path, f"cust_{uuid.uuid4().hex}_{orig_name}")
        dest.write_bytes(content)
        stored_name = orig_name
        stored_path = str(dest)

    now = datetime.now(timezone.utc)
    cnt = db.query(CustomerFraudReport).count() + 1
    ref_num = f"RPT-{now.year}-{cnt:05d}"
    while db.query(CustomerFraudReport).filter(CustomerFraudReport.reference_number == ref_num).first():
        cnt += 1
        ref_num = f"RPT-{now.year}-{cnt:05d}"

    # Automatically create investigation case & link transaction/alert
    case_cnt = db.query(InvestigationCase).count() + 1
    case_num = f"CASE-{now.year}-{case_cnt:05d}"
    while db.query(InvestigationCase).filter(InvestigationCase.case_number == case_num).first():
        case_cnt += 1
        case_num = f"CASE-{now.year}-{case_cnt:05d}"

    case = InvestigationCase(
        case_number=case_num,
        title=f"Customer Fraud Report {ref_num}: {txn.transaction_ref}",
        description=sanitize_text(description),
        customer_id=cust.id,
        priority="high",
        status="open",
        deadline_at=now + timedelta(hours=24),
    )
    db.add(case)
    db.flush()
    db.add(CaseTransaction(case_id=case.id, transaction_id=txn.id))

    alert = db.query(FraudAlert).filter(FraudAlert.transaction_id == txn.id).first()
    if alert:
        db.add(CaseAlert(case_id=case.id, alert_id=alert.id))
        alert.status = "under_investigation"

    db.add(
        CaseStatusHistory(
            case_id=case.id,
            changed_by=current_user.id,
            previous_status=None,
            new_status="open",
            reason=f"Automatically opened from customer fraud report {ref_num} ({category})",
        )
    )

    report = CustomerFraudReport(
        reference_number=ref_num,
        customer_id=cust.id,
        transaction_id=txn.id,
        case_id=case.id,
        category=category,
        description=sanitize_text(description) or description,
        evidence_file_name=stored_name,
        evidence_file_path=stored_path,
        status="under_review",
    )
    db.add(report)

    notify_roles(
        db,
        roles=["fraud_analyst", "fraud_manager"],
        category="customer_report",
        title=f"New Customer Fraud Report {ref_num}",
        message=f"{cust.full_name} reported {txn.transaction_ref} as {category.replace('_', ' ')}.",
        severity="high",
        resource_type="investigation_case",
        resource_id=case.id,
    )
    record_audit_log(
        db,
        action="CUSTOMER_FRAUD_REPORT_SUBMITTED",
        resource_type="customer_fraud_report",
        resource_id=report.id,
        user_id=current_user.id,
        user_email=current_user.email,
        updated_values={"reference_number": ref_num, "transaction_id": txn.id, "case_number": case.case_number},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(report)
    return {
        "id": report.id,
        "reference_number": report.reference_number,
        "status": report.status,
        "case_number": case.case_number,
    }


@router.patch("/{report_id}/respond")
def respond_to_report(
    report_id: str,
    body: ReportResponseBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("customer")),
):
    cust = get_customer_for_user(db, current_user)
    rpt = db.query(CustomerFraudReport).filter(CustomerFraudReport.id == report_id).first()
    if not rpt or not cust or rpt.customer_id != cust.id:
        raise AppException(404, "Report not found", "NOT_FOUND")
    rpt.customer_response = sanitize_text(body.customer_response)
    rpt.status = "under_review"
    db.commit()
    return {"id": rpt.id, "status": rpt.status}


@router.get("/confirmations")
def list_customer_confirmations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(CustomerConfirmation)
    if current_user.role.name == "customer":
        cust = get_customer_for_user(db, current_user)
        if not cust:
            return []
        q = q.filter(CustomerConfirmation.customer_id == cust.id)
    rows = q.order_by(desc(CustomerConfirmation.created_at)).limit(50).all()
    txn_ids = [r.transaction_id for r in rows]
    txn_map = {t.id: t for t in db.query(Transaction).filter(Transaction.id.in_(txn_ids)).all()} if txn_ids else {}
    return [
        {
            "id": r.id,
            "transaction_id": r.transaction_id,
            "transaction_ref": txn_map[r.transaction_id].transaction_ref if r.transaction_id in txn_map else None,
            "transaction_amount": str(from_minor_units(txn_map[r.transaction_id].amount_minor)) if r.transaction_id in txn_map else None,
            "prompt_message": r.prompt_message,
            "status": r.status,
            "customer_note": r.customer_note,
            "responded_at": r.responded_at.isoformat() if r.responded_at else None,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/confirmations/{confirmation_id}/respond")
def respond_to_confirmation(
    confirmation_id: str,
    body: ConfirmationResponseBody,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("customer")),
):
    cust = get_customer_for_user(db, current_user)
    conf = db.query(CustomerConfirmation).filter(CustomerConfirmation.id == confirmation_id).first()
    if not conf or not cust or conf.customer_id != cust.id:
        raise AppException(404, "Confirmation request not found", "NOT_FOUND")
    if conf.status != "pending":
        raise AppException(400, "Confirmation already submitted", "ALREADY_RESPONDED")

    conf.status = body.decision
    conf.customer_note = sanitize_text(body.customer_note)
    conf.responded_at = datetime.now(timezone.utc)

    if conf.case_id:
        case = db.query(InvestigationCase).filter(InvestigationCase.id == conf.case_id).first()
        if case:
            prev = case.status
            case.status = "investigating"
            if body.decision == "disputed_fraud":
                case.priority = "critical"
            db.add(
                CaseStatusHistory(
                    case_id=case.id,
                    changed_by=current_user.id,
                    previous_status=prev,
                    new_status="investigating",
                    reason=f"Customer responded: {body.decision}. {body.customer_note or ''}",
                )
            )
    if conf.alert_id:
        al = db.query(FraudAlert).filter(FraudAlert.id == conf.alert_id).first()
        if al:
            al.status = "escalated" if body.decision == "disputed_fraud" else "under_investigation"

    notify_roles(
        db,
        roles=["fraud_analyst", "fraud_manager"],
        category="customer_confirmation",
        title=f"Customer {body.decision.replace('_', ' ')}",
        message=f"{cust.full_name} responded '{body.decision}' for transaction confirmation.",
        severity="high" if body.decision == "disputed_fraud" else "info",
        resource_type="transaction",
        resource_id=conf.transaction_id,
    )
    record_audit_log(
        db,
        action="CUSTOMER_CONFIRMATION_RESPONDED",
        resource_type="customer_confirmation",
        resource_id=conf.id,
        user_id=current_user.id,
        user_email=current_user.email,
        updated_values={"decision": body.decision},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"id": conf.id, "status": conf.status}

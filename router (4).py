from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import sanitize_text
from app.models.auth import User
from app.models.customer import Account, Customer
from app.models.fraud import FraudRule, FraudRuleVersion
from app.models.investigation import (
    ApprovalRequest,
    CaseStatusHistory,
    FraudAlert,
    InvestigationCase,
)
from app.models.transaction import LedgerEntry, Transaction
from app.notifications.service import create_notification
from app.transactions.service import reverse_transaction_atomic

router = APIRouter(prefix="/approvals", tags=["Approvals"])


class ApprovalCreateRequest(BaseModel):
    requested_action: str = Field(
        pattern="^(permanent_block_transaction|suspend_account|freeze_account|reactivate_account|close_confirmed_fraud_case|reverse_transaction|critical_rule_change)$"
    )
    case_id: Optional[str] = None
    transaction_id: Optional[str] = None
    account_id: Optional[str] = None
    supporting_evidence: Optional[str] = None
    reason: str = Field(min_length=5, max_length=1000)


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    decision_comments: str = Field(min_length=3, max_length=1000)


@router.get("")
def list_approvals(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    q = db.query(ApprovalRequest)
    if status_filter:
        q = q.filter(ApprovalRequest.status == status_filter)
    total = q.count()
    items = q.order_by(desc(ApprovalRequest.created_at)).offset((page - 1) * page_size).limit(page_size).all()
    user_ids = list({u for r in items for u in (r.requested_by, r.reviewed_by) if u})
    user_map = {u.id: u.full_name for u in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": r.id,
                "request_code": r.request_code,
                "requested_action": r.requested_action,
                "requested_by": r.requested_by,
                "requested_by_name": user_map.get(r.requested_by, "Staff"),
                "reviewed_by": r.reviewed_by,
                "reviewed_by_name": user_map.get(r.reviewed_by) if r.reviewed_by else None,
                "case_id": r.case_id,
                "transaction_id": r.transaction_id,
                "account_id": r.account_id,
                "supporting_evidence": r.supporting_evidence,
                "reason": r.reason,
                "status": r.status,
                "decision_comments": r.decision_comments,
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
                "executed_at": r.executed_at.isoformat() if r.executed_at else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in items
        ],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_approval_request(
    body: ApprovalCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    cnt = db.query(ApprovalRequest).count() + 1
    req_code = f"APR-{datetime.now(timezone.utc).year}-{cnt:05d}"
    while db.query(ApprovalRequest).filter(ApprovalRequest.request_code == req_code).first():
        cnt += 1
        req_code = f"APR-{datetime.now(timezone.utc).year}-{cnt:05d}"

    req = ApprovalRequest(
        request_code=req_code,
        requested_action=body.requested_action,
        requested_by=actor.id,
        case_id=body.case_id,
        transaction_id=body.transaction_id,
        account_id=body.account_id,
        supporting_evidence=sanitize_text(body.supporting_evidence),
        reason=sanitize_text(body.reason) or body.reason,
        status="pending",
    )
    db.add(req)
    record_audit_log(
        db,
        action="APPROVAL_CREATED",
        resource_type="approval_request",
        resource_id=req.id,
        user_id=actor.id,
        user_email=actor.email,
        updated_values={"request_code": req_code, "requested_action": body.requested_action},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(req)
    return {"id": req.id, "request_code": req.request_code, "status": req.status}


@router.post("/{approval_id}/decide")
def decide_approval(
    approval_id: str,
    body: ApprovalDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    manager: User = Depends(require_roles("admin", "fraud_manager")),
):
    req = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).first()
    if not req:
        raise AppException(404, "Approval request not found", "NOT_FOUND")
    if req.status != "pending" or req.executed_at is not None:
        raise AppException(400, f"Approval request has already been {req.status}", "ALREADY_DECIDED")
    if req.requested_by == manager.id:
        raise AppException(403, "Users cannot approve or reject their own requests", "SELF_APPROVAL_FORBIDDEN")

    now = datetime.now(timezone.utc)
    req.reviewed_by = manager.id
    req.status = body.decision
    req.decision_comments = sanitize_text(body.decision_comments) or body.decision_comments
    req.reviewed_at = now

    if body.decision == "approved":
        action = req.requested_action
        if action == "permanent_block_transaction" and req.transaction_id:
            txn = db.query(Transaction).filter(Transaction.id == req.transaction_id).first()
            if txn:
                prev_t = txn.status
                # If on hold, release reserved available_balance only if not debited, else keep balance intact and mark blocked
                if prev_t == "on_hold" and txn.transaction_type != "deposit":
                    acct = db.query(Account).filter(Account.id == txn.sender_account_id).first()
                    if acct:
                        acct.available_balance_minor += txn.amount_minor
                        db.add(
                            LedgerEntry(
                                transaction_id=txn.id,
                                account_id=acct.id,
                                entry_type="release",
                                amount_minor=txn.amount_minor,
                                balance_after_minor=acct.available_balance_minor,
                                currency=acct.currency,
                                description=f"Hold released upon permanent block of {txn.transaction_ref}",
                            )
                        )
                txn.status = "blocked"
                cust = db.query(Customer).filter(Customer.id == txn.customer_id).first()
                if cust:
                    cust.fraud_history_count += 1
                    cust.risk_classification = "high" if cust.risk_classification in ("low", "medium") else cust.risk_classification
                    if cust.user_id:
                        create_notification(
                            db,
                            user_id=cust.user_id,
                            category="account_restriction",
                            title=f"Transaction {txn.transaction_ref} Blocked",
                            message=f"Your flagged transaction was permanently blocked following investigation. {req.decision_comments}",
                            severity="high",
                            resource_type="transaction",
                            resource_id=txn.id,
                        )
        elif action == "reverse_transaction" and req.transaction_id:
            txn = db.query(Transaction).filter(Transaction.id == req.transaction_id).first()
            if txn and txn.status != "reversed":
                reverse_transaction_atomic(db, txn, manager, req.decision_comments)
        elif action in ("suspend_account", "freeze_account", "reactivate_account") and req.account_id:
            acct = db.query(Account).filter(Account.id == req.account_id).first()
            if acct:
                acct.status = (
                    "suspended" if action == "suspend_account" else ("frozen" if action == "freeze_account" else "active")
                )
                acct.restriction_reason = None if action == "reactivate_account" else req.reason
                cust = db.query(Customer).filter(Customer.id == acct.customer_id).first()
                if cust and cust.user_id:
                    create_notification(
                        db,
                        user_id=cust.user_id,
                        category="account_restriction",
                        title=f"Account {acct.account_number} {acct.status}",
                        message=req.decision_comments,
                        severity="high" if acct.status != "active" else "info",
                        resource_type="account",
                        resource_id=acct.id,
                    )
        elif action == "critical_rule_change" and req.rule_id:
            rule = db.query(FraudRule).filter(FraudRule.id == req.rule_id).first()
            if rule:
                p = req.payload or {}
                if "threshold_config" in p:
                    rule.threshold_config = p["threshold_config"]
                if "weight" in p:
                    rule.weight = p["weight"]
                if "enabled" in p:
                    rule.enabled = p["enabled"]
                if "severity" in p:
                    rule.severity = p["severity"]
                rule.version += 1
                db.add(
                    FraudRuleVersion(
                        rule_id=rule.id,
                        version=rule.version,
                        threshold_config=rule.threshold_config,
                        weight=rule.weight,
                        severity=rule.severity,
                        enabled=rule.enabled,
                        change_reason=req.reason,
                        changed_by=manager.id,
                    )
                )

        if req.case_id:
            case = db.query(InvestigationCase).filter(InvestigationCase.id == req.case_id).first()
            if case:
                prev_c = case.status
                case.assigned_manager_id = manager.id
                case.status = "confirmed_fraud" if action != "reactivate_account" else "resolved"
                case.resolution_summary = req.decision_comments
                case.resolved_at = now
                if action == "close_confirmed_fraud_case":
                    case.status = "closed"
                    case.closed_at = now
                db.add(
                    CaseStatusHistory(
                        case_id=case.id,
                        changed_by=manager.id,
                        previous_status=prev_c,
                        new_status=case.status,
                        reason=f"Manager approved {action}: {req.decision_comments}",
                    )
                )
                for ca in case.case_alerts:
                    al = db.query(FraudAlert).filter(FraudAlert.id == ca.alert_id).first()
                    if al:
                        al.status = "resolved"
                        al.resolution_notes = req.decision_comments
        req.executed_at = now
    else:
        if req.case_id:
            case = db.query(InvestigationCase).filter(InvestigationCase.id == req.case_id).first()
            if case:
                prev_c = case.status
                case.status = "investigating"
                db.add(
                    CaseStatusHistory(
                        case_id=case.id,
                        changed_by=manager.id,
                        previous_status=prev_c,
                        new_status="investigating",
                        reason=f"Manager rejected {req.requested_action}: {req.decision_comments}",
                    )
                )

    create_notification(
        db,
        user_id=req.requested_by,
        category="approval_decision",
        title=f"Approval {req.request_code} {body.decision.upper()}",
        message=f"Manager {manager.full_name} {body.decision} '{req.requested_action}': {body.decision_comments}",
        severity="info" if body.decision == "approved" else "warning",
        resource_type="approval_request",
        resource_id=req.id,
    )
    record_audit_log(
        db,
        action=f"APPROVAL_{body.decision.upper()}",
        resource_type="approval_request",
        resource_id=req.id,
        user_id=manager.id,
        user_email=manager.email,
        previous_values={"status": "pending"},
        updated_values={"status": req.status, "action": req.requested_action, "comments": req.decision_comments},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"id": req.id, "request_code": req.request_code, "status": req.status, "executed_at": req.executed_at.isoformat() if req.executed_at else None}

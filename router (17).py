from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.fraud_detection.engine import evaluate_transaction_risk
from app.models.auth import User
from app.models.customer import Account, Customer, Merchant
from app.models.fraud import RiskAssessment
from app.models.transaction import Transaction

router = APIRouter(prefix="/risk-assessments", tags=["Risk Assessments"])


@router.get("")
def list_risk_assessments(
    risk_level: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    q = db.query(RiskAssessment)
    if risk_level:
        q = q.filter(RiskAssessment.risk_level == risk_level)
    total = q.count()
    items = (
        q.order_by(desc(RiskAssessment.evaluated_at))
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
                "id": a.id,
                "transaction_id": a.transaction_id,
                "risk_score": a.risk_score,
                "risk_level": a.risk_level,
                "recommended_action": a.recommended_action,
                "rule_config_version": a.rule_config_version,
                "is_recalculation": a.is_recalculation,
                "evaluated_at": a.evaluated_at.isoformat(),
            }
            for a in items
        ],
    }


@router.post("/recalculate/{transaction_id}")
def recalculate_transaction_risk(
    transaction_id: str,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not txn:
        raise AppException(404, "Transaction not found", "NOT_FOUND")
    account = db.query(Account).filter(Account.id == txn.sender_account_id).first()
    customer = db.query(Customer).filter(Customer.id == txn.customer_id).first()
    merchant = db.query(Merchant).filter(Merchant.id == txn.merchant_id).first() if txn.merchant_id else None

    prev_score = txn.risk_score
    assessment = evaluate_transaction_risk(db, txn, account, customer, merchant, is_recalculation=True)
    record_audit_log(
        db,
        action="RISK_RECALCULATED",
        resource_type="risk_assessment",
        resource_id=assessment.id,
        user_id=staff.id,
        user_email=staff.email,
        previous_values={"risk_score": prev_score},
        updated_values={"risk_score": assessment.risk_score, "risk_level": assessment.risk_level},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {
        "id": assessment.id,
        "transaction_id": txn.id,
        "risk_score": assessment.risk_score,
        "risk_level": assessment.risk_level,
        "explanation_summary": assessment.explanation_summary,
        "is_recalculation": True,
        "evaluated_at": assessment.evaluated_at.isoformat(),
    }

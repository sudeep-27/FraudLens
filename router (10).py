from typing import Optional
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import sanitize_text
from app.models.auth import User
from app.models.fraud import FraudRule, FraudRuleVersion, RuleEvaluation
from app.models.investigation import ApprovalRequest
from app.models.system import SystemSetting

router = APIRouter(prefix="/fraud-rules", tags=["Fraud Rules"])


class UpdateRuleRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = None
    threshold_config: Optional[dict] = None
    weight: Optional[int] = Field(default=None, ge=0, le=100)
    severity: Optional[str] = Field(default=None, pattern="^(low|medium|high|critical)$")
    enabled: Optional[bool] = None
    change_reason: str = Field(min_length=3, max_length=255)


def _serialize_rule(r: FraudRule, db: Session) -> dict:
    total_evals = db.query(func.count(RuleEvaluation.id)).filter(RuleEvaluation.rule_id == r.id).scalar() or 0
    triggered_count = (
        db.query(func.count(RuleEvaluation.id))
        .filter(RuleEvaluation.rule_id == r.id, RuleEvaluation.triggered.is_(True))
        .scalar()
        or 0
    )
    return {
        "id": r.id,
        "rule_code": r.rule_code,
        "name": r.name,
        "category": r.category,
        "description": r.description,
        "threshold_config": r.threshold_config,
        "weight": r.weight,
        "severity": r.severity,
        "enabled": r.enabled,
        "version": r.version,
        "total_evaluations": total_evals,
        "triggered_count": triggered_count,
        "updated_at": r.updated_at.isoformat(),
    }


@router.get("")
def list_fraud_rules(
    category: Optional[str] = None,
    enabled: Optional[bool] = None,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    q = db.query(FraudRule)
    if category:
        q = q.filter(FraudRule.category == category)
    if enabled is not None:
        q = q.filter(FraudRule.enabled.is_(enabled))
    rules = q.order_by(FraudRule.rule_code).all()
    return [_serialize_rule(r, db) for r in rules]


@router.get("/{rule_id}")
def get_fraud_rule_detail(
    rule_id: str,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    rule = db.query(FraudRule).filter(FraudRule.id == rule_id).first()
    if not rule:
        raise AppException(404, "Fraud rule not found", "NOT_FOUND")
    versions = (
        db.query(FraudRuleVersion)
        .filter(FraudRuleVersion.rule_id == rule.id)
        .order_by(desc(FraudRuleVersion.version))
        .all()
    )
    recent_evals = (
        db.query(RuleEvaluation)
        .filter(RuleEvaluation.rule_id == rule.id, RuleEvaluation.triggered.is_(True))
        .order_by(desc(RuleEvaluation.evaluated_at))
        .limit(20)
        .all()
    )
    data = _serialize_rule(rule, db)
    data["versions"] = [
        {
            "id": v.id,
            "version": v.version,
            "threshold_config": v.threshold_config,
            "weight": v.weight,
            "severity": v.severity,
            "enabled": v.enabled,
            "change_reason": v.change_reason,
            "created_at": v.created_at.isoformat(),
        }
        for v in versions
    ]
    data["recent_executions"] = [
        {
            "id": e.id,
            "transaction_id": e.transaction_id,
            "rule_version": e.rule_version,
            "triggered": e.triggered,
            "capped_contribution": e.capped_contribution,
            "evidence": e.evidence,
            "evaluated_at": e.evaluated_at.isoformat(),
        }
        for e in recent_evals
    ]
    return data


@router.patch("/{rule_id}")
def update_fraud_rule(
    rule_id: str,
    body: UpdateRuleRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
):
    rule = db.query(FraudRule).filter(FraudRule.id == rule_id).first()
    if not rule:
        raise AppException(404, "Fraud rule not found", "NOT_FOUND")

    policy_row = db.query(SystemSetting).filter(SystemSetting.key == "critical_rule_requires_approval").first()
    requires_approval = bool(policy_row and policy_row.value.get("enabled", False))
    if requires_approval and rule.severity == "critical":
        cnt = db.query(ApprovalRequest).count() + 1
        req_code = f"APR-{cnt:05d}"
        approval = ApprovalRequest(
            request_code=req_code,
            requested_action="critical_rule_change",
            requested_by=admin.id,
            rule_id=rule.id,
            payload=body.model_dump(exclude_none=True),
            reason=body.change_reason,
            status="pending",
        )
        db.add(approval)
        record_audit_log(
            db,
            action="RULE_CHANGE_APPROVAL_REQUESTED",
            resource_type="fraud_rule",
            resource_id=rule.id,
            user_id=admin.id,
            user_email=admin.email,
            updated_values={"approval_code": req_code},
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        return {"pending_approval": True, "approval_id": approval.id, "request_code": req_code, "rule": _serialize_rule(rule, db)}

    prev = {
        "weight": rule.weight,
        "severity": rule.severity,
        "enabled": rule.enabled,
        "threshold_config": rule.threshold_config,
        "version": rule.version,
    }
    if body.name is not None:
        rule.name = sanitize_text(body.name) or rule.name
    if body.description is not None:
        rule.description = sanitize_text(body.description) or rule.description
    if body.threshold_config is not None:
        rule.threshold_config = body.threshold_config
    if body.weight is not None:
        rule.weight = body.weight
    if body.severity is not None:
        rule.severity = body.severity
    if body.enabled is not None:
        rule.enabled = body.enabled

    rule.version += 1
    rule.modified_by = admin.id

    db.add(
        FraudRuleVersion(
            rule_id=rule.id,
            version=rule.version,
            threshold_config=rule.threshold_config,
            weight=rule.weight,
            severity=rule.severity,
            enabled=rule.enabled,
            change_reason=sanitize_text(body.change_reason),
            changed_by=admin.id,
        )
    )
    record_audit_log(
        db,
        action="FRAUD_RULE_UPDATED",
        resource_type="fraud_rule",
        resource_id=rule.id,
        user_id=admin.id,
        user_email=admin.email,
        previous_values=prev,
        updated_values={
            "weight": rule.weight,
            "severity": rule.severity,
            "enabled": rule.enabled,
            "threshold_config": rule.threshold_config,
            "version": rule.version,
            "reason": body.change_reason,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(rule)
    return _serialize_rule(rule, db)

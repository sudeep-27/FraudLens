from typing import Optional
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.models.auth import User
from app.models.fraud import FraudRule, RuleEvaluation
from app.models.system import EvaluationRun
from app.models.transaction import Transaction

router = APIRouter(prefix="/evaluations", tags=["Model & Rule Evaluation"])


class RunEvaluationRequest(BaseModel):
    run_name: str = Field(default="Synthetic Dataset Rule Evaluation", min_length=3, max_length=150)
    risk_threshold: int = Field(default=60, ge=1, le=100)
    notes: Optional[str] = None


@router.get("")
def list_evaluation_runs(
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_manager", "fraud_analyst")),
):
    runs = db.query(EvaluationRun).order_by(desc(EvaluationRun.created_at)).limit(30).all()
    return [
        {
            "id": r.id,
            "run_name": r.run_name,
            "dataset_scope": r.dataset_scope,
            "risk_threshold": r.risk_threshold,
            "total_evaluated": r.total_evaluated,
            "true_positives": r.true_positives,
            "true_negatives": r.true_negatives,
            "false_positives": r.false_positives,
            "false_negatives": r.false_negatives,
            "precision": r.precision,
            "recall": r.recall,
            "f1_score": r.f1_score,
            "accuracy": r.accuracy,
            "false_positive_rate": r.false_positive_rate,
            "rule_metrics": r.rule_metrics,
            "notes": r.notes,
            "created_at": r.created_at.isoformat(),
        }
        for r in runs
    ]


@router.post("/run")
def execute_evaluation(
    body: RunEvaluationRequest,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles("admin", "fraud_manager")),
):
    labelled_txns = (
        db.query(Transaction)
        .filter(Transaction.synthetic_label.in_(["fraud", "legitimate"]))
        .all()
    )
    if not labelled_txns:
        raise AppException(
            400,
            "No labelled synthetic transactions found. Run the Transaction Simulator or import a labelled dataset first.",
            "NO_LABELLED_DATA",
        )

    tp = tn = fp = fn = 0
    for t in labelled_txns:
        actual_fraud = t.synthetic_label == "fraud"
        predicted_fraud = t.risk_score >= body.risk_threshold
        if actual_fraud and predicted_fraud:
            tp += 1
        elif not actual_fraud and not predicted_fraud:
            tn += 1
        elif not actual_fraud and predicted_fraud:
            fp += 1
        else:
            fn += 1

    total = len(labelled_txns)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    accuracy = (tp + tn) / total if total > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

    # Per-rule breakdown against labelled dataset
    txn_label_map = {t.id: (t.synthetic_label == "fraud") for t in labelled_txns}
    rules = db.query(FraudRule).all()
    rule_metrics = {}
    evals = (
        db.query(RuleEvaluation)
        .filter(RuleEvaluation.transaction_id.in_(list(txn_label_map.keys())), RuleEvaluation.triggered.is_(True))
        .all()
    )
    hits_by_rule = {}
    for ev in evals:
        hits_by_rule.setdefault(ev.rule_code, {"tp": 0, "fp": 0})
        if txn_label_map.get(ev.transaction_id):
            hits_by_rule[ev.rule_code]["tp"] += 1
        else:
            hits_by_rule[ev.rule_code]["fp"] += 1

    for r in rules:
        h = hits_by_rule.get(r.rule_code, {"tp": 0, "fp": 0})
        tot_hits = h["tp"] + h["fp"]
        rule_metrics[r.rule_code] = {
            "rule_name": r.name,
            "triggers": tot_hits,
            "true_positives": h["tp"],
            "false_positives": h["fp"],
            "hit_precision": round(h["tp"] / tot_hits, 4) if tot_hits > 0 else 0.0,
        }

    run = EvaluationRun(
        run_name=body.run_name,
        executed_by=staff.id,
        dataset_scope="synthetic_labelled",
        risk_threshold=body.risk_threshold,
        total_evaluated=total,
        true_positives=tp,
        true_negatives=tn,
        false_positives=fp,
        false_negatives=fn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1_score=round(f1, 4),
        accuracy=round(accuracy, 4),
        false_positive_rate=round(fpr, 4),
        rule_metrics=rule_metrics,
        notes=body.notes
        or "Evaluated on synthetic labelled dataset only. Represents rule configuration effectiveness on simulated scenarios, not real-world banking accuracy.",
    )
    db.add(run)
    record_audit_log(
        db,
        action="EVALUATION_RUN_EXECUTED",
        resource_type="evaluation_run",
        resource_id=run.id,
        user_id=staff.id,
        user_email=staff.email,
        updated_values={"threshold": body.risk_threshold, "f1": run.f1_score, "precision": run.precision, "recall": run.recall},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(run)
    return {
        "id": run.id,
        "run_name": run.run_name,
        "risk_threshold": run.risk_threshold,
        "total_evaluated": run.total_evaluated,
        "confusion_matrix": {
            "true_positives": tp,
            "true_negatives": tn,
            "false_positives": fp,
            "false_negatives": fn,
        },
        "precision": run.precision,
        "recall": run.recall,
        "f1_score": run.f1_score,
        "accuracy": run.accuracy,
        "false_positive_rate": run.false_positive_rate,
        "rule_metrics": run.rule_metrics,
        "notes": run.notes,
        "created_at": run.created_at.isoformat(),
    }

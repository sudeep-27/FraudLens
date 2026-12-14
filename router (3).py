from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, get_customer_for_user, require_roles
from app.core.security import from_minor_units
from app.models.auth import Role, User
from app.models.customer import Account, Customer
from app.models.fraud import RuleEvaluation
from app.models.investigation import (
    ApprovalRequest,
    CustomerFraudReport,
    FraudAlert,
    InvestigationCase,
)
from app.models.system import AuditLog, Notification
from app.models.transaction import Transaction

router = APIRouter(prefix="/analytics", tags=["Analytics & Dashboards"])


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


@router.get("/dashboard")
def get_role_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role = current_user.role.name if current_user.role else "customer"
    now = datetime.now(timezone.utc)

    if role == "customer":
        cust = get_customer_for_user(db, current_user)
        if not cust:
            return {"role": "customer", "accounts": [], "kpis": {}, "recent_transactions": [], "reports": []}
        accounts = db.query(Account).filter(Account.customer_id == cust.id).all()
        total_bal = sum(a.balance_minor for a in accounts)
        avail_bal = sum(a.available_balance_minor for a in accounts)

        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        txns = (
            db.query(Transaction)
            .filter(Transaction.customer_id == cust.id)
            .order_by(desc(Transaction.transaction_timestamp))
            .limit(100)
            .all()
        )
        monthly_spent_minor = sum(
            t.amount_minor
            for t in txns
            if _ensure_utc(t.transaction_timestamp) >= month_start
            and t.transaction_type != "deposit"
            and t.status not in ("failed", "blocked", "reversed")
        )
        cat_totals = defaultdict(float)
        for t in txns:
            if t.transaction_type != "deposit":
                cat_totals[t.merchant_category] += float(from_minor_units(t.amount_minor))

        unread_notifs = (
            db.query(Notification)
            .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
            .count()
        )
        reports = (
            db.query(CustomerFraudReport)
            .filter(CustomerFraudReport.customer_id == cust.id)
            .order_by(desc(CustomerFraudReport.created_at))
            .limit(5)
            .all()
        )
        return {
            "role": "customer",
            "kpis": {
                "total_balance": str(from_minor_units(total_bal)),
                "available_balance": str(from_minor_units(avail_bal)),
                "monthly_spending": str(round(monthly_spent_minor / 100.0, 2)),
                "account_count": len(accounts),
                "unread_notifications": unread_notifs,
                "open_reports": sum(1 for r in reports if r.status in ("submitted", "under_review", "awaiting_customer")),
            },
            "accounts": [
                {
                    "id": a.id,
                    "account_number": a.account_number,
                    "account_type": a.account_type,
                    "currency": a.currency,
                    "balance": str(from_minor_units(a.balance_minor)),
                    "available_balance": str(from_minor_units(a.available_balance_minor)),
                    "status": a.status,
                }
                for a in accounts
            ],
            "spending_by_category": [{"category": k, "amount": round(v, 2)} for k, v in cat_totals.items()],
            "recent_transactions": [
                {
                    "id": t.id,
                    "transaction_ref": t.transaction_ref,
                    "amount": str(from_minor_units(t.amount_minor)),
                    "currency": t.currency,
                    "transaction_type": t.transaction_type,
                    "recipient_name": t.recipient_name or t.recipient_account_number or "Self",
                    "status": t.status,
                    "risk_level": t.risk_level,
                    "transaction_timestamp": t.transaction_timestamp.isoformat(),
                }
                for t in txns[:8]
            ],
            "reports": [
                {
                    "id": r.id,
                    "reference_number": r.reference_number,
                    "category": r.category,
                    "status": r.status,
                    "created_at": r.created_at.isoformat(),
                }
                for r in reports
            ],
        }

    # Shared staff aggregates
    total_txns = db.query(Transaction).count()
    total_val_minor = db.query(func.coalesce(func.sum(Transaction.amount_minor), 0)).scalar() or 0
    flagged_txns = db.query(Transaction).filter(Transaction.risk_level != "low").count()
    open_case_statuses = ["open", "assigned", "investigating", "awaiting_information", "awaiting_approval", "escalated", "reopened"]
    active_cases = db.query(InvestigationCase).filter(InvestigationCase.status.in_(open_case_statuses)).count()
    confirmed_fraud = db.query(InvestigationCase).filter(InvestigationCase.status == "confirmed_fraud").count()
    pending_approvals = db.query(ApprovalRequest).filter(ApprovalRequest.status == "pending").count()

    if role == "admin":
        total_users = db.query(User).count()
        active_customers = db.query(Customer).filter(Customer.status == "active").count()
        total_accounts = db.query(Account).count()
        recent_audit = db.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(10).all()
        return {
            "role": "admin",
            "kpis": {
                "total_users": total_users,
                "active_customers": active_customers,
                "total_accounts": total_accounts,
                "total_transactions": total_txns,
                "total_transaction_value": str(from_minor_units(total_val_minor)),
                "flagged_transactions": flagged_txns,
                "active_investigations": active_cases,
                "confirmed_fraud_cases": confirmed_fraud,
                "pending_approvals": pending_approvals,
            },
            "recent_system_activity": [
                {
                    "id": a.id,
                    "action": a.action,
                    "resource_type": a.resource_type,
                    "user_email": a.user_email,
                    "created_at": a.created_at.isoformat(),
                }
                for a in recent_audit
            ],
        }

    if role == "fraud_analyst":
        open_alert_statuses = ["new", "assigned", "under_investigation", "awaiting_customer_confirmation", "escalated"]
        assigned_alerts = (
            db.query(FraudAlert)
            .filter(FraudAlert.assigned_analyst_id == current_user.id, FraudAlert.status.in_(open_alert_statuses))
            .count()
        )
        critical_alerts = (
            db.query(FraudAlert)
            .filter(FraudAlert.severity == "critical", FraudAlert.status.in_(open_alert_statuses))
            .count()
        )
        my_pending_cases = (
            db.query(InvestigationCase)
            .filter(InvestigationCase.assigned_analyst_id == current_user.id, InvestigationCase.status.in_(open_case_statuses))
            .count()
        )
        high_priority_cases = (
            db.query(InvestigationCase)
            .filter(InvestigationCase.priority.in_(["high", "critical"]), InvestigationCase.status.in_(open_case_statuses))
            .count()
        )
        overdue_cases = (
            db.query(InvestigationCase)
            .filter(InvestigationCase.deadline_at < now, InvestigationCase.status.in_(open_case_statuses))
            .count()
        )
        recently_resolved = (
            db.query(InvestigationCase)
            .filter(InvestigationCase.status.in_(["resolved", "confirmed_fraud", "legitimate_transaction", "closed"]))
            .order_by(desc(InvestigationCase.updated_at))
            .limit(6)
            .all()
        )
        my_alerts = (
            db.query(FraudAlert)
            .filter(FraudAlert.status.in_(open_alert_statuses))
            .order_by(desc(FraudAlert.risk_score), desc(FraudAlert.created_at))
            .limit(8)
            .all()
        )
        return {
            "role": "fraud_analyst",
            "kpis": {
                "assigned_alerts": assigned_alerts,
                "pending_investigations": my_pending_cases,
                "high_priority_cases": high_priority_cases,
                "critical_alerts": critical_alerts,
                "overdue_investigations": overdue_cases,
                "recently_resolved_count": len(recently_resolved),
            },
            "priority_alerts": [
                {
                    "id": a.id,
                    "alert_code": a.alert_code,
                    "risk_score": a.risk_score,
                    "severity": a.severity,
                    "status": a.status,
                    "deadline_at": a.deadline_at.isoformat(),
                }
                for a in my_alerts
            ],
            "recently_resolved": [
                {
                    "id": c.id,
                    "case_number": c.case_number,
                    "title": c.title,
                    "status": c.status,
                    "updated_at": c.updated_at.isoformat(),
                }
                for c in recently_resolved
            ],
        }

    # fraud_manager dashboard
    analysts = (
        db.query(User)
        .join(Role, User.role_id == Role.id)
        .filter(Role.name.in_(["fraud_analyst", "fraud_manager"]), User.is_active.is_(True))
        .all()
    )
    workload = []
    for u in analysts:
        open_a = db.query(FraudAlert).filter(FraudAlert.assigned_analyst_id == u.id, FraudAlert.status.notin_(["resolved", "false_positive", "closed"])).count()
        open_c = db.query(InvestigationCase).filter(InvestigationCase.assigned_analyst_id == u.id, InvestigationCase.status.in_(open_case_statuses)).count()
        resolved_c = db.query(InvestigationCase).filter(InvestigationCase.assigned_analyst_id == u.id, InvestigationCase.status.in_(["resolved", "confirmed_fraud", "legitimate_transaction", "closed"])).count()
        workload.append({
            "analyst_id": u.id,
            "analyst_name": u.full_name,
            "open_alerts": open_a,
            "open_cases": open_c,
            "resolved_cases": resolved_c,
        })

    resolved_cases = db.query(InvestigationCase).filter(InvestigationCase.resolved_at.isnot(None)).all()
    avg_res_hours = 0.0
    sla_met = 0
    if resolved_cases:
        durations = []
        for c in resolved_cases:
            res_t = _ensure_utc(c.resolved_at)
            crt_t = _ensure_utc(c.created_at)
            dl_t = _ensure_utc(c.deadline_at)
            durations.append((res_t - crt_t).total_seconds() / 3600.0)
            if res_t <= dl_t:
                sla_met += 1
        avg_res_hours = round(sum(durations) / len(durations), 2)
    sla_compliance_pct = round((sla_met / len(resolved_cases)) * 100.0, 1) if resolved_cases else 100.0

    total_closed_alerts = db.query(FraudAlert).filter(FraudAlert.status.in_(["resolved", "false_positive", "closed"])).count()
    false_positives = db.query(FraudAlert).filter(FraudAlert.status == "false_positive").count()
    fp_rate = round((false_positives / total_closed_alerts) * 100.0, 1) if total_closed_alerts > 0 else 0.0
    escalated_cases = db.query(InvestigationCase).filter(InvestigationCase.status == "escalated").count()

    return {
        "role": "fraud_manager",
        "kpis": {
            "pending_approvals": pending_approvals,
            "active_investigations": active_cases,
            "escalated_cases": escalated_cases,
            "avg_resolution_hours": avg_res_hours,
            "sla_compliance_pct": sla_compliance_pct,
            "false_positive_rate_pct": fp_rate,
            "confirmed_fraud_cases": confirmed_fraud,
        },
        "team_workload": workload,
    }


@router.get("/overview")
def get_analytics_overview(
    days: int = Query(30, ge=1, le=365),
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    now = datetime.now(timezone.utc)
    start = _ensure_utc(date_from) if date_from else (now - timedelta(days=days))
    end = _ensure_utc(date_to) if date_to else now

    txns = (
        db.query(Transaction)
        .filter(Transaction.transaction_timestamp >= start, Transaction.transaction_timestamp <= end)
        .all()
    )
    alerts = db.query(FraudAlert).filter(FraudAlert.created_at >= start, FraudAlert.created_at <= end).all()
    cases = db.query(InvestigationCase).all()
    rule_evals = (
        db.query(RuleEvaluation)
        .filter(RuleEvaluation.triggered.is_(True), RuleEvaluation.evaluated_at >= start, RuleEvaluation.evaluated_at <= end)
        .all()
    )

    daily_map = defaultdict(lambda: {"count": 0, "value": 0.0, "flagged": 0})
    type_dist = defaultdict(int)
    cat_dist = defaultdict(lambda: {"count": 0, "value": 0.0, "flagged": 0})
    loc_dist = defaultdict(lambda: {"total": 0, "flagged": 0})
    score_buckets = {"0-29": 0, "30-59": 0, "60-79": 0, "80-100": 0}

    for t in txns:
        day_key = _ensure_utc(t.transaction_timestamp).strftime("%Y-%m-%d")
        amt = float(from_minor_units(t.amount_minor))
        daily_map[day_key]["count"] += 1
        daily_map[day_key]["value"] += amt
        if t.risk_level != "low":
            daily_map[day_key]["flagged"] += 1
        type_dist[t.transaction_type] += 1
        cat_dist[t.merchant_category]["count"] += 1
        cat_dist[t.merchant_category]["value"] += amt
        if t.risk_level != "low":
            cat_dist[t.merchant_category]["flagged"] += 1
        loc_dist[t.location_city]["total"] += 1
        if t.risk_level != "low":
            loc_dist[t.location_city]["flagged"] += 1
        if t.risk_score <= 29:
            score_buckets["0-29"] += 1
        elif t.risk_score <= 59:
            score_buckets["30-59"] += 1
        elif t.risk_score <= 79:
            score_buckets["60-79"] += 1
        else:
            score_buckets["80-100"] += 1

    alert_sev = defaultdict(int)
    for a in alerts:
        alert_sev[a.severity] += 1

    rule_hits = defaultdict(int)
    for re in rule_evals:
        rule_hits[re.rule_name] += 1

    case_status_dist = defaultdict(int)
    outcome_counts = {"confirmed_fraud": 0, "false_positive": 0, "legitimate": 0}
    resolution_daily = defaultdict(int)
    for c in cases:
        case_status_dist[c.status] += 1
        if c.status == "confirmed_fraud":
            outcome_counts["confirmed_fraud"] += 1
        elif c.status == "legitimate_transaction":
            outcome_counts["legitimate"] += 1
        if c.resolved_at:
            resolution_daily[_ensure_utc(c.resolved_at).strftime("%Y-%m-%d")] += 1
    outcome_counts["false_positive"] = sum(1 for a in alerts if a.status == "false_positive")

    analysts = db.query(User).join(Role, User.role_id == Role.id).filter(Role.name == "fraud_analyst").all()
    analyst_workload = [
        {
            "analyst": u.full_name,
            "alerts": db.query(FraudAlert).filter(FraudAlert.assigned_analyst_id == u.id).count(),
            "cases": db.query(InvestigationCase).filter(InvestigationCase.assigned_analyst_id == u.id).count(),
        }
        for u in analysts
    ]

    return {
        "daily_transactions": [
            {"date": d, "volume": v["count"], "value": round(v["value"], 2), "flagged": v["flagged"]}
            for d, v in sorted(daily_map.items())
        ],
        "alerts_by_severity": [{"severity": k, "count": v} for k, v in alert_sev.items()],
        "risk_score_distribution": [{"range": k, "count": v} for k, v in score_buckets.items()],
        "alerts_by_rule": [
            {"rule": k, "triggers": v} for k, v in sorted(rule_hits.items(), key=lambda x: -x[1])[:12]
        ],
        "transaction_type_distribution": [{"type": k, "count": v} for k, v in type_dist.items()],
        "merchant_category_analysis": [
            {"category": k, "count": v["count"], "value": round(v["value"], 2), "flagged": v["flagged"]}
            for k, v in sorted(cat_dist.items(), key=lambda x: -x[1]["value"])[:10]
        ],
        "fraud_by_location": [
            {"city": k, "total": v["total"], "flagged": v["flagged"]}
            for k, v in sorted(loc_dist.items(), key=lambda x: -x[1]["flagged"])[:10]
        ],
        "investigation_status_distribution": [{"status": k, "count": v} for k, v in case_status_dist.items()],
        "analyst_workload": analyst_workload,
        "case_resolution_trends": [{"date": d, "resolved": v} for d, v in sorted(resolution_daily.items())],
        "confirmed_vs_false_positive": [
            {"outcome": k, "count": v} for k, v in outcome_counts.items()
        ],
    }

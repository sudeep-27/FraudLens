import csv
import io
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import from_minor_units, safe_csv_cell
from app.models.auth import Role, User
from app.models.customer import Account, Customer
from app.models.fraud import FraudRule, RiskAssessment, RuleEvaluation
from app.models.investigation import (
    ApprovalRequest,
    CaseNote,
    FraudAlert,
    InvestigationCase,
)
from app.models.system import AuditLog
from app.models.transaction import Transaction

router = APIRouter(prefix="/reports", tags=["Reports & Exports"])

REPORT_TYPES = [
    {"id": "transactions", "name": "Transaction History Report", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "fraud_alerts", "name": "Fraud Alerts Report", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "investigation_cases", "name": "Fraud Investigation Cases Report", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "customer_risk", "name": "Customer Risk Profiles Report", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "rule_performance", "name": "Fraud Detection Rule Performance", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "monthly_summary", "name": "Monthly Fraud Summary", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "analyst_performance", "name": "Analyst Performance Report", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "pending_approvals", "name": "Pending Approvals Report", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "audit_activity", "name": "Audit Activity Report", "formats": ["csv", "xlsx", "pdf"]},
    {"id": "system_statistics", "name": "System Statistics Report", "formats": ["csv", "xlsx", "pdf"]},
]


def _build_report_rows(
    db: Session,
    report_type: str,
    date_from: Optional[datetime],
    date_to: Optional[datetime],
    case_id: Optional[str] = None,
) -> tuple[str, list[str], list[list[str]], list[str]]:
    extra_paragraphs: list[str] = []

    if report_type == "transactions":
        q = db.query(Transaction)
        if date_from:
            q = q.filter(Transaction.transaction_timestamp >= date_from)
        if date_to:
            q = q.filter(Transaction.transaction_timestamp <= date_to)
        rows = q.order_by(desc(Transaction.transaction_timestamp)).limit(500).all()
        headers = ["Ref", "Amount", "Currency", "Type", "Category", "City", "Status", "Risk Score", "Risk Level", "Timestamp"]
        data = [
            [t.transaction_ref, str(from_minor_units(t.amount_minor)), t.currency, t.transaction_type, t.merchant_category, t.location_city, t.status, str(t.risk_score), t.risk_level, t.transaction_timestamp.strftime("%Y-%m-%d %H:%M")]
            for t in rows
        ]
        return "Transaction History Report", headers, data, extra_paragraphs

    if report_type == "fraud_alerts":
        q = db.query(FraudAlert)
        if date_from:
            q = q.filter(FraudAlert.created_at >= date_from)
        if date_to:
            q = q.filter(FraudAlert.created_at <= date_to)
        rows = q.order_by(desc(FraudAlert.created_at)).limit(500).all()
        headers = ["Alert Code", "Category", "Risk Score", "Severity", "Status", "Deadline", "Created"]
        data = [
            [a.alert_code, a.alert_category, str(a.risk_score), a.severity, a.status, a.deadline_at.strftime("%Y-%m-%d %H:%M"), a.created_at.strftime("%Y-%m-%d %H:%M")]
            for a in rows
        ]
        return "Fraud Alerts Report", headers, data, extra_paragraphs

    if report_type == "investigation_cases":
        if case_id:
            c = db.query(InvestigationCase).filter(InvestigationCase.id == case_id).first()
            if not c:
                raise AppException(404, "Case not found", "NOT_FOUND")
            cust = db.query(Customer).filter(Customer.id == c.customer_id).first()
            extra_paragraphs.append(f"Case: {c.case_number} | Status: {c.status} | Priority: {c.priority}")
            extra_paragraphs.append(f"Customer: {cust.full_name if cust else 'N/A'} ({cust.customer_code if cust else ''})")
            extra_paragraphs.append(f"Findings: {c.findings or 'Pending'}")
            extra_paragraphs.append(f"Recommended Action: {c.recommended_action or 'None'}")
            extra_paragraphs.append(f"Resolution Summary: {c.resolution_summary or 'Pending'}")
            txn_ids = [ct.transaction_id for ct in c.case_transactions]
            txns = db.query(Transaction).filter(Transaction.id.in_(txn_ids)).all() if txn_ids else []
            approvals = db.query(ApprovalRequest).filter(ApprovalRequest.case_id == c.id).all()
            notes = db.query(CaseNote).filter(CaseNote.case_id == c.id).all()
            for ap in approvals:
                extra_paragraphs.append(f"Approval {ap.request_code}: {ap.requested_action} -> {ap.status} ({ap.decision_comments or ''})")
            for n in notes[:5]:
                extra_paragraphs.append(f"Note ({n.note_type}): {n.content}")
            headers = ["Transaction Ref", "Amount", "Status", "Risk Score", "Triggered Rules"]
            data = [
                [
                    t.transaction_ref,
                    f"{t.currency} {from_minor_units(t.amount_minor)}",
                    t.status,
                    f"{t.risk_score}/100 ({t.risk_level})",
                    ", ".join(r.get("rule_name", "") for r in (t.triggered_rules_summary or [])),
                ]
                for t in txns
            ]
            return f"Investigation Case Report - {c.case_number}", headers, data, extra_paragraphs

        rows = db.query(InvestigationCase).order_by(desc(InvestigationCase.created_at)).limit(300).all()
        headers = ["Case Number", "Title", "Priority", "Status", "Recommended Action", "Created"]
        data = [
            [c.case_number, c.title[:50], c.priority, c.status, c.recommended_action or "-", c.created_at.strftime("%Y-%m-%d %H:%M")]
            for c in rows
        ]
        return "Fraud Investigation Cases Report", headers, data, extra_paragraphs

    if report_type == "customer_risk":
        rows = db.query(Customer).order_by(desc(Customer.fraud_history_count)).limit(300).all()
        headers = ["Customer Code", "Full Name", "City", "Status", "Risk Class", "Fraud History"]
        data = [
            [c.customer_code, c.full_name, c.city, c.status, c.risk_classification, str(c.fraud_history_count)]
            for c in rows
        ]
        return "Customer Risk Profiles Report", headers, data, extra_paragraphs

    if report_type == "rule_performance":
        rules = db.query(FraudRule).order_by(FraudRule.rule_code).all()
        headers = ["Rule Code", "Rule Name", "Category", "Weight", "Severity", "Enabled", "Evaluations", "Triggers"]
        data = []
        for r in rules:
            tot = db.query(RuleEvaluation).filter(RuleEvaluation.rule_id == r.id).count()
            trig = db.query(RuleEvaluation).filter(RuleEvaluation.rule_id == r.id, RuleEvaluation.triggered.is_(True)).count()
            data.append([r.rule_code, r.name, r.category, str(r.weight), r.severity, str(r.enabled), str(tot), str(trig)])
        return "Fraud Detection Rule Performance", headers, data, extra_paragraphs

    if report_type == "monthly_summary":
        txns = db.query(Transaction).all()
        by_month: dict[str, list[Transaction]] = {}
        for t in txns:
            m = t.transaction_timestamp.strftime("%Y-%m")
            by_month.setdefault(m, []).append(t)
        headers = ["Month", "Total Txns", "Total Value", "Flagged Txns", "On Hold / Blocked"]
        data = []
        for m, items in sorted(by_month.items(), reverse=True):
            val = sum(t.amount_minor for t in items)
            flagged = sum(1 for t in items if t.risk_level != "low")
            blocked = sum(1 for t in items if t.status in ("on_hold", "blocked"))
            data.append([m, str(len(items)), str(from_minor_units(val)), str(flagged), str(blocked)])
        return "Monthly Fraud Summary", headers, data, extra_paragraphs

    if report_type == "analyst_performance":
        analysts = db.query(User).join(Role, User.role_id == Role.id).filter(Role.name == "fraud_analyst").all()
        headers = ["Analyst", "Email", "Assigned Alerts", "Open Cases", "Resolved Cases"]
        data = []
        for u in analysts:
            al = db.query(FraudAlert).filter(FraudAlert.assigned_analyst_id == u.id).count()
            op = db.query(InvestigationCase).filter(InvestigationCase.assigned_analyst_id == u.id, InvestigationCase.status.notin_(["resolved", "closed"])).count()
            res = db.query(InvestigationCase).filter(InvestigationCase.assigned_analyst_id == u.id, InvestigationCase.status.in_(["resolved", "confirmed_fraud", "legitimate_transaction", "closed"])).count()
            data.append([u.full_name, u.email, str(al), str(op), str(res)])
        return "Analyst Performance Report", headers, data, extra_paragraphs

    if report_type == "pending_approvals":
        rows = db.query(ApprovalRequest).order_by(desc(ApprovalRequest.created_at)).limit(300).all()
        headers = ["Request Code", "Action", "Status", "Reason", "Created"]
        data = [
            [r.request_code, r.requested_action, r.status, r.reason[:60], r.created_at.strftime("%Y-%m-%d %H:%M")]
            for r in rows
        ]
        return "Approvals Report", headers, data, extra_paragraphs

    if report_type == "audit_activity":
        rows = db.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(400).all()
        headers = ["Action", "Resource", "User Email", "Correlation ID", "Timestamp"]
        data = [
            [a.action, f"{a.resource_type}:{a.resource_id or '-'}", a.user_email or "system", a.correlation_id or "-", a.created_at.strftime("%Y-%m-%d %H:%M")]
            for a in rows
        ]
        return "Audit Activity Report", headers, data, extra_paragraphs

    # system_statistics
    headers = ["Metric", "Value"]
    data = [
        ["Total Users", str(db.query(User).count())],
        ["Total Customers", str(db.query(Customer).count())],
        ["Total Accounts", str(db.query(Account).count())],
        ["Total Transactions", str(db.query(Transaction).count())],
        ["Total Risk Assessments", str(db.query(RiskAssessment).count())],
        ["Total Fraud Alerts", str(db.query(FraudAlert).count())],
        ["Total Investigation Cases", str(db.query(InvestigationCase).count())],
        ["Pending Approvals", str(db.query(ApprovalRequest).filter(ApprovalRequest.status == "pending").count())],
    ]
    return "System Statistics Report", headers, data, extra_paragraphs


@router.get("/types")
def list_report_types(
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    return REPORT_TYPES


@router.get("/generate")
def generate_report(
    request: Request,
    report_type: str = Query(...),
    format: str = Query(default="pdf", pattern="^(pdf|csv|xlsx)$"),
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    case_id: Optional[str] = None,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    title, headers, rows, extra = _build_report_rows(db, report_type, date_from, date_to, case_id)
    record_audit_log(
        db,
        action="REPORT_GENERATED",
        resource_type="report",
        resource_id=report_type,
        user_id=staff.id,
        user_email=staff.email,
        updated_values={"report_type": report_type, "format": format, "row_count": len(rows)},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    fname = f"fraudlens_{report_type}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}"

    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([safe_csv_cell(h) for h in headers])
        for row in rows:
            w.writerow([safe_csv_cell(cell) for cell in row])
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={fname}.csv"},
        )

    if format == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = report_type[:30]
        ws.append([title])
        ws.append([f"Generated: {datetime.now(timezone.utc).isoformat()}"])
        for line in extra:
            ws.append([line])
        ws.append([])
        ws.append(headers)
        for row in rows:
            ws.append(row)
        out = io.BytesIO()
        wb.save(out)
        out.seek(0)
        return StreamingResponse(
            out,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={fname}.xlsx"},
        )

    # PDF using ReportLab
    pdf_buf = io.BytesIO()
    doc = SimpleDocTemplate(pdf_buf, pagesize=letter, leftMargin=28, rightMargin=28, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>FraudLens - {title}</b>", styles["Title"]),
        Paragraph(f"Generated UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} | Generated by: {staff.full_name}", styles["Normal"]),
        Spacer(1, 10),
    ]
    for line in extra:
        elements.append(Paragraph(line, styles["Normal"]))
    if extra:
        elements.append(Spacer(1, 10))

    table_data = [headers] + (rows[:100] if rows else [["No records found"] + [""] * (len(headers) - 1)])
    t = Table(table_data, repeatRows=1)
    t.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ])
    )
    elements.append(t)
    doc.build(elements)
    pdf_buf.seek(0)
    return StreamingResponse(
        pdf_buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={fname}.pdf"},
    )

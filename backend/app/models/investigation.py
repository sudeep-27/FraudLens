from datetime import datetime
from typing import Optional, List
from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
from app.models.base import TimestampMixin, new_uuid, utcnow


class FraudAlert(Base, TimestampMixin):
    __tablename__ = "fraud_alerts"
    __table_args__ = (
        Index("ix_alerts_status_severity", "status", "severity"),
        Index("ix_alerts_assigned_status", "assigned_analyst_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    alert_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_category: Mapped[str] = mapped_column(String(60), nullable=False, default="rule_triggered")
    risk_score: Mapped[int] = mapped_column(Integer, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)  # low, medium, high, critical
    triggered_rules: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    assigned_analyst_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="new", index=True)
    # new, assigned, under_investigation, awaiting_customer_confirmation,
    # awaiting_manager_approval, escalated, resolved, false_positive, closed
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text)

    assignments: Mapped[List["AlertAssignment"]] = relationship(
        back_populates="alert", cascade="all, delete-orphan"
    )
    history: Mapped[List["AlertHistory"]] = relationship(
        back_populates="alert", cascade="all, delete-orphan"
    )


class AlertAssignment(Base):
    __tablename__ = "alert_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("fraud_alerts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    analyst_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_by: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    assignment_type: Mapped[str] = mapped_column(String(30), nullable=False, default="manual")  # auto, manual, reassign
    reason: Mapped[Optional[str]] = mapped_column(String(255))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    alert: Mapped["FraudAlert"] = relationship(back_populates="assignments")


class AlertHistory(Base):
    __tablename__ = "alert_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("fraud_alerts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(40))
    new_status: Mapped[Optional[str]] = mapped_column(String(40))
    details: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    alert: Mapped["FraudAlert"] = relationship(back_populates="history")


class InvestigationCase(Base, TimestampMixin):
    __tablename__ = "investigation_cases"
    __table_args__ = (Index("ix_cases_status_priority", "status", "priority"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_analyst_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    assigned_manager_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="high")  # low, medium, high, critical
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="open", index=True)
    # open, assigned, investigating, awaiting_information, awaiting_approval,
    # confirmed_fraud, legitimate_transaction, escalated, resolved, closed, reopened
    findings: Mapped[Optional[str]] = mapped_column(Text)
    recommended_action: Mapped[Optional[str]] = mapped_column(String(80))
    resolution_summary: Mapped[Optional[str]] = mapped_column(Text)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    case_transactions: Mapped[List["CaseTransaction"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    case_alerts: Mapped[List["CaseAlert"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    notes: Mapped[List["CaseNote"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    tasks: Mapped[List["CaseTask"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    evidence_items: Mapped[List["CaseEvidence"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    status_history: Mapped[List["CaseStatusHistory"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )


class CaseTransaction(Base):
    __tablename__ = "case_transactions"
    __table_args__ = (UniqueConstraint("case_id", "transaction_id", name="uq_case_transaction"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    case: Mapped["InvestigationCase"] = relationship(back_populates="case_transactions")


class CaseAlert(Base):
    __tablename__ = "case_alerts"
    __table_args__ = (UniqueConstraint("case_id", "alert_id", name="uq_case_alert"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("fraud_alerts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    case: Mapped["InvestigationCase"] = relationship(back_populates="case_alerts")


class CaseNote(Base):
    __tablename__ = "case_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    note_type: Mapped[str] = mapped_column(String(30), nullable=False, default="internal")  # internal, finding, decision
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    case: Mapped["InvestigationCase"] = relationship(back_populates="notes")


class CaseTask(Base, TimestampMixin):
    __tablename__ = "case_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    is_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    assigned_to: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    case: Mapped["InvestigationCase"] = relationship(back_populates="tasks")


class CaseEvidence(Base):
    __tablename__ = "case_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    case: Mapped["InvestigationCase"] = relationship(back_populates="evidence_items")


class CaseStatusHistory(Base):
    __tablename__ = "case_status_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    changed_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    previous_status: Mapped[Optional[str]] = mapped_column(String(40))
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    case: Mapped["InvestigationCase"] = relationship(back_populates="status_history")


class ApprovalRequest(Base, TimestampMixin):
    __tablename__ = "approval_requests"
    __table_args__ = (Index("ix_approvals_status_action", "status", "requested_action"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    request_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    requested_action: Mapped[str] = mapped_column(String(60), nullable=False)
    # permanent_block_transaction, suspend_account, freeze_account, reactivate_account,
    # close_confirmed_fraud_case, reverse_transaction, critical_rule_change
    requested_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reviewed_by: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    case_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="SET NULL"), index=True
    )
    transaction_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="SET NULL"), index=True
    )
    account_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="SET NULL"), index=True
    )
    rule_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("fraud_rules.id", ondelete="SET NULL"), index=True
    )
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    supporting_evidence: Mapped[Optional[str]] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending", index=True)
    # pending, approved, rejected
    decision_comments: Mapped[Optional[str]] = mapped_column(Text)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class CustomerFraudReport(Base, TimestampMixin):
    __tablename__ = "customer_fraud_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    reference_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    case_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="SET NULL"), index=True
    )
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    # unauthorised_transaction, account_takeover, merchant_dispute, duplicate_charge, phishing_scam
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_file_name: Mapped[Optional[str]] = mapped_column(String(255))
    evidence_file_path: Mapped[Optional[str]] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="submitted", index=True)
    # submitted, under_review, awaiting_customer, resolved, rejected
    customer_response: Mapped[Optional[str]] = mapped_column(Text)


class CustomerConfirmation(Base, TimestampMixin):
    __tablename__ = "customer_confirmations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("fraud_alerts.id", ondelete="SET NULL"), index=True
    )
    case_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("investigation_cases.id", ondelete="SET NULL"), index=True
    )
    requested_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    prompt_message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    # pending, confirmed_legitimate, disputed_fraud
    customer_note: Mapped[Optional[str]] = mapped_column(Text)
    responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

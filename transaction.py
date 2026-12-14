from datetime import datetime
from typing import Optional, List
from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, JSON, String, Text, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
from app.models.base import TimestampMixin, new_uuid, utcnow


class Transaction(Base, TimestampMixin):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="ck_txn_amount_positive"),
        Index("ix_txn_sender_time", "sender_account_id", "transaction_timestamp"),
        Index("ix_txn_status_risk", "status", "risk_level"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    transaction_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), unique=True, index=True)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sender_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    recipient_account_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="SET NULL"), index=True
    )
    recipient_account_number: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    recipient_name: Mapped[Optional[str]] = mapped_column(String(150))
    merchant_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("merchants.id", ondelete="SET NULL"), index=True
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="INR")
    transaction_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # upi_payment, bank_transfer, card_payment, atm_withdrawal, merchant_payment, deposit, online_payment
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False)
    merchant_category: Mapped[str] = mapped_column(String(80), nullable=False, default="general")
    transaction_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    location_city: Mapped[str] = mapped_column(String(100), nullable=False, default="Mumbai")
    location_country: Mapped[str] = mapped_column(String(100), nullable=False, default="India")
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    device_identifier: Mapped[Optional[str]] = mapped_column(String(120), index=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending", index=True)
    # pending, processing, completed, under_review, on_hold, blocked, failed, reversed
    risk_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="low")
    triggered_rules_summary: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500))
    failure_reason: Mapped[Optional[str]] = mapped_column(String(255))
    is_historical_import: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    synthetic_label: Mapped[Optional[str]] = mapped_column(String(40))  # fraud, legitimate, scenario name
    import_batch_id: Mapped[Optional[str]] = mapped_column(String(36), index=True)
    reversed_transaction_id: Mapped[Optional[str]] = mapped_column(String(36))

    ledger_entries: Mapped[List["LedgerEntry"]] = relationship(back_populates="transaction")
    risk_assessments: Mapped[List["RiskAssessment"]] = relationship(back_populates="transaction")


class LedgerEntry(Base):
    """Immutable financial ledger recording debits and credits."""
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="ck_ledger_amount_positive"),
        Index("ix_ledger_account_created", "account_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    entry_type: Mapped[str] = mapped_column(String(20), nullable=False)  # debit, credit, hold, release, reversal_credit, reversal_debit
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="INR")
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="ledger_entries")

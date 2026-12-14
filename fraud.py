from datetime import datetime
from typing import Optional, List
from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
from app.models.base import TimestampMixin, new_uuid, utcnow


class FraudRule(Base, TimestampMixin):
    __tablename__ = "fraud_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    rule_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # amount, velocity, location, device, pattern, entity, account
    description: Mapped[str] = mapped_column(Text, nullable=False)
    threshold_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    # low, medium, high, critical
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    modified_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))

    versions: Mapped[List["FraudRuleVersion"]] = relationship(
        back_populates="rule", cascade="all, delete-orphan"
    )


class FraudRuleVersion(Base):
    __tablename__ = "fraud_rule_versions"
    __table_args__ = (UniqueConstraint("rule_id", "version", name="uq_rule_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    rule_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("fraud_rules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    threshold_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    change_reason: Mapped[Optional[str]] = mapped_column(String(255))
    changed_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    rule: Mapped["FraudRule"] = relationship(back_populates="versions")


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"
    __table_args__ = (Index("ix_risk_txn_eval", "transaction_id", "evaluated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    risk_score: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)  # low, medium, high, critical
    recommended_action: Mapped[str] = mapped_column(String(100), nullable=False)
    explanation_summary: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    statistical_baseline: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    category_contributions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    rule_config_version: Mapped[str] = mapped_column(String(80), nullable=False)
    is_recalculation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    transaction: Mapped["Transaction"] = relationship(back_populates="risk_assessments")
    rule_evaluations: Mapped[List["RuleEvaluation"]] = relationship(
        back_populates="risk_assessment", cascade="all, delete-orphan"
    )


class RuleEvaluation(Base):
    __tablename__ = "rule_evaluations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    risk_assessment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("fraud_rules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_code: Mapped[str] = mapped_column(String(50), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(120), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    triggered: Mapped[bool] = mapped_column(Boolean, nullable=False)
    raw_contribution: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    capped_contribution: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    risk_assessment: Mapped["RiskAssessment"] = relationship(back_populates="rule_evaluations")


class Watchlist(Base, TimestampMixin):
    __tablename__ = "watchlists"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    list_type: Mapped[str] = mapped_column(String(40), nullable=False)  # blacklist, greylist, watchlist
    description: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    entries: Mapped[List["WatchlistEntry"]] = relationship(
        back_populates="watchlist", cascade="all, delete-orphan"
    )


class WatchlistEntry(Base, TimestampMixin):
    __tablename__ = "watchlist_entries"
    __table_args__ = (Index("ix_watchlist_entity", "entity_type", "entity_value"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    watchlist_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("watchlists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)  # merchant, account, device, ip, location
    entity_value: Mapped[str] = mapped_column(String(150), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="high")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    added_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))

    watchlist: Mapped["Watchlist"] = relationship(back_populates="entries")

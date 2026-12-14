from datetime import datetime
from typing import Optional, List
from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
from app.models.base import TimestampMixin, new_uuid, utcnow


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    customer_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), unique=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False, default="India")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")  # active, restricted, suspended, closed
    risk_classification: Mapped[str] = mapped_column(String(20), nullable=False, default="low")  # low, medium, high, critical
    fraud_history_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)

    user: Mapped[Optional["User"]] = relationship(back_populates="customer")
    accounts: Mapped[List["Account"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )
    devices: Mapped[List["Device"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )
    trusted_locations: Mapped[List["TrustedLocation"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )


class Account(Base, TimestampMixin):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("balance_minor >= 0", name="ck_account_balance_non_negative"),
        CheckConstraint("available_balance_minor >= 0", name="ck_account_available_non_negative"),
        CheckConstraint("daily_limit_minor >= 0", name="ck_account_daily_limit_non_negative"),
        Index("ix_accounts_customer_status", "customer_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    account_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_type: Mapped[str] = mapped_column(String(30), nullable=False, default="savings")  # savings, checking, current, business
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="INR")
    balance_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    available_balance_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    daily_limit_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=20000000)  # 200,000.00
    per_txn_limit_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=10000000)  # 100,000.00
    daily_spent_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    daily_spent_date: Mapped[Optional[str]] = mapped_column(String(10))  # YYYY-MM-DD
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")  # active, frozen, suspended, closed
    restriction_reason: Mapped[Optional[str]] = mapped_column(String(255))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_activity_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    customer: Mapped["Customer"] = relationship(back_populates="accounts")


class Merchant(Base, TimestampMixin):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    merchant_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    city: Mapped[Optional[str]] = mapped_column(String(100))
    country: Mapped[str] = mapped_column(String(100), nullable=False, default="India")
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="low")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Device(Base, TimestampMixin):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_identifier: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    device_name: Mapped[Optional[str]] = mapped_column(String(120))
    device_type: Mapped[str] = mapped_column(String(40), nullable=False, default="mobile")
    os_info: Mapped[Optional[str]] = mapped_column(String(80))
    is_trusted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    customer: Mapped["Customer"] = relationship(back_populates="devices")


class TrustedLocation(Base, TimestampMixin):
    __tablename__ = "trusted_locations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    usage_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    customer: Mapped["Customer"] = relationship(back_populates="trusted_locations")

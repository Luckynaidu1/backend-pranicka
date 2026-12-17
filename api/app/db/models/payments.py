"""Per-tenant payment gateway configuration and transactions."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

PaymentGatewayNameEnum = ENUM(
    "paytm",
    "phonepe",
    "razorpay",
    name="payment_gateway_name",
    create_type=False,
)
PaymentGatewayEnvironmentEnum = ENUM(
    "test",
    "live",
    name="payment_gateway_environment",
    create_type=False,
)
PaymentGatewayConnectionEnum = ENUM(
    "connected",
    "disconnected",
    "error",
    name="payment_gateway_connection_status",
    create_type=False,
)
PaymentTransactionStatusEnum = ENUM(
    "INITIATED",
    "PENDING",
    "SUCCESS",
    "FAILED",
    "CANCELLED",
    "REFUNDED",
    "PARTIALLY_REFUNDED",
    name="payment_transaction_status",
    create_type=False,
)


class PaymentGatewayConfig(Base):
    __tablename__ = "payment_gateway_configs"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "property_id",
            "gateway_name",
            name="uq_payment_gateway_configs_org_property_gateway",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    property_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=True, index=True
    )
    gateway_name: Mapped[str] = mapped_column(PaymentGatewayNameEnum, nullable=False)
    merchant_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    encrypted_credentials: Mapped[str] = mapped_column(Text, nullable=False, default="")
    environment: Mapped[str] = mapped_column(PaymentGatewayEnvironmentEnum, nullable=False, default="test")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    connection_status: Mapped[str] = mapped_column(
        PaymentGatewayConnectionEnum, nullable=False, default="disconnected"
    )
    last_connected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    property_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    order_type: Mapped[str] = mapped_column(String(64), nullable=False, default="generic")
    order_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    gateway_config_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_gateway_configs.id", ondelete="RESTRICT"), nullable=True
    )
    gateway_name: Mapped[str] = mapped_column(PaymentGatewayNameEnum, nullable=False)
    internal_transaction_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    gateway_transaction_id: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    gateway_order_id: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    payment_method: Mapped[Optional[str]] = mapped_column(String(32))
    payment_status: Mapped[str] = mapped_column(PaymentTransactionStatusEnum, nullable=False, default="INITIATED")
    gateway_response_reference: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), unique=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    fulfilled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    amount_refunded_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


PaymentRefundStatusEnum = ENUM(
    "INITIATED",
    "PENDING",
    "SUCCESS",
    "FAILED",
    name="payment_refund_status",
    create_type=False,
)


class PaymentRefund(Base):
    __tablename__ = "payment_refunds"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    payment_transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_transactions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    gateway_refund_id: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(PaymentRefundStatusEnum, nullable=False, default="INITIATED")
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), unique=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text)
    gateway_response: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    created_by: Mapped[Optional[str]] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
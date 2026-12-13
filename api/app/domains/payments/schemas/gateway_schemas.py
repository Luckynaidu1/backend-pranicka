from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

GatewayName = Literal["paytm", "phonepe", "razorpay"]
GatewayEnvironment = Literal["test", "live"]


class GatewayCredentialsIn(BaseModel):
    """Provider-specific secrets — only accepted on create/update, never returned."""

    key_id: Optional[str] = None
    key_secret: Optional[str] = None
    webhook_secret: Optional[str] = None
    merchant_key: Optional[str] = None
    website: Optional[str] = None
    callback_url: Optional[str] = None
    salt_key: Optional[str] = None
    salt_index: Optional[str] = None
    client_id: Optional[str] = None
    client_secret: Optional[str] = None
    client_version: Optional[str] = None


class PaymentGatewayConnectIn(BaseModel):
    gateway_name: GatewayName
    merchant_id: str = Field(min_length=1, max_length=128)
    environment: GatewayEnvironment = "test"
    property_id: Optional[str] = None
    credentials: GatewayCredentialsIn
    is_active: bool = True
    is_default: bool = False


class PaymentGatewayUpdateIn(BaseModel):
    merchant_id: Optional[str] = Field(default=None, max_length=128)
    environment: Optional[GatewayEnvironment] = None
    credentials: Optional[GatewayCredentialsIn] = None
    is_active: Optional[bool] = None


class PaymentGatewayPublicOut(BaseModel):
    id: uuid.UUID
    gateway_name: GatewayName
    merchant_id_masked: str
    environment: GatewayEnvironment
    is_active: bool
    is_default: bool
    connection_status: str
    property_id: Optional[str] = None
    last_connected_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class TestConnectionOut(BaseModel):
    ok: bool
    message: str


class FoodCartLineIn(BaseModel):
    name: str
    quantity: int = Field(ge=1)
    priceInr: float = Field(ge=0)


class PaymentInitiateIn(BaseModel):
    order_id: str
    order_type: str = "food_checkout"
    gateway_name: Optional[GatewayName] = None
    property_id: Optional[str] = None
    amount_paise: Optional[int] = Field(default=None, deprecated=True)
    food_cart_items: Optional[List[FoodCartLineIn]] = None
    guests_count: Optional[int] = Field(default=None, ge=1)
    check_in: Optional[str] = None
    check_out: Optional[str] = None
    currency: str = "INR"
    payment_method: Optional[str] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=64)
    notes: Optional[Dict[str, str]] = None


class PaymentInitiateOut(BaseModel):
    transaction_id: uuid.UUID
    internal_transaction_id: str
    gateway_name: GatewayName
    payment_status: str
    checkout: Dict[str, Any]


class PaymentVerifyIn(BaseModel):
    gateway_order_id: str
    gateway_payment_id: str
    gateway_signature: str = ""


class PaymentRefundCreateIn(BaseModel):
    amount_paise: int = Field(ge=100)
    idempotency_key: Optional[str] = Field(default=None, max_length=64)


class PaymentRefundOut(BaseModel):
    id: uuid.UUID
    payment_transaction_id: uuid.UUID
    amount_paise: int
    currency: str
    status: str
    gateway_refund_id: Optional[str] = None
    failure_reason: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class PaymentStatusOut(BaseModel):
    transaction_id: uuid.UUID
    internal_transaction_id: str
    order_id: str
    order_type: str
    gateway_name: GatewayName
    payment_status: str
    amount: int
    amount_refunded_paise: int = 0
    currency: str
    payment_method: Optional[str] = None
    gateway_transaction_id: Optional[str] = None
    gateway_order_id: Optional[str] = None
    failure_reason: Optional[str] = None
    paid_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    fulfilled_at: Optional[datetime] = None


class PaymentTransactionDetailOut(PaymentStatusOut):
    gateway_response_safe: Dict[str, Any] = Field(default_factory=dict)


class PaymentTransactionListOut(BaseModel):
    items: List[PaymentStatusOut]
    total: int
    page: int
    page_size: int
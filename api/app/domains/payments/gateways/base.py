"""Payment provider adapter interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class GatewayCredentials:
    merchant_id: str
    environment: str  # test | live
    secrets: dict[str, str]


@dataclass
class PaymentInitiationResult:
    gateway_order_id: str
    amount: int
    currency: str
    checkout: dict[str, Any]


@dataclass
class PaymentVerificationResult:
    success: bool
    gateway_transaction_id: str
    gateway_order_id: str
    amount: int
    currency: str
    raw: dict[str, Any]
    failure_reason: str | None = None


class PaymentGatewayAdapter(ABC):
    name: str

    @abstractmethod
    def test_connection(self) -> tuple[bool, str]:
        ...

    @abstractmethod
    def create_payment(
        self,
        *,
        amount_paise: int,
        currency: str,
        internal_txn_id: str,
        receipt: str,
        notes: dict[str, str] | None = None,
    ) -> PaymentInitiationResult:
        ...

    @abstractmethod
    def verify_payment(
        self,
        *,
        gateway_order_id: str,
        gateway_payment_id: str,
        gateway_signature: str,
    ) -> PaymentVerificationResult:
        ...

    @abstractmethod
    def fetch_status(self, *, gateway_order_id: str) -> PaymentVerificationResult:
        ...

    @abstractmethod
    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        ...

    @abstractmethod
    def parse_webhook(self, payload: dict[str, Any]) -> PaymentVerificationResult | None:
        ...

    def refund_payment(self, *, gateway_payment_id: str, amount_paise: int) -> dict[str, Any]:
        raise NotImplementedError(f"{self.name} refunds not implemented")
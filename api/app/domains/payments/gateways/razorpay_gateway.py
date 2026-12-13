"""Razorpay Standard Checkout adapter (per-merchant credentials)."""
from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

import razorpay
from fastapi import HTTPException

from app.domains.payments.gateways.base import (
    GatewayCredentials,
    PaymentGatewayAdapter,
    PaymentInitiationResult,
    PaymentVerificationResult,
)

logger = logging.getLogger(__name__)


class RazorpayGateway(PaymentGatewayAdapter):
    name = "razorpay"

    def __init__(self, creds: GatewayCredentials) -> None:
        key_id = (creds.secrets.get("key_id") or creds.merchant_id or "").strip()
        key_secret = (creds.secrets.get("key_secret") or "").strip()
        if not key_id or not key_secret:
            raise HTTPException(status_code=400, detail="Razorpay key_id and key_secret are required")
        self._key_id = key_id
        self._key_secret = key_secret
        self._webhook_secret = (creds.secrets.get("webhook_secret") or "").strip()
        self._client = razorpay.Client(auth=(key_id, key_secret))
        self._creds = creds

    def test_connection(self) -> tuple[bool, str]:
        try:
            self._client.order.create(
                {"amount": 100, "currency": "INR", "receipt": "connection_test", "payment_capture": 1}
            )
            return True, "Razorpay credentials accepted (test order created)."
        except Exception as exc:
            logger.warning("Razorpay test_connection failed: %s", exc)
            return False, str(exc) or "Razorpay connection failed"

    def create_payment(
        self,
        *,
        amount_paise: int,
        currency: str,
        internal_txn_id: str,
        receipt: str,
        notes: dict[str, str] | None = None,
    ) -> PaymentInitiationResult:
        if amount_paise < 100:
            raise HTTPException(status_code=400, detail="Amount must be at least 100 paise")
        payload: dict[str, Any] = {
            "amount": amount_paise,
            "currency": currency,
            "receipt": receipt[:40],
            "notes": {**(notes or {}), "internal_transaction_id": internal_txn_id},
        }
        order = self._client.order.create(payload)
        return PaymentInitiationResult(
            gateway_order_id=order["id"],
            amount=int(order["amount"]),
            currency=str(order["currency"]),
            checkout={
                "provider": "razorpay",
                "key_id": self._key_id,
                "order_id": order["id"],
                "amount": order["amount"],
                "currency": order["currency"],
            },
        )

    def verify_payment(
        self,
        *,
        gateway_order_id: str,
        gateway_payment_id: str,
        gateway_signature: str,
    ) -> PaymentVerificationResult:
        order_id = gateway_order_id.strip()
        payment_id = gateway_payment_id.strip()
        signature = gateway_signature.strip()
        expected = hmac.new(
            self._key_secret.encode("utf-8"),
            f"{order_id}|{payment_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        ok = hmac.compare_digest(expected, signature)
        payment = self._client.payment.fetch(payment_id) if ok else {}
        amount = int(payment.get("amount") or 0)
        return PaymentVerificationResult(
            success=ok and payment.get("status") == "captured",
            gateway_transaction_id=payment_id,
            gateway_order_id=order_id,
            amount=amount,
            currency=str(payment.get("currency") or "INR"),
            raw=payment if isinstance(payment, dict) else {},
            failure_reason=None if ok else "Invalid payment signature",
        )

    def fetch_status(self, *, gateway_order_id: str) -> PaymentVerificationResult:
        order = self._client.order.fetch(gateway_order_id.strip())
        payments = order.get("payments") or []
        if not payments:
            return PaymentVerificationResult(
                success=False,
                gateway_transaction_id="",
                gateway_order_id=gateway_order_id,
                amount=int(order.get("amount") or 0),
                currency=str(order.get("currency") or "INR"),
                raw=order,
                failure_reason="No payments on order",
            )
        pid = payments[0]
        payment = self._client.payment.fetch(pid)
        return PaymentVerificationResult(
            success=payment.get("status") == "captured",
            gateway_transaction_id=str(pid),
            gateway_order_id=gateway_order_id,
            amount=int(payment.get("amount") or 0),
            currency=str(payment.get("currency") or "INR"),
            raw=payment,
        )

    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        if not self._webhook_secret:
            return False
        expected = hmac.new(self._webhook_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, (signature or "").strip())

    def refund_payment(self, *, gateway_payment_id: str, amount_paise: int) -> dict[str, Any]:
        payload: dict[str, Any] = {"amount": amount_paise}
        data = self._client.payment.refund(gateway_payment_id.strip(), payload)
        status = (data.get("status") or "").lower()
        return {
            "success": status in ("processed", "pending"),
            "gateway_refund_id": str(data.get("id") or ""),
            "raw": data,
            "failure_reason": None if status in ("processed", "pending") else data.get("status"),
        }

    def fetch_refund_status(self, *, gateway_payment_id: str, gateway_refund_id: str) -> dict[str, Any]:
        refunds = self._client.payment.refunds(gateway_payment_id.strip())
        items = refunds.get("items") or []
        match = next((r for r in items if str(r.get("id")) == gateway_refund_id), None)
        if not match:
            return {"success": False, "failed": False}
        status = (match.get("status") or "").lower()
        return {
            "success": status == "processed",
            "failed": status in ("failed", "rejected"),
            "amount_paise": int(match.get("amount") or 0),
            "failure_reason": match.get("status"),
            "raw": match,
        }

    def parse_webhook(self, payload: dict[str, Any]) -> PaymentVerificationResult | None:
        event = payload.get("event") or ""
        ent = payload.get("payload", {}).get("payment", {}).get("entity", {})
        if event != "payment.captured" or not isinstance(ent, dict):
            return None
        return PaymentVerificationResult(
            success=True,
            gateway_transaction_id=str(ent.get("id") or ""),
            gateway_order_id=str(ent.get("order_id") or ""),
            amount=int(ent.get("amount") or 0),
            currency=str(ent.get("currency") or "INR"),
            raw=ent,
        )
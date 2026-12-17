"""Paytm All-in-One / initiate transaction adapter (checksum per Paytm docs)."""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import httpx
from fastapi import HTTPException

from app.domains.payments.gateways.base import (
    GatewayCredentials,
    PaymentGatewayAdapter,
    PaymentInitiationResult,
    PaymentVerificationResult,
)
from app.domains.payments.gateways.paytm_checksum import generate_checksum, verify_checksum

# noqa: F401 — settings injected per request via module-level guard in methods

logger = logging.getLogger(__name__)


def _assert_paytm_live_allowed() -> None:
    from app.core.config import get_settings

    settings = get_settings()
    if settings.is_production and not settings.PAYTM_PRODUCTION_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="Paytm production is disabled until official sandbox validation is complete (PAYTM_PRODUCTION_ENABLED).",
        )


def _paytm_base(environment: str) -> str:
    return (
        "https://securegw.paytm.in"
        if environment == "live"
        else "https://securegw-stage.paytm.in"
    )


class PaytmGateway(PaymentGatewayAdapter):
    name = "paytm"

    def __init__(self, creds: GatewayCredentials) -> None:
        self._mid = (creds.merchant_id or creds.secrets.get("merchant_id") or "").strip()
        self._key = (creds.secrets.get("merchant_key") or "").strip()
        self._website = (creds.secrets.get("website") or "WEBSTAGING").strip()
        self._env = creds.environment
        self._callback_url = (creds.secrets.get("callback_url") or "").strip()
        if not self._mid or not self._key:
            raise HTTPException(status_code=400, detail="Paytm merchant_id and merchant_key are required")

    def test_connection(self) -> tuple[bool, str]:
        try:
            order_id = f"TEST{uuid.uuid4().hex[:12]}"
            body = {
                "requestType": "Payment",
                "mid": self._mid,
                "websiteName": self._website,
                "orderId": order_id,
                "txnAmount": {"value": "1.00", "currency": "INR"},
                "callbackUrl": self._callback_url or "https://localhost/paytm/callback",
            }
            checksum = generate_checksum(body, self._key)
            payload = {"body": body, "head": {"signature": checksum}}
            url = f"{_paytm_base(self._env)}/theia/api/v1/initiateTransaction?mid={self._mid}&orderId={order_id}"
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(url, json=payload)
            if resp.status_code >= 400:
                return False, f"Paytm HTTP {resp.status_code}: {resp.text[:200]}"
            data = resp.json()
            result = (data.get("body") or {}).get("resultInfo", {})
            if result.get("resultStatus") == "S":
                return True, "Paytm initiate API responded successfully."
            return False, result.get("resultMsg") or "Paytm test failed"
        except Exception as exc:
            logger.warning("Paytm test_connection: %s", exc)
            return False, str(exc)

    def create_payment(
        self,
        *,
        amount_paise: int,
        currency: str,
        internal_txn_id: str,
        receipt: str,
        notes: dict[str, str] | None = None,
    ) -> PaymentInitiationResult:
        if self._env == "live":
            _assert_paytm_live_allowed()
        order_id = receipt[:40] or internal_txn_id[:40]
        amount_str = f"{amount_paise / 100:.2f}"
        body = {
            "requestType": "Payment",
            "mid": self._mid,
            "websiteName": self._website,
            "orderId": order_id,
            "txnAmount": {"value": amount_str, "currency": currency},
            "callbackUrl": self._callback_url or "https://localhost/paytm/callback",
        }
        checksum = generate_checksum(body, self._key)
        payload = {"body": body, "head": {"signature": checksum}}
        url = f"{_paytm_base(self._env)}/theia/api/v1/initiateTransaction?mid={self._mid}&orderId={order_id}"
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, json=payload)
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"Paytm initiate failed: {resp.text[:240]}")
        data = resp.json()
        txn_token = (data.get("body") or {}).get("txnToken")
        if not txn_token:
            raise HTTPException(status_code=502, detail="Paytm did not return txnToken")
        base = _paytm_base(self._env)
        return PaymentInitiationResult(
            gateway_order_id=order_id,
            amount=amount_paise,
            currency=currency,
            checkout={
                "provider": "paytm",
                "mid": self._mid,
                "order_id": order_id,
                "txn_token": txn_token,
                "amount": amount_paise,
                "amount_inr": f"{amount_paise / 100:.2f}",
                "environment": self._env,
                "callback_url": self._callback_url,
                "checkout_script_url": f"{base}/merchantpgpui/checkoutjs/merchants/{self._mid}.js",
            },
        )

    def verify_payment(
        self,
        *,
        gateway_order_id: str,
        gateway_payment_id: str,
        gateway_signature: str,
    ) -> PaymentVerificationResult:
        body = {"mid": self._mid, "orderId": gateway_order_id.strip()}
        checksum = generate_checksum(body, self._key)
        payload = {"body": body, "head": {"signature": checksum}}
        url = f"{_paytm_base(self._env)}/v3/order/status"
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, json=payload)
        data = resp.json()
        status_body = data.get("body") or {}
        result = status_body.get("resultInfo", {})
        success = result.get("resultStatus") == "TXN_SUCCESS"
        return PaymentVerificationResult(
            success=success,
            gateway_transaction_id=str(status_body.get("txnId") or gateway_payment_id),
            gateway_order_id=gateway_order_id,
            amount=int(float(status_body.get("txnAmount") or 0) * 100),
            currency="INR",
            raw=data,
            failure_reason=None if success else result.get("resultMsg"),
        )

    def fetch_status(self, *, gateway_order_id: str) -> PaymentVerificationResult:
        return self.verify_payment(
            gateway_order_id=gateway_order_id, gateway_payment_id="", gateway_signature=""
        )

    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        try:
            parsed = json.loads(body.decode("utf-8"))
            checksum = (
                parsed.get("CHECKSUMHASH")
                or parsed.get("checksum")
                or parsed.get("head", {}).get("signature")
                or signature
            )
            if not checksum:
                return False
            verify_body = {k: v for k, v in parsed.items() if k != "CHECKSUMHASH"}
            return verify_checksum(verify_body, self._key, str(checksum))
        except Exception:
            return False

    def refund_payment(self, *, gateway_payment_id: str, amount_paise: int) -> dict[str, Any]:
        """Paytm refund apply API (partial refunds when supported by merchant)."""
        _assert_paytm_live_allowed()
        order_id = gateway_payment_id.strip()
        refund_id = f"REF{uuid.uuid4().hex[:14]}"
        body = {
            "mid": self._mid,
            "orderId": order_id,
            "refId": refund_id,
            "txnType": "REFUND",
            "refundAmount": f"{amount_paise / 100:.2f}",
        }
        checksum = generate_checksum(body, self._key)
        payload = {"body": body, "head": {"signature": checksum}}
        url = f"{_paytm_base(self._env)}/refund/apply"
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, json=payload)
        if resp.status_code >= 400:
            return {"success": False, "gateway_refund_id": refund_id, "failure_reason": resp.text[:300]}
        data = resp.json()
        result = (data.get("body") or {}).get("resultInfo", {})
        ok = result.get("resultStatus") in ("S", "PENDING", "SUCCESS")
        return {
            "success": ok,
            "gateway_refund_id": refund_id,
            "raw": data,
            "failure_reason": None if ok else result.get("resultMsg"),
        }

    def parse_webhook(self, payload: dict[str, Any]) -> PaymentVerificationResult | None:
        status = (payload.get("STATUS") or payload.get("status") or "").upper()
        if status not in ("TXN_SUCCESS", "SUCCESS"):
            return None
        return PaymentVerificationResult(
            success=True,
            gateway_transaction_id=str(payload.get("TXNID") or payload.get("txnId") or ""),
            gateway_order_id=str(payload.get("ORDERID") or payload.get("orderId") or ""),
            amount=int(float(payload.get("TXNAMOUNT") or payload.get("txnAmount") or 0) * 100),
            currency="INR",
            raw=payload,
        )
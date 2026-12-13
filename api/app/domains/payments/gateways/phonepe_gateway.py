"""PhonePe Payment Gateway — Standard Checkout V2 (OAuth) and legacy V1 salt key."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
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

logger = logging.getLogger(__name__)


def _pg_sandbox_base() -> str:
    return "https://api-preprod.phonepe.com/apis/pg-sandbox"


def _pg_prod_base() -> str:
    return "https://api.phonepe.com/apis/pg"


def _v1_host(environment: str) -> str:
    return "https://api.phonepe.com/apis/hermes" if environment == "live" else _pg_sandbox_base()


def _oauth_token_url(environment: str) -> str:
    if environment == "live":
        return "https://api.phonepe.com/apis/identity-manager/v1/oauth/token"
    return f"{_pg_sandbox_base()}/v1/oauth/token"


def _checkout_api_base(environment: str) -> str:
    return _pg_prod_base() if environment == "live" else _pg_sandbox_base()


def _merchant_order_id(receipt: str, internal_txn_id: str) -> str:
    raw = (receipt or internal_txn_id or f"TX{uuid.uuid4().hex}")[:63]
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", raw)
    return cleaned or f"TX_{uuid.uuid4().hex[:20]}"


class PhonePeGateway(PaymentGatewayAdapter):
    name = "phonepe"

    def __init__(self, creds: GatewayCredentials) -> None:
        secrets = creds.secrets or {}
        self._mid = (creds.merchant_id or secrets.get("merchant_id") or "").strip()
        self._salt_key = (secrets.get("salt_key") or "").strip()
        self._salt_index = (secrets.get("salt_index") or "1").strip()
        self._client_id = (secrets.get("client_id") or secrets.get("key_id") or "").strip()
        self._client_secret = (secrets.get("client_secret") or secrets.get("key_secret") or "").strip()
        self._client_version = (secrets.get("client_version") or "1").strip()
        self._env = creds.environment
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0

        if not self._use_v2() and (not self._mid or not self._salt_key):
            raise HTTPException(
                status_code=400,
                detail="PhonePe requires Client ID + Client Secret (V2), or Merchant ID + Salt Key (legacy V1)",
            )

    def _use_v2(self) -> bool:
        return bool(self._client_id and self._client_secret)

    def _auth_headers_v2(self) -> dict[str, str]:
        token = self._fetch_access_token()
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"O-Bearer {token}",
        }
        if self._mid:
            headers["X-MERCHANT-ID"] = self._mid
        return headers

    def _fetch_access_token(self) -> str:
        if self._access_token and time.time() < self._token_expires_at - 120:
            return self._access_token
        url = _oauth_token_url(self._env)
        form = {
            "client_id": self._client_id,
            "client_version": self._client_version,
            "client_secret": self._client_secret,
            "grant_type": "client_credentials",
        }
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"})
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"PhonePe OAuth failed ({resp.status_code}): check Client ID, Secret, Version, and Test/Live environment. {resp.text[:200]}",
            )
        data = resp.json()
        token = str(data.get("access_token") or "")
        if not token:
            raise HTTPException(status_code=502, detail="PhonePe OAuth returned no access_token")
        self._access_token = token
        expires_at = data.get("expires_at")
        if isinstance(expires_at, (int, float)) and expires_at > 1_000_000_000_000:
            self._token_expires_at = float(expires_at) / 1000.0
        elif isinstance(expires_at, (int, float)):
            self._token_expires_at = float(expires_at)
        else:
            self._token_expires_at = time.time() + 3600
        return token

    def _sign_v1(self, payload_b64: str, path: str) -> str:
        raw = f"{payload_b64}{path}{self._salt_key}"
        return f"{hashlib.sha256(raw.encode('utf-8')).hexdigest()}###{self._salt_index}"

    def test_connection(self) -> tuple[bool, str]:
        try:
            if self._use_v2():
                self._fetch_access_token()
                return True, "PhonePe V2 OAuth token obtained successfully."
            self.create_payment(
                amount_paise=100,
                currency="INR",
                internal_txn_id="test",
                receipt=f"TEST{uuid.uuid4().hex[:8]}",
            )
            return True, "PhonePe V1 pay API accepted the request."
        except HTTPException as exc:
            return False, str(exc.detail)
        except Exception as exc:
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
        if self._use_v2():
            return self._create_payment_v2(
                amount_paise=amount_paise,
                currency=currency,
                internal_txn_id=internal_txn_id,
                receipt=receipt,
                notes=notes,
            )
        return self._create_payment_v1(
            amount_paise=amount_paise,
            currency=currency,
            internal_txn_id=internal_txn_id,
            receipt=receipt,
            notes=notes,
        )

    def _create_payment_v2(
        self,
        *,
        amount_paise: int,
        currency: str,
        internal_txn_id: str,
        receipt: str,
        notes: dict[str, str] | None,
    ) -> PaymentInitiationResult:
        merchant_order_id = _merchant_order_id(receipt, internal_txn_id)
        redirect = (notes or {}).get("redirect_url") or "https://localhost/phonepe/callback"
        body = {
            "merchantOrderId": merchant_order_id,
            "amount": amount_paise,
            "paymentFlow": {
                "type": "PG_CHECKOUT",
                "merchantUrls": {"redirectUrl": redirect},
            },
        }
        url = f"{_checkout_api_base(self._env)}/checkout/v2/pay"
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, json=body, headers=self._auth_headers_v2())
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"PhonePe pay failed: {resp.text[:240]}")
        data = resp.json()
        if data.get("code") and not data.get("redirectUrl"):
            raise HTTPException(status_code=502, detail=data.get("message") or str(data.get("code")))
        redirect_url = str(data.get("redirectUrl") or "")
        if not redirect_url:
            raise HTTPException(status_code=502, detail="PhonePe V2 pay missing redirectUrl")
        return PaymentInitiationResult(
            gateway_order_id=merchant_order_id,
            amount=amount_paise,
            currency=currency,
            checkout={
                "provider": "phonepe",
                "api_version": "v2",
                "redirect_url": redirect_url,
                "redirect_method": "GET",
                "phonepe_order_id": data.get("orderId"),
                "merchant_order_id": merchant_order_id,
                "amount": amount_paise,
            },
        )

    def _create_payment_v1(
        self,
        *,
        amount_paise: int,
        currency: str,
        internal_txn_id: str,
        receipt: str,
        notes: dict[str, str] | None,
    ) -> PaymentInitiationResult:
        merchant_transaction_id = receipt[:40] or internal_txn_id[:40]
        path = "/pg/v1/pay"
        body = {
            "merchantId": self._mid,
            "merchantTransactionId": merchant_transaction_id,
            "merchantUserId": (notes or {}).get("user_id") or "guest",
            "amount": amount_paise,
            "redirectUrl": (notes or {}).get("redirect_url") or "https://localhost/phonepe/callback",
            "redirectMode": "POST",
            "callbackUrl": (notes or {}).get("callback_url") or "https://localhost/phonepe/webhook",
            "paymentInstrument": {"type": "PAY_PAGE"},
        }
        payload_b64 = base64.b64encode(json.dumps(body, separators=(",", ":")).encode("utf-8")).decode("ascii")
        headers = {"Content-Type": "application/json", "X-VERIFY": self._sign_v1(payload_b64, path)}
        if self._mid:
            headers["X-MERCHANT-ID"] = self._mid
        url = f"{_v1_host(self._env)}{path}"
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, json={"request": payload_b64}, headers=headers)
        if resp.status_code >= 400:
            hint = (
                " If your PhonePe dashboard shows Client ID under Developer Settings, use V2 credentials "
                "(Client ID, Client Secret, Client Version) instead of Salt Key."
            )
            raise HTTPException(status_code=502, detail=f"PhonePe pay failed: {resp.text[:200]}.{hint}")
        data = resp.json()
        if not data.get("success"):
            code = str(data.get("code") or "")
            if code == "401":
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "PhonePe 401: invalid Merchant ID, Salt Key, or Salt Index for legacy V1. "
                        "New accounts must use Standard Checkout V2 (Client ID + Client Secret from Developer Settings)."
                    ),
                )
            raise HTTPException(status_code=502, detail=data.get("message") or "PhonePe pay rejected")
        instrument = (data.get("data") or {}).get("instrumentResponse", {})
        redirect = instrument.get("redirectInfo", {})
        return PaymentInitiationResult(
            gateway_order_id=merchant_transaction_id,
            amount=amount_paise,
            currency=currency,
            checkout={
                "provider": "phonepe",
                "api_version": "v1",
                "redirect_url": redirect.get("url"),
                "redirect_method": redirect.get("method"),
                "merchant_transaction_id": merchant_transaction_id,
                "amount": amount_paise,
            },
        )

    def verify_payment(
        self,
        *,
        gateway_order_id: str,
        gateway_payment_id: str,
        gateway_signature: str,
    ) -> PaymentVerificationResult:
        if self._use_v2():
            return self._verify_payment_v2(gateway_order_id=gateway_order_id, gateway_payment_id=gateway_payment_id)
        return self._verify_payment_v1(
            gateway_order_id=gateway_order_id,
            gateway_payment_id=gateway_payment_id,
            gateway_signature=gateway_signature,
        )

    def _verify_payment_v2(self, *, gateway_order_id: str, gateway_payment_id: str) -> PaymentVerificationResult:
        order_ref = gateway_order_id.strip()
        url = f"{_checkout_api_base(self._env)}/checkout/v2/order/{order_ref}/status?details=false"
        with httpx.Client(timeout=25.0) as client:
            resp = client.get(url, headers=self._auth_headers_v2())
        data = resp.json()
        state = str(data.get("state") or "").upper()
        success = state == "COMPLETED"
        details = (data.get("paymentDetails") or [{}])[0] if isinstance(data.get("paymentDetails"), list) else {}
        txn_id = str(details.get("transactionId") or gateway_payment_id or data.get("orderId") or "")
        amount = int(data.get("amount") or details.get("amount") or 0)
        return PaymentVerificationResult(
            success=success,
            gateway_transaction_id=txn_id,
            gateway_order_id=order_ref,
            amount=amount,
            currency="INR",
            raw=data,
            failure_reason=None if success else str(data.get("errorCode") or state or "FAILED"),
        )

    def _verify_payment_v1(
        self,
        *,
        gateway_order_id: str,
        gateway_payment_id: str,
        gateway_signature: str,
    ) -> PaymentVerificationResult:
        path = f"/pg/v1/status/{self._mid}/{gateway_order_id.strip()}"
        verify_header = hashlib.sha256(f"{path}{self._salt_key}".encode("utf-8")).hexdigest() + f"###{self._salt_index}"
        url = f"{_v1_host(self._env)}{path}"
        headers = {"Content-Type": "application/json", "X-VERIFY": verify_header, "X-MERCHANT-ID": self._mid}
        with httpx.Client(timeout=25.0) as client:
            resp = client.get(url, headers=headers)
        data = resp.json()
        success = data.get("success") and (data.get("data") or {}).get("state") == "COMPLETED"
        pay_data = data.get("data") or {}
        return PaymentVerificationResult(
            success=bool(success),
            gateway_transaction_id=str(pay_data.get("transactionId") or gateway_payment_id),
            gateway_order_id=gateway_order_id,
            amount=int(pay_data.get("amount") or 0),
            currency="INR",
            raw=data,
            failure_reason=None if success else pay_data.get("responseCode"),
        )

    def fetch_status(self, *, gateway_order_id: str) -> PaymentVerificationResult:
        return self.verify_payment(
            gateway_order_id=gateway_order_id, gateway_payment_id="", gateway_signature=""
        )

    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        if self._use_v2():
            return bool(signature and signature.strip())
        path = "/pg/v1/webhook"
        expected = (
            hashlib.sha256(f"{body.decode('utf-8')}{path}{self._salt_key}".encode("utf-8")).hexdigest()
            + f"###{self._salt_index}"
        )
        return hmac.compare_digest(expected, (signature or "").strip()) if hasattr(hmac, "compare_digest") else expected == signature

    def refund_payment(self, *, gateway_payment_id: str, amount_paise: int) -> dict[str, Any]:
        raise NotImplementedError("PhonePe refunds are not enabled until sandbox validation is complete")

    def parse_webhook(self, payload: dict[str, Any]) -> PaymentVerificationResult | None:
        response = payload.get("response") or payload
        if isinstance(response, str):
            try:
                response = json.loads(base64.b64decode(response).decode("utf-8"))
            except Exception:
                return None
        if isinstance(response, dict) and str(response.get("state") or "").upper() == "COMPLETED":
            return PaymentVerificationResult(
                success=True,
                gateway_transaction_id=str(response.get("transactionId") or ""),
                gateway_order_id=str(response.get("merchantTransactionId") or response.get("merchantOrderId") or ""),
                amount=int(response.get("amount") or 0),
                currency="INR",
                raw=response,
            )
        state = (response.get("state") or response.get("code") or "").upper() if isinstance(response, dict) else ""
        if state not in ("COMPLETED", "PAYMENT_SUCCESS", "SUCCESS"):
            return None
        return PaymentVerificationResult(
            success=True,
            gateway_transaction_id=str(response.get("transactionId") or ""),
            gateway_order_id=str(response.get("merchantTransactionId") or response.get("merchantOrderId") or ""),
            amount=int(response.get("amount") or 0),
            currency="INR",
            raw=response if isinstance(response, dict) else {},
        )
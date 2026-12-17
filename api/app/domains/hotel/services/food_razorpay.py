"""Razorpay Standard Checkout — order create + signature verify (keys server-only)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
import warnings
from typing import Any

warnings.filterwarnings(
    "ignore",
    message="pkg_resources is deprecated as an API",
    category=UserWarning,
)

import razorpay
from fastapi import HTTPException

from app.core.config import Settings

logger = logging.getLogger(__name__)


def _strip_env_secret(value: str) -> str:
    return (value or "").strip().strip('"').strip("'")


def _razorpay_client(settings: Settings) -> tuple[razorpay.Client, str]:
    key_id = _strip_env_secret(settings.RAZORPAY_KEY_ID)
    key_secret = _strip_env_secret(settings.RAZORPAY_KEY_SECRET)
    if not key_id or not key_secret:
        raise HTTPException(status_code=503, detail="Razorpay is not configured")
    if not key_id.startswith("rzp_"):
        raise HTTPException(
            status_code=503,
            detail="RAZORPAY_KEY_ID must start with rzp_test_ or rzp_live_ (set in platform-api/api/.env)",
        )
    return razorpay.Client(auth=(key_id, key_secret)), key_id


def _razorpay_http_exception(exc: Exception) -> HTTPException:
    message = str(exc).strip() or "Unknown Razorpay error"
    lower = message.lower()
    if "rate" in lower or "too many" in lower or "429" in lower:
        return HTTPException(
            status_code=429,
            detail="Razorpay is rate-limiting checkout. Wait about a minute, then try again.",
        )
    if "authentication" in lower or "unauthorized" in lower:
        return HTTPException(
            status_code=502,
            detail=(
                "Razorpay rejected the API keys in platform-api/api/.env. "
                "In Razorpay Dashboard → Test mode, copy a matching Key ID and Key Secret, "
                "then restart the API on port 8080."
            ),
        )
    return HTTPException(status_code=502, detail=f"Razorpay order creation failed: {message}")


def create_food_razorpay_order(
    settings: Settings,
    *,
    amount: int,
    currency: str = "INR",
    receipt: str | None = None,
) -> dict[str, Any]:
    if amount < 100:
        raise HTTPException(status_code=400, detail="Amount must be at least 100 paise")
    client, key_id = _razorpay_client(settings)
    rcpt = (receipt or f"food_{amount}").strip()[:40]
    payload = {"amount": amount, "currency": currency, "receipt": rcpt}
    last_exc: Exception | None = None
    for attempt in range(2):
        if attempt > 0:
            time.sleep(2.5)
        try:
            order = client.order.create(payload)
            last_exc = None
            break
        except HTTPException:
            raise
        except Exception as exc:
            last_exc = exc
            mapped = _razorpay_http_exception(exc)
            if mapped.status_code == 429 and attempt == 0:
                logger.warning("Razorpay rate limit on create-order; retrying once: %s", exc)
                continue
            raise mapped from exc
    if last_exc is not None:
        raise _razorpay_http_exception(last_exc) from last_exc

    return {
        "order_id": order["id"],
        "amount": order["amount"],
        "currency": order["currency"],
        "key_id": key_id,
    }


def verify_food_razorpay_payment(
    settings: Settings,
    *,
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> dict[str, Any]:
    key_secret = _strip_env_secret(settings.RAZORPAY_KEY_SECRET)
    if not key_secret:
        raise HTTPException(status_code=503, detail="Razorpay is not configured")

    order_id = razorpay_order_id.strip()
    payment_id = razorpay_payment_id.strip()
    signature = razorpay_signature.strip()
    if not order_id or not payment_id or not signature:
        raise HTTPException(status_code=400, detail="Missing payment verification fields")

    expected = hmac.new(
        key_secret.encode("utf-8"),
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=400, detail="Payment signature mismatch")

    return {
        "verified": True,
        "razorpay_order_id": order_id,
        "razorpay_payment_id": payment_id,
    }


def verify_razorpay_webhook_signature(settings: Settings, body: bytes, signature: str) -> None:
    secret = _strip_env_secret(settings.RAZORPAY_WEBHOOK_SECRET)
    if not secret:
        raise HTTPException(status_code=503, detail="Razorpay webhook secret is not configured")
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, (signature or "").strip()):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")


def handle_razorpay_webhook_event(db, event: dict[str, Any], *, settings: Settings | None = None) -> None:
    from sqlalchemy import select

    from app.db.models.hotel import HotelRazorpayWebhookEvent
    from app.db.models.payments import PaymentTransaction
    from app.domains.hotel.services import food_db

    event_id = str(event.get("id") or event.get("event_id") or "").strip()
    name = str(event.get("event") or "")
    if event_id and db.get(HotelRazorpayWebhookEvent, event_id):
        return
    if name != "payment.captured":
        return
    payload = event.get("payload") or {}
    payment_entity = ((payload.get("payment") or {}).get("entity")) or {}
    order_id = str(payment_entity.get("order_id") or "").strip()
    payment_id = str(payment_entity.get("id") or "").strip()
    amount = int(payment_entity.get("amount") or 0)
    if not order_id or not payment_id:
        return

    txn = db.scalar(select(PaymentTransaction).where(PaymentTransaction.gateway_order_id == order_id))
    if txn and settings is not None:
        from app.domains.payments.services import payment_service as pay_svc

        if txn.payment_status != "SUCCESS":
            if amount and amount != txn.amount:
                return
            pay_svc.apply_verification(
                db,
                settings,
                txn,
                True,
                gateway_transaction_id=payment_id,
                gateway_order_id=order_id,
                failure_reason=None,
                raw=payment_entity if isinstance(payment_entity, dict) else {},
            )
    else:
        food_db.mark_checkout_payment_verified(
            db, razorpay_order_id=order_id, razorpay_payment_id=payment_id
        )
    if event_id:
        db.add(HotelRazorpayWebhookEvent(event_id=event_id, event_type=name))
        db.commit()
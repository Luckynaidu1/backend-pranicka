"""Build gateway adapters from stored configuration."""
from __future__ import annotations

from fastapi import HTTPException

from app.core.config import Settings
from app.core.crypto.credential_encryption import decrypt_credentials
from app.db.models.payments import PaymentGatewayConfig
from app.domains.payments.gateways.base import GatewayCredentials, PaymentGatewayAdapter
from app.domains.payments.gateways.paytm_gateway import PaytmGateway
from app.domains.payments.gateways.phonepe_gateway import PhonePeGateway
from app.domains.payments.gateways.razorpay_gateway import RazorpayGateway


def credentials_from_config(settings: Settings, row: PaymentGatewayConfig) -> GatewayCredentials:
    secrets: dict[str, str] = {}
    if row.encrypted_credentials:
        secrets = {k: str(v) for k, v in decrypt_credentials(settings.PAYMENT_CREDENTIALS_ENCRYPTION_KEY, row.encrypted_credentials).items()}
    return GatewayCredentials(
        merchant_id=row.merchant_id,
        environment=row.environment,
        secrets=secrets,
    )


def build_gateway(settings: Settings, row: PaymentGatewayConfig) -> PaymentGatewayAdapter:
    creds = credentials_from_config(settings, row)
    name = row.gateway_name
    if name == "razorpay":
        return RazorpayGateway(creds)
    if name == "paytm":
        return PaytmGateway(creds)
    if name == "phonepe":
        return PhonePeGateway(creds)
    raise HTTPException(status_code=400, detail=f"Unsupported gateway: {name}")


def build_razorpay_fallback(settings: Settings) -> RazorpayGateway | None:
    key_id = (settings.RAZORPAY_KEY_ID or "").strip()
    key_secret = (settings.RAZORPAY_KEY_SECRET or "").strip()
    if not key_id or not key_secret:
        return None
    creds = GatewayCredentials(
        merchant_id=key_id,
        environment="test" if key_id.startswith("rzp_test_") else "live",
        secrets={"key_id": key_id, "key_secret": key_secret, "webhook_secret": settings.RAZORPAY_WEBHOOK_SECRET or ""},
    )
    return RazorpayGateway(creds)
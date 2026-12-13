import uuid

from app.core.crypto.credential_encryption import decrypt_credentials, encrypt_credentials
from app.domains.payments.services.gateway_config_service import mask_merchant_id


def test_mask_merchant_id():
    assert mask_merchant_id("ABCD1234EFGH") == "ABCD…GH"


def test_credential_roundtrip():
    secret = "test-payment-cred-key-32bytes!!"
    payload = {"key_id": "rzp_test_x", "key_secret": "secret"}
    token = encrypt_credentials(secret, payload)
    assert decrypt_credentials(secret, token) == payload


def test_cross_tenant_gateway_lookup_fails():
    from unittest.mock import MagicMock

    from fastapi import HTTPException

    from app.domains.payments.services.gateway_config_service import get_gateway_for_org
    from app.db.models.payments import PaymentGatewayConfig

    row = PaymentGatewayConfig(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        gateway_name="razorpay",
        merchant_id="mid",
        encrypted_credentials="",
    )
    db = MagicMock()
    db.get.return_value = row
    try:
        get_gateway_for_org(db, row.id, uuid.uuid4())
        assert False, "expected 404"
    except HTTPException as exc:
        assert exc.status_code == 404
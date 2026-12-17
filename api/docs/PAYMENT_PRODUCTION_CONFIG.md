# Payment gateway production configuration

## `PAYMENT_CREDENTIALS_ENCRYPTION_KEY`

- Generate once: `openssl rand -base64 32` (or another 32+ byte secret).
- Store only in your deployment secret manager / environment — **never commit** to Git.
- **Do not rotate** casually: rotating invalidates all stored `encrypted_credentials` until gateways are re-connected.
- Minimum length: 16 characters (32+ recommended).
- Rotation procedure: connect new gateways with fresh secrets, deactivate old configs, then retire the old key only after no transactions reference old configs.

## Property gateways

Each property should have its own active gateway row in `payment_gateway_configs` with encrypted credentials.

## Fallback behaviour

| Variable | Default | Meaning |
|----------|---------|---------|
| `PAYMENT_REQUIRE_PROPERTY_GATEWAY` | `false` | When `true`, env `RAZORPAY_*` is never used for checkout. |
| `PAYMENT_ALLOW_GLOBAL_RAZORPAY_FALLBACK` | `true` | When `false`, checkout fails if no property gateway is active. |
| `PAYTM_PRODUCTION_ENABLED` | `false` | Live Paytm (`environment=live`) is blocked until explicitly enabled after sandbox validation. |

If a property has **any** gateway config rows but **none active**, checkout returns HTTP 422 with a clear message (no silent fallback).

## Production checklist

1. Set `PAYMENT_CREDENTIALS_ENCRYPTION_KEY` to a strong unique value.
2. Set `PAYMENT_REQUIRE_PROPERTY_GATEWAY=true` in production multi-tenant deploys.
3. Connect per-property Razorpay / Paytm / PhonePe in hotel settings.
4. Run Paytm sandbox validation before `PAYTM_PRODUCTION_ENABLED=true`.
5. Configure provider webhooks to `/api/v1/webhooks/payments/{paytm|phonepe|razorpay}`.

## Sandbox testing

Use provider test credentials only. **Do not use production merchant keys in automated tests.**

Live/sandbox API calls against Paytm/PhonePe/Razorpay were **not** executed as part of documentation generation; validate in your staging environment before go-live.
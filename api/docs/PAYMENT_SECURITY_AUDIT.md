# Payment security audit (code review)

**Date:** 2025-12-13 (static review; not a third-party pentest)

## Summary

Architecture is tenant-scoped with server-side amount resolution for checkout order types. Production hardening controls exist but **live Paytm** and **global Razorpay fallback** remain gated by configuration. Sandbox validation is still outstanding.

| Area | Finding | Severity | Recommendation |
|------|---------|----------|----------------|
| Credential storage | Gateway secrets stored encrypted in `payment_gateway_configs.encrypted_credentials` | OK | Rotate keys on compromise; restrict DB access |
| Tenant isolation | Payments and refunds scoped by `organization_id`; property scope on initiate | OK | Keep integration tests for cross-tenant queries |
| Webhook signatures | Razorpay `X-Razorpay-Signature`, PhonePe `X-VERIFY`, Paytm checksum | OK | Reject webhooks when amount ≠ txn.amount (implemented) |
| Amount verification | Client `amount_paise` ignored for food/booking/invite/reservation | OK | Extend if new order types added |
| Idempotency | `idempotency_key` on transactions and refunds | OK | Enforce client keys on retry-heavy UIs |
| Concurrent payments | `_inflight_gateway_paise` blocks duplicate in-flight checkout | OK | Monitor 409 rates |
| Reservation duplicates | Block second SUCCESS `hotel_reservation` txn | OK | |
| Refunds | Auth required (`require_hotel_auth` + `forbid_viewer_mutations`); refundable balance check | Medium | Add role-based refund approval for production |
| Paytm / PhonePe refunds | API wired; not sandbox-validated | High | Validate before automating refunds in prod |
| Logging | Webhook handler returns generic JSON; avoid logging raw bodies in app logs | Low | Audit log processors for PAN/UPI leaks |
| Production activation | `PAYTM_PRODUCTION_ENABLED`, property gateway flags, `PAYMENT_ALLOW_GLOBAL_RAZORPAY_FALLBACK` | OK | Keep fallback off in multi-tenant prod |
| Fulfillment | `fulfilled_at` idempotency on SUCCESS | OK | |

## Remaining production blockers

1. Execute sandbox matrix in `PAYMENT_SANDBOX_VALIDATION.md` with real test merchants.
2. Run PostgreSQL integration suite: `TEST_DATABASE_URL=... pytest tests/integration/test_payments_pg.py`.
3. Operational runbook for failed fulfillment (SUCCESS txn but hotel row not updated).
4. Refund authorization policy (who may call `POST /v1/payments/{id}/refunds`).
5. Do not set `PAYTM_PRODUCTION_ENABLED=true` until Paytm sandbox sign-off.
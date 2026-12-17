# Multi-tenant payment gateways — implementation plan (Pranicka)

## Codebase mapping

| Spec term | Pranicka model |
|-----------|----------------|
| Company | `Organization` (JWT `org`) + admin `Account` (company scope) |
| Branch | `HotelProperty` (`external_id`, optional `branch-{uuid}` from admin sync) |
| Order | `HotelFoodGuestCheckout` / food session cart, `HotelBooking` (PMS), future `order_type` on `payment_transactions` |
| Tenant scope | `organization_id` + optional `property_id` (FK `hotel_properties.id`) |

**Canonical API:** `/Users/gorsarevanth/Documents/untitled folder/Pranicka/platform-api/api`

**Existing payments:** Global env `RAZORPAY_*` in `food_razorpay.py` for guest food & invites; manual `HotelPayment` for reception. No per-property merchant config today.

## Architecture

```
app/domains/payments/
  gateways/          # Provider adapters (base + paytm + phonepe + razorpay)
  services/          # Config CRUD, initiate, verify, webhooks
  schemas/           # Pydantic request/response
  repositories/      # SQLAlchemy access
  router.py          # Mounted at /api/v1 and /v1
app/db/models/payments.py
app/core/crypto/credential_encryption.py
```

## Phases

1. **Data layer** — `payment_gateway_configs`, `payment_transactions`, Alembic migration, credential encryption at rest.
2. **Gateway management API** — CRUD, activate, default, test-connection (org/property scoped, no secret leakage).
3. **Payment processing** — `initiate`, `verify`, `status`, transaction list; link to food checkout via `order_type` + `order_id`.
4. **Webhooks** — `/api/v1/webhooks/payments/{gateway}` with signature verify + idempotency.
5. **Backward compatibility** — If no tenant Razorpay config, fall back to global `RAZORPAY_*` for existing food flows.
6. **Frontend** — Owner Settings → Payment gateways UI, checkout gateway picker, result + history screens.
7. **Tests & docs** — Unit tests for tenancy, webhooks, status machine; `PAYMENT_GATEWAYS_SETUP.md`.

## Security

- Tenant from JWT only; `property_id` query must resolve inside `organization_id`.
- Secrets encrypted with `PAYMENT_CREDENTIALS_ENCRYPTION_KEY`; never returned after save.
- Orders marked PAID only after server verify/webhook.

## Order payment rules

- Reject initiate for already-paid or cancelled orders.
- Store `gateway_config_id` on transaction at initiation.
- Idempotency key on initiate + webhook processing.
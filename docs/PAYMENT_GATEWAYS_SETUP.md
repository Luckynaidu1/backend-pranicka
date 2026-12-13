# Payment gateways setup (Pranicka)

## API base

- Gateway management: `GET/POST /api/v1/payment-gateways` (hotel JWT)
- Checkout: `POST /api/v1/payments/initiate`, `POST /api/v1/payments/{id}/verify`
- Webhooks: `POST /api/v1/webhooks/payments/{paytm|phonepe|razorpay}`

Tenant scope comes from JWT `org` claim. Pass `property_id` (hotel `external_id`) for property-level merchants.

## Environment

```env
PAYMENT_CREDENTIALS_ENCRYPTION_KEY=changeme-min-16-chars
```

Run migration: `cd api && alembic upgrade head`

## Credentials (per gateway)

### Razorpay
- Merchant ID field: **Key ID** (`rzp_test_…` / `rzp_live_…`)
- `key_secret`, optional `webhook_secret`
- Docs: https://razorpay.com/docs/

### Paytm
- `merchant_id`, `merchant_key`, `website` (e.g. WEBSTAGING), `callback_url`
- Docs: https://business.paytm.com/docs/

### PhonePe
- `merchant_id`, `salt_key`, `salt_index`
- Docs: https://developer.phonepe.com/

## Webhooks

Register provider webhooks to your API public URL per gateway path. Signatures are verified with the merchant’s stored secrets.

## Legacy Razorpay

Global `RAZORPAY_*` env vars continue to power existing guest-food flows until a property connects its own Razorpay gateway.

## Official references

Do not invent payloads — validate against current Paytm, PhonePe, and Razorpay docs when going live.
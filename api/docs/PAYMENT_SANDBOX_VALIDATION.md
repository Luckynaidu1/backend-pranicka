# Payment gateway sandbox validation

**Status:** Not executed in CI or this workspace (no test merchant credentials in environment).

Do **not** enable production payments (`PAYTM_PRODUCTION_ENABLED`, live gateway activation) until the rows below are filled with real sandbox run results.

| Provider | Step | Executed | Result | Notes |
|----------|------|----------|--------|-------|
| Paytm | Initiate payment | No | — | |
| Paytm | Checkout (CheckoutJS) | No | — | |
| Paytm | Callback | No | — | |
| Paytm | Webhook | No | — | |
| Paytm | Status API | No | — | |
| Paytm | Refund apply | No | — | Uses `/refund/apply`; validate ORDERID mapping |
| PhonePe | Initiate / redirect | No | — | |
| PhonePe | Webhook `X-VERIFY` | No | — | |
| PhonePe | Status API | No | — | |
| PhonePe | Refund API | No | — | Endpoint path must match merchant PG version |
| Razorpay | Order create | No | — | |
| Razorpay | Checkout | No | — | |
| Razorpay | Signature verify | No | — | |
| Razorpay | Webhook | No | — | |
| Razorpay | Fetch payment / refunds | No | — | |

## How to run manually

1. Configure property-scoped test gateways in hotel admin (test environment only).
2. Exercise flows: guest food, guest invite QR, reception booking advance, **multi-room reservation Pay Now** (`order_type=hotel_reservation`).
3. Record HTTP status, gateway IDs, and DB `payment_transactions` / `payment_refunds` rows.
4. Update this table with date, operator, and pass/fail.
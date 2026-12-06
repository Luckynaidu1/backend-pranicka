# Platform API (Python / FastAPI)

Modular monolith for Lucky Admin, platform IAM, and hotel product APIs.

**Architecture:** [FASTAPI_SAAS_ARCHITECTURE.md](../../docs/FASTAPI_SAAS_ARCHITECTURE.md) — Clean Architecture + DDD modules (`fastapi-saas-starter` pattern).

**Single backend:** FastAPI on **:8080** — admin, platform auth, and **hotel** (`/v1/products/hotel/*`). One Postgres DB: **`platform`**.

## Database

PostgreSQL role **`PRANICKA`** / password **`Lucky@7799`** is created by `docker/postgres/init/02-lucky-admin-role.sql` when Postgres starts with a **fresh** data volume.

Connection string:

```text
postgresql+psycopg://PRANICKA:Lucky%407799@localhost:5432/lucky_admin
```

Do **not** commit real production passwords to git. Use `.env` locally (see `.env.example`).

## Setup

```bash
cd platform-api
docker compose up -d postgres

cd api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# edit ADMIN_API_KEY and INVITATION_TOKEN_PEPPER to 32+ random chars
python run.py
```

API: `http://localhost:8080` — OpenAPI at `/docs` (development).

From repo root: `cd platform-api && ./scripts/dev.sh`

## Security

- Admin routes accept `X-Admin-Api-Key` or `Authorization: Bearer` (portal session after login).
- Invitation tokens are stored as HMAC-SHA256 hashes only.
- Pydantic validation (email, phone, GSTIN, PAN, company vs branch rules).
- Rate limiting (SlowAPI).
- CORS allowlist from env.

## Single `accounts` table

| Field | Meaning |
| --- | --- |
| `account_scope_type` | `company` or `branch` |
| `account_type` | `hotel` or `pg` |
| `parent_account_id` | Required for `branch`; must be a company row |

## Endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/v1/health` | — | Health check |
| POST | `/v1/auth/login` | — | Admin portal sign-in (returns Bearer token) |
| GET | `/v1/auth/me` | Bearer | Current session |
| POST | `/v1/auth/logout` | Bearer | Revoke session (sign out) |
| POST | `/v1/accounts` | Admin key | Create company or branch |
| GET | `/v1/accounts` | Admin key | List (`scope_type`, `account_type`, `parent_id`) |
| GET | `/v1/accounts/{id}` | Admin key | Get account |
| POST | `/v1/invitations` | Admin key | Create invitation + send email |
| GET | `/v1/invitations` | Admin key | List invitations |
| GET | `/v1/invitations/{id}` | Admin key | Get invitation |
| GET | `/v1/public/invitations/{token}` | — | Email preview (same HTML as sent) |

### Create invitation (example)

```bash
curl -sS -X POST http://localhost:8090/v1/invitations \
  -H "Content-Type: application/json" \
  -H "X-Admin-Api-Key: YOUR_KEY" \
  -d '{
    "organization_name": "Sunrise Stay",
    "owner_name": "Ravi Mehta",
    "email": "owner@example.com",
    "owner_phone": "+91 98765 43210",
    "account_type": "hotel",
    "role": "org_admin",
    "tax_registered": false
  }'
```

Invitation email order: **EmailJS** (when `EMAILJS_ENABLED` and keys are set) → **SMTP** (when `SMTP_INVITATIONS_ENABLED` and `SMTP_HOST` are set) → **outbox** file under `var/mail_outbox/`. The create response `email_delivery` is `emailjs`, `smtp`, or `outbox:…`. See [`docs/emailjs/README.md`](../docs/emailjs/README.md).

The invite link uses `INVITE_PUBLIC_BASE_URL?token=…` (default `http://localhost:5001/invitation`). On that page the invitee sets a password via `POST /v1/public/invitations/{token}/accept`, then signs in on the product app with `POST /v1/auth/tenant-login` (`email` + `password`).
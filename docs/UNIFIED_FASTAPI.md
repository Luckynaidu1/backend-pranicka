# Unified FastAPI backend (`platform-api`)

**Architecture:** [FastAPI SaaS Modular Architecture](./FASTAPI_SAAS_ARCHITECTURE.md) (modular monolith + clean/DDD).

**One runtime:** Python FastAPI (`api/`) on port **8080**.  
**One database:** Postgres **`platform`**. No Node.js in `platform-api`.

## What lives in `platform`

| Area | Tables (examples) |
|------|-------------------|
| Org / product login | `organizations`, `users`, `refresh_sessions`, `audit_logs` |
| Hotel | `hotel_properties`, `hotel_rooms`, `hotel_bookings`, … |
| Lucky Admin | `accounts`, `invitations`, `tenant_portal_users`, `admin_portal_sessions` |

## Run

```bash
cd platform-api
./scripts/dev.sh

# Admin CRM schema
cd api && alembic upgrade head

# Fresh DB: apply historical SQL from sql/drizzle-reference/ if needed
```

## Auth routes

| Client | Login path |
|--------|------------|
| Hotel / org JWT | `POST /v1/auth/login` (email + product) |
| Lucky Admin portal | `POST /v1/admin/auth/login` (username) |

Hotel: **`/v1/products/hotel/*`** (native Python routes).

## WhatsApp

Python API supports **Meta Cloud API** (`WHATSAPP_PROVIDER=cloud`).  
The old Baileys (Node) stack was removed; `.whatsapp-auth/` is legacy session data only.
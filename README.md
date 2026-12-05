# platform-api

Python **FastAPI** backend for admin CRM, platform IAM, and hotel APIs (separate from the `platform/` Next.js monorepo). **No Node.js runtime** in this tree.

## Stack

| Layer | Choice |
| --- | --- |
| HTTP | [FastAPI](https://fastapi.tiangolo.com/) + Uvicorn |
| Auth | Argon2id, JWT access + rotating refresh sessions |
| Data | PostgreSQL 16 + SQLAlchemy 2 |
| Migrations | Alembic (`api/alembic/`) + archived SQL in `sql/drizzle-reference/` |
| Rate limit | SlowAPI |
| Hardening | CORS allowlist, audit log, request IDs |

## Layout

```
platform-api/
  api/                    # FastAPI app (:8080)
  sql/drizzle-reference/  # Historical Postgres DDL (reference only)
  scripts/                # Python utilities
  docker-compose.yml      # Postgres (+ optional Redis)
  docs/                   # Architecture notes
```

## Quick start

```bash
cd platform-api
cp .env.example .env
# Edit secrets (JWT_*, TOKEN_PEPPER, ADMIN_API_KEY) — use: openssl rand -base64 48

docker compose up -d postgres

cd api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Or from `platform-api`:

```bash
./scripts/dev.sh
```

API: `http://localhost:8080` — OpenAPI at `/docs` in development.

### Health

```bash
curl http://localhost:8080/v1/health
```

### Platform register (hotel product)

```bash
curl -X POST http://localhost:8080/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{
    "email": "owner@example.com",
    "password": "ChangeMeNow!12345",
    "product": "hotel",
    "organizationName": "Demo Hotel"
  }'
```

### Product-scoped route

```bash
curl http://localhost:8080/v1/products/hotel/summary \
  -H 'Authorization: Bearer YOUR_ACCESS_TOKEN'
```

Admin portal auth lives at `/v1/admin/auth/*` (not `/v1/auth/login`, which is platform IAM).

## Connect frontends

In each Next app (`platform/apps/*`):

```env
NEXT_PUBLIC_API_URL=http://localhost:8080
```

For production, use HTTPS, secure cookies, and a tight `CORS_ORIGINS` list.

## Migrations

```bash
cd api
alembic upgrade head
```

Hotel/platform tables may already exist from prior Drizzle runs; use `sql/drizzle-reference/` only when bootstrapping a fresh DB.

## Security notes

- Never commit `.env`; rotate secrets per environment.
- Refresh tokens are hashed at rest with `TOKEN_PEPPER`.
- Request IDs (`x-request-id`) for tracing.
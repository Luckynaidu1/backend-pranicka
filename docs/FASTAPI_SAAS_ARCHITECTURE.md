# FastAPI SaaS Modular Architecture

**Codename / starter name:** `fastapi-saas-starter`  
**What we are building:** a **modular monolith** with **clean architecture** and **DDD-style** boundaries—one deployable API that can split into services later.

## Pattern stack

| Pattern | Role in this repo |
|--------|-------------------|
| **Modular monolith** | One FastAPI process (`api/`), feature modules (admin, platform, hotel, …) |
| **Clean architecture** | HTTP → application services → domain rules → infrastructure (DB, email, WhatsApp) |
| **DDD** | Bounded contexts: **Lucky Admin**, **Platform IAM**, **Hotel** (future: PG, School, Hospital) |
| **Repository pattern** | SQLAlchemy access behind thin repos (migrate from raw queries in services) |
| **Service layer** | Business workflows (`platform_auth_service`, `invitation_accept`, `hotel/operations.py`) |
| **Multi-tenant** | `organization_id` on platform users; hotel data scoped by org + property |
| **API versioning** | Today: `/v1/...`. Target optional alias: `/api/v1/...` (add when clients migrate) |
| **PostgreSQL + SQLAlchemy 2.0** | Single DB `platform`; hotel DDL archived in `sql/drizzle-reference/`; admin via Alembic |

## Target module layout

Move toward this under `api/app/` (incremental, not big-bang):

```text
app/
├── main.py                 # Composition root: mount routers, middleware, lifespan
├── core/                   # Cross-cutting: config, security, db session, limiter, exceptions
│   ├── config.py
│   ├── database.py         # engine, SessionLocal, get_db
│   └── auth/               # JWT dependencies, bearer context
├── modules/
│   ├── admin/              # Lucky Admin bounded context
│   │   ├── api/            # FastAPI routers (HTTP only)
│   │   ├── application/    # use cases / services
│   │   ├── domain/         # entities, enums, domain errors
│   │   └── infrastructure/ # ORM models, repositories, SMTP
│   ├── platform/           # Org login, register, refresh (product JWT)
│   │   ├── api/
│   │   ├── application/
│   │   ├── domain/
│   │   └── infrastructure/
│   └── hotel/              # Hotel product
│       ├── api/
│       ├── application/
│       ├── domain/
│       └── infrastructure/
└── shared/                 # Kernel types: product slugs, pagination, audit port
```

**Dependency rule (clean architecture):**  
`api` → `application` → `domain` ← `infrastructure` implements ports defined in domain/application.  
No router imports ORM models directly except through services/repos.

## Current code → target module map

| Today | Target module | Notes |
|-------|----------------|-------|
| `routers/auth.py`, `accounts`, `invitations` | `modules/admin/api` | Prefix `/v1/admin/auth`, `/v1/accounts`, … |
| `routers/platform_auth.py`, `platform_auth_service` | `modules/platform/api` + `application` | `/v1/auth/*` |
| `routers/hotel_routes.py` (shim) | `modules/hotel/api` + `application` | `/v1/products/hotel/*` |
| `db/models.py` (admin) | `modules/admin/infrastructure/models` | Stop using `create_all` for hotel tables |
| `db/platform_models.py` (shim) | `modules/platform/infrastructure/models` | IAM ORM |
| — | `modules/hotel/infrastructure/orm_models.py` | Hotel ORM source of truth |
| `dependencies/auth.py` | `core/auth/deps.py` | Shared JWT validation |

## Multi-tenancy model

- **Platform tenant:** `organizations.id` + `users.organization_id` + JWT claims `org`, `product`.
- **Hotel tenant:** same `organization_id`; properties belong to org (`hotel_properties.organization_id`).
- **Admin tenant:** commercial `accounts` / branches (Lucky Admin CRM), synced to platform org on invitation accept.

Enforce tenant in **application layer** (every query filters by `organization_id` from `AuthContext`), not only in routers.

## API versioning

- **Now:** `/v1/health`, `/v1/auth/login`, `/v1/products/hotel/...` (matches existing frontends).
- **Active:** both `/v1` and `/api/v1` (see `app/core/routing.py`). Admin auth stays under `/v1/admin` and `/api/v1/admin` only.

## Schema ownership (production rule)

| Data | Owner | Tool |
|------|--------|------|
| Hotel + platform IAM tables | Hotel / platform modules | SQLAlchemy models + `sql/drizzle-reference/` for bootstrap |
| Admin CRM tables | Admin module | Alembic; **avoid** `create_all` in production |

## Phased migration (recommended order)

1. **Document & freeze** — This file + `UNIFIED_FASTAPI.md`; Node stack removed from `platform-api`. ✅
2. **Core package** — `app/core/{config,database,limiter,auth}`; legacy shims at old paths. ✅
3. **Admin module** — ORM, repos, `AccountService`, `InvitationService`, API routers. ✅
4. **Platform module** — `modules/platform/` (auth service, sync, audit, `UserRepository`, IAM ORM). ✅
5. **Hotel module** — `modules/hotel/` (application + infrastructure ORM + API routers). ✅
6. **Versioning & ops** — Dual mount `/v1` + `/api/v1`, `RequestIdMiddleware`, health (+ Redis), Alembic for admin. ✅
7. **Extract services (optional)** — WhatsApp Cloud webhooks, async jobs — when load requires. ⏳

## What “production-grade” still needs

- Automated tests per module (auth, invitation accept, hotel booking rules)
- Alembic migrations for admin schema (replace `create_all`)
- Secrets & rotation (JWT, `ADMIN_API_KEY`, `TOKEN_PEPPER`)
- Rate limits + audit log writes on sensitive actions (partial: `services/audit.py`)
- WhatsApp: Cloud API in Python only (Baileys removed with Node)
- Observability: request ID, metrics, error tracking

## Naming for repos / packages

| Name | Use |
|------|-----|
| **FastAPI SaaS Modular Architecture** | Internal design doc title |
| **fastapi-saas-starter** | Template/boilerplate name if you open-source a generic version |
| **`api/`** | FastAPI service root (`app/`, `alembic/`, `run.py`) |

## References in this monorepo

- Runbook: [UNIFIED_FASTAPI.md](./UNIFIED_FASTAPI.md)
- DB merge: `scripts/merge_lucky_admin_into_platform.py`
- Historical SQL: `sql/drizzle-reference/`
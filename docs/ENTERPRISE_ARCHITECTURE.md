# Enterprise SaaS Backend Architecture

**Status:** Phase 2 foundation (structure + dual API mounts). Business logic remains in legacy `app/modules/*` until phased file moves.

## Principles

| Concern | Choice |
|---------|--------|
| Shape | Modular monolith (single deployable FastAPI app) |
| Tenancy | Shared PostgreSQL `platform`, row-level isolation by `organization_id` |
| ORM | SQLAlchemy 2.0, one `Base`, one Alembic history |
| API | Versioned per product: `/api/{area}/v1/...` + legacy `/v1/...` |
| Layers | Router → Service (application) → Repository → ORM |

## Target layout (`api/app/`)

```text
app/
├── main.py
├── bootstrap/routes.py       # mounts legacy + enterprise prefixes
├── core/                     # config, middleware, cross-cutting auth helpers
├── db/
│   ├── base.py
│   ├── session.py
│   └── models/               # single ORM registry (no duplicate models)
├── identity/                 # centralized IAM (JWT, users, sessions)
├── tenancy/                  # org context, membership, isolation deps
├── admin/                    # Lucky Admin CRM
│   ├── modules/{accounts,invitations,auth}/  # router, schemas, service, repository
│   └── router.py
├── platform/
│   ├── hotel/modules/        # hotel product (facades → legacy implementation)
│   ├── restaurant/modules/   # scaffold
│   ├── hospital/modules/     # scaffold (+ PHI notes in dependencies)
│   └── school/modules/       # scaffold
├── shared/                   # shared DTOs, errors, pagination
├── integrations/             # WhatsApp, email adapters
└── background/               # future jobs / outbox

migrations/                   # → `alembic/` (same history)
tests/                        # unit / integration per area
```

## API route map

| Area | Enterprise prefix | Legacy (frontends today) |
|------|-------------------|---------------------------|
| Health | `/api/health/v1` | `/v1/health`, `/api/v1/health` |
| Identity (platform auth) | `/api/identity/v1/auth/*` | `/v1/auth/*`, `/api/v1/auth/*` |
| Admin CRM | `/api/admin/v1/*` | `/v1/accounts`, `/v1/invitations`, `/v1/admin/auth/*` |
| Hotel | `/api/hotel/v1/*` | `/v1/products/hotel/*`, `/v1/public/hotel/*` |
| Restaurant | `/api/restaurant/v1/*` | (stub) |
| Hospital | `/api/hospital/v1/*` | (stub) |
| School | `/api/school/v1/*` | (stub) |

## Multi-tenant model (current + target)

- **Organization** owns zero or more **product entitlements** (hotel, restaurant, …).
- **Users** authenticate via **identity**; JWT carries `organization_id` + `product` + `role`.
- **Admin `accounts`** (CRM) sync to platform orgs on invitation accept (`platform.application.sync`).
- **RBAC:** extend `tenancy` with org membership + permission checks (Phase 5+).

## Migration phases (remaining)

3. Alembic: import all models from `app.db.models` only.
4. Move admin ORM/services from `modules/admin` → `admin/modules/*` (delete duplicates).
5. Split hotel `hotel.py` into router/schemas/service/repository under `platform/hotel/modules/`.
6. Restaurant, Hospital, School domain modules.
7. Tests, Docker hardening, hospital PHI controls.

## What not to do

- No microservices until scale requires it.
- No second database or duplicate `Base`.
- No big-bang delete of `app/modules/*` until imports are migrated.
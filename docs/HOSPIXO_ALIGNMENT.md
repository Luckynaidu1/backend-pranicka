# Hospixo-backend alignment

`platform-api/api` now mirrors the **top-level shape** of  
`/Users/gorsarevanth/Documents/GitHub/hospixo-backend`:

| Hospixo | Pranicka (this repo) |
|---------|----------------------|
| `app/api/v1/router.py` | `app/api/v1/router.py` + `app/bootstrap/routes.py` (dual legacy mounts) |
| `app/domains/restaurant/*` | `app/domains/hotel/*`, `domains/restaurant|hospital|school` |
| `app/platform/identity/auth/*` | `app/platform/identity/auth/*` |
| `app/platform/tenancy/*` | `app/platform/tenancy/*` |
| `app/platform/access/*` | `app/platform/access/rbac.py` |
| `app/platform/administration/*` | accounts + portal auth |
| `app/platform/invitations/*` | invitations CRM |
| `app/infrastructure/*` | email, security, jobs |
| `app/middleware/*` | request id, etc. |
| `app/db/model_registry.py` | `import_all_models()` |

**Not ported from Hospixo (yet):** Mongo, async SQLAlchemy, v2 API, outbox workers, RLS, architecture test harness at Hospixo scale.

Tree map: `api/app/STRUCTURE.md`
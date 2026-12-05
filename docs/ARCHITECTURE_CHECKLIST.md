# Architecture quality checklist (target 10/10)

| # | Criterion | Status |
|---|-----------|--------|
| 1 | Modular monolith, product boundaries (`admin`, `identity`, `platform/*`) | Done |
| 2 | Single `Base` + `app/db/models/*` only | Done |
| 3 | Router / schemas / service / repository per admin module | Done |
| 4 | Hotel: `platform/hotel/{router,schemas,services,repository}` | Done |
| 5 | Identity: `identity/{api,schemas,services,repositories}` | Done |
| 6 | Tenancy + RBAC hooks (`tenancy/rbac.py`) | Done |
| 7 | API versioning via `bootstrap/routes.py` (legacy + `/api/{area}/v1`) | Done |
| 8 | Alembic loads `app.db.models` | Done |
| 9 | Automated tests (`tests/unit`, `tests/integration`) | Done |
| 10 | Hospital PHI guard stub (`platform/hospital/dependencies.py`) | Done |
| 11 | Structured logging (`core/logging.py`) | Done |
| 12 | `app/modules/` = deprecated shims only | Done |

Run tests: `pip install -r requirements-dev.txt && pytest tests/`
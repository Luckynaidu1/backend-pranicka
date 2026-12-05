# Migrations

Alembic lives in `../alembic/`. Run:

```bash
alembic upgrade head
```

All ORM models are registered via `app.db.models` (single metadata, no duplicate tables).
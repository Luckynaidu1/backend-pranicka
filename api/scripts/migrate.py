"""Bring the database to the latest schema (run as the deploy's pre-deploy step).

The Alembic baseline (c9596d893d1d) is stamp-only: it assumes the base tables
already exist. On an empty database `alembic upgrade head` therefore fails, so
for a fresh database we create the tables from the models and stamp head.
An existing database gets a normal `alembic upgrade head`.
"""
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import ENUM

from app.db.base import Base
from app.db.model_registry import import_all_models
from app.db.session import engine

cfg = Config("alembic.ini")

if inspect(engine).has_table("users"):
    command.upgrade(cfg, "head")
else:
    import_all_models()
    # The models declare their enums with create_type=False, so create them here.
    enums = {c.type.name: c.type for t in Base.metadata.tables.values()
             for c in t.columns if isinstance(c.type, ENUM)}
    for enum in enums.values():
        enum.create(engine, checkfirst=True)
    Base.metadata.create_all(engine)
    command.stamp(cfg, "head")

"""ORM registry — one import registers all mapped tables for Alembic."""
import app.db.models.admin  # noqa: F401
import app.db.models.hotel  # noqa: F401
import app.db.models.identity  # noqa: F401
import app.db.models.payments  # noqa: F401

from app.db.models.admin import Account, AdminPortalSession, Invitation, TenantPortalUser

__all__ = [
    "Account",
    "AdminPortalSession",
    "Invitation",
    "TenantPortalUser",
]
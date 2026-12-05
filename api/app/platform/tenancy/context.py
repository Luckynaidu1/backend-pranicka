"""Organization scope extracted from authenticated requests."""
from __future__ import annotations

import uuid

from app.core.auth.deps import AuthContext


def organization_uuid(auth: AuthContext) -> uuid.UUID:
    return uuid.UUID(auth.organization_id)


def require_same_organization(auth: AuthContext, organization_id: uuid.UUID) -> None:
    if uuid.UUID(auth.organization_id) != organization_id:
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="Organization scope mismatch")
"""Organization-scoped RBAC."""
from __future__ import annotations

from enum import Enum
from typing import Iterable

from fastapi import Depends, HTTPException, Request

from app.core.auth.deps import AuthContext, forbid_viewer_mutations, require_auth
from app.core.config import Settings, get_settings


class PlatformRole(str, Enum):
    super_admin = "super_admin"
    org_admin = "org_admin"
    operator = "operator"
    viewer = "viewer"


ROLE_RANK = {
    PlatformRole.viewer: 1,
    PlatformRole.operator: 2,
    PlatformRole.org_admin: 3,
    PlatformRole.super_admin: 4,
}


def require_min_role(minimum: PlatformRole):
    def dependency(
        request: Request,
        settings: Settings = Depends(get_settings),
    ) -> AuthContext:
        auth = require_auth(request, settings)
        try:
            role = PlatformRole(auth.role)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="Unknown role") from exc
        if ROLE_RANK[role] < ROLE_RANK[minimum]:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return auth

    return dependency


def require_permissions(*permissions: str):
    """JWT may carry permissions later; today map role → coarse grants."""

    def dependency(
        request: Request,
        settings: Settings = Depends(get_settings),
    ) -> AuthContext:
        auth = require_auth(request, settings)
        if auth.role == "viewer" and permissions:
            raise HTTPException(status_code=403, detail="Viewer cannot perform this action")
        return auth

    return dependency


def assert_org_scope(auth: AuthContext, organization_id: str) -> None:
    if auth.organization_id != organization_id:
        raise HTTPException(status_code=403, detail="Cross-tenant access denied")


__all__ = [
    "AuthContext",
    "PlatformRole",
    "assert_org_scope",
    "forbid_viewer_mutations",
    "require_min_role",
    "require_permissions",
]
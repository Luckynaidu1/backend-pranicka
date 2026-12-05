"""FastAPI dependencies for multi-tenant isolation."""
from __future__ import annotations

from fastapi import Depends, Request

from app.core.auth.deps import AuthContext, require_auth
from app.core.config import Settings, get_settings
from app.platform.tenancy.context import organization_uuid


def current_organization_id(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> str:
    auth: AuthContext = require_auth(request, settings)
    return auth.organization_id


def current_organization_uuid(
    request: Request,
    settings: Settings = Depends(get_settings),
):
    auth: AuthContext = require_auth(request, settings)
    return organization_uuid(auth)
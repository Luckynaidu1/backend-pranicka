from __future__ import annotations

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.auth.deps import AuthContext, require_auth


def require_hotel_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    return require_auth(request, settings, expected_product="hotel")
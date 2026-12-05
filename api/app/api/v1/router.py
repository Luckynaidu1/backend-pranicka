"""Hospixo-style API v1 composition (legacy mounts live in `bootstrap.routes`)."""
from fastapi import APIRouter

from app.api.v1.administration import api_router as admin_api_router
from app.api.v1.administration import auth_router as admin_auth_router
from app.api.v1.administration import public_router as admin_public_router
from app.core.api.health import router as health_router
from app.domains.hotel.router import public_router as hotel_public_router
from app.domains.hotel.router import router as hotel_router
from app.platform.identity.auth.router import router as identity_auth_router
from app.shared.products import router as products_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(identity_auth_router)
api_router.include_router(admin_api_router)
api_router.include_router(admin_public_router)
api_router.include_router(products_router)
api_router.include_router(hotel_router, prefix="/products/hotel")
api_router.include_router(hotel_public_router, prefix="/public/hotel")

__all__ = ["api_router", "admin_auth_router", "health_router"]
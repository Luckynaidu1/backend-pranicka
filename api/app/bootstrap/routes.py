"""Register legacy and enterprise API route prefixes."""
from __future__ import annotations

from fastapi import FastAPI

from app.api.v1.administration import api_router as admin_api_router
from app.api.v1.administration import auth_router as admin_auth_router
from app.api.v1.administration import public_router as admin_public_router
from app.core.api.health import router as health_router
from app.identity.router import router as identity_router
from app.domains.hospital.router import router as hospital_router
from app.domains.hotel.router import public_router as hotel_public_router
from app.domains.hotel.router import router as hotel_api_router
from app.domains.restaurant.router import router as restaurant_router
from app.domains.school.router import router as school_router
from app.shared.products import router as products_router
from app.domains.payments.router import gateway_router as payment_gateway_router
from app.domains.payments.router import payment_router as payments_api_router
from app.domains.payments.router import webhook_router as payment_webhook_router


def _legacy_version_prefixes() -> tuple[str, ...]:
    return ("/v1", "/api/v1")


def register_routes(app: FastAPI) -> None:
    """Dual-mount: keep existing frontends on `/v1`, add `/api/{area}/v1`."""

    for prefix in _legacy_version_prefixes():
        app.include_router(health_router, prefix=prefix)
        app.include_router(identity_router, prefix=prefix)
        app.include_router(admin_api_router, prefix=prefix)
        app.include_router(admin_public_router, prefix=prefix)
        app.include_router(products_router, prefix=prefix)
        app.include_router(admin_auth_router, prefix=f"{prefix}/admin")
        app.include_router(payment_gateway_router, prefix=prefix)
        app.include_router(payments_api_router, prefix=prefix)
        app.include_router(payment_webhook_router, prefix=prefix)
        for hotel_prefix in (f"{prefix}/products/hotel",):
            app.include_router(hotel_api_router, prefix=hotel_prefix)
        for hotel_public_prefix in (f"{prefix}/public/hotel",):
            app.include_router(hotel_public_router, prefix=hotel_public_prefix)

    app.include_router(health_router, prefix="/api/health/v1")
    app.include_router(identity_router, prefix="/api/identity/v1")
    app.include_router(admin_api_router, prefix="/api/admin/v1")
    app.include_router(admin_auth_router, prefix="/api/admin/v1")
    app.include_router(admin_public_router, prefix="/api/admin/v1")
    app.include_router(hotel_api_router, prefix="/api/hotel/v1")
    app.include_router(hotel_public_router, prefix="/api/hotel/v1/public")
    app.include_router(restaurant_router, prefix="/api/restaurant/v1")
    app.include_router(hospital_router, prefix="/api/hospital/v1")
    app.include_router(school_router, prefix="/api/school/v1")
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.bootstrap.routes import register_routes
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.limiter import limiter
from app.middleware.payload_encryption import PayloadEncryptionMiddleware
from app.middleware.request_id import RequestIdMiddleware
from app.db.base import Base
from app.db.model_registry import import_all_models
from app.db.models.admin import Account, AdminPortalSession, Invitation, TenantPortalUser
from app.db.session import engine
from app.infrastructure.whatsapp.baileys_runner import ensure_baileys_bridge, stop_baileys_bridge

configure_logging()
import_all_models()
settings = get_settings()

_ADMIN_BOOTSTRAP_TABLES = [
    Account.__table__,
    Invitation.__table__,
    TenantPortalUser.__table__,
    AdminPortalSession.__table__,
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    import logging

    from app.infrastructure.email.emailjs_config import (
        emailjs_invitations_ready,
        emailjs_missing_fields,
        invitation_email_provider,
    )

    log = logging.getLogger(__name__)
    provider = invitation_email_provider(settings)
    log.info("Invitation emails: provider=%s", provider)
    if settings.EMAILJS_ENABLED and not emailjs_invitations_ready(settings):
        log.warning(
            "EMAILJS_ENABLED but not ready — missing: %s",
            ", ".join(emailjs_missing_fields(settings)),
        )

    Base.metadata.create_all(bind=engine, tables=_ADMIN_BOOTSTRAP_TABLES)
    if settings.WHATSAPP_PROVIDER == "baileys":
        try:
            ensure_baileys_bridge(settings)
        except Exception as exc:
            import logging

            logging.getLogger(__name__).warning("Baileys bridge not started: %s", exc)
    yield
    stop_baileys_bridge()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Enterprise Platform API",
        version="3.0.0",
        docs_url="/docs" if not settings.is_production else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(PayloadEncryptionMiddleware)
    app.add_middleware(SlowAPIMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": "validation_error",
                "message": "Request validation failed",
                "details": exc.errors(),
            },
        )

    @app.get("/health")
    def container_liveness():
        """Cloudflare Container readiness (no DB check)."""
        return {"status": "ok"}

    register_routes(app)
    return app


app = create_app()
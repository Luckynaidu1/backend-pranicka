from __future__ import annotations

from functools import lru_cache
from typing import List, Literal, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8080
    ENVIRONMENT: Literal["development", "production", "test"] = "development"

    DATABASE_URL: str

    @field_validator("DATABASE_URL")
    @classmethod
    def _use_psycopg3_driver(cls, v: str) -> str:
        # requirements.txt ships psycopg (v3); bare postgres:// URLs default to psycopg2.
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v
    REDIS_URL: str = ""

    JWT_ACCESS_SECRET: str = Field(min_length=32, default="dev-jwt-access-secret-min-32-chars!!")
    JWT_REFRESH_SECRET: str = Field(min_length=32, default="dev-jwt-refresh-secret-min-32-chars!")
    JWT_ACCESS_TTL_SECONDS: int = 900
    JWT_REFRESH_TTL_SECONDS: int = 604_800
    TOKEN_PEPPER: str = Field(min_length=16, default="dev-token-pepper-16+")
    COOKIE_SECURE: bool = False
    COOKIE_SAME_SITE: Literal["strict", "lax", "none"] = "lax"

    USE_INTERNAL_PLATFORM_AUTH: bool = True
    PLATFORM_API_BASE_URL: str = ""

    WHATSAPP_PROVIDER: Literal["none", "cloud", "baileys"] = "none"
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_GRAPH_VERSION: str = "v21.0"
    WHATSAPP_DEV_MOCK: bool = False
    WHATSAPP_BAILEYS_AUTH_DIR: str = ".whatsapp-auth"
    WHATSAPP_BAILEYS_BRIDGE_DIR: str = ""
    WHATSAPP_BAILEYS_BRIDGE_PORT: int = 8787
    WHATSAPP_BAILEYS_BRIDGE_URL: str = ""

    ADMIN_API_KEY: str = Field(min_length=32)
    INVITATION_TOKEN_PEPPER: str = Field(min_length=32)

    ADMIN_PORTAL_USERNAME: str = "Pranikka"
    ADMIN_PORTAL_PASSWORD: str = "Lucky@7799"
    ADMIN_PORTAL_DISPLAY_NAME: str = "Pranikka"
    ADMIN_SESSION_TTL_HOURS: int = 12

    CORS_ORIGINS: str = (
        "http://localhost:5001,http://127.0.0.1:5001,"
        "http://localhost:5000,http://localhost:5002,http://localhost:5003,"
        "http://localhost:5004,http://localhost:5005"
    )
    RATE_LIMIT: str = "120/minute"

    INVITE_PUBLIC_BASE_URL: str = "http://localhost:5001/invitation"
    INVITE_TTL_HOURS: int = 168
    """When false, API only stores the invite and returns accept_url; admin sends via EmailJS in the browser."""
    INVITATION_SERVER_EMAIL_ENABLED: bool = False

    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    """AES-GCM key material for per-tenant gateway credentials (min 16 chars)."""
    PAYMENT_CREDENTIALS_ENCRYPTION_KEY: str = Field(
        min_length=16, default="dev-payment-cred-key-32bytes!!"
    )
    """When true, never use env RAZORPAY_* for property checkout; require an active property gateway."""
    PAYMENT_REQUIRE_PROPERTY_GATEWAY: bool = False
    """When false, checkout fails if no property gateway unless RAZORPAY_* env fallback exists."""
    PAYMENT_ALLOW_GLOBAL_RAZORPAY_FALLBACK: bool = True
    """Block live Paytm charges until checksum + sandbox validation is explicitly enabled."""
    PAYTM_PRODUCTION_ENABLED: bool = False
    PAYLOAD_ENCRYPTION_ENABLED: bool = True
    PAYLOAD_ENCRYPTION_REQUIRED: bool = False
    """Base64 or raw passphrase — bootstrap key for login / food QR session (min 32 bytes effective)."""
    PAYLOAD_ENCRYPTION_APP_KEY: str = ""

    # Comma-separated owner WhatsApp numbers (max 2 used) for check-in/out alerts from reception.
    HOTEL_OWNER_NOTIFY_PHONES: str = ""

    PRODUCT_APP_HOTEL_URL: str = "http://localhost:5002"
    PRODUCT_APP_PG_URL: str = "http://localhost:5003"
    PRODUCT_APP_SCHOOL_URL: str = "http://localhost:5004"
    PRODUCT_APP_HOSPITAL_URL: str = "http://localhost:5005"

    SMTP_HOST: str = ""
    """When false, invitations skip SMTP (outbox only). Use on hosts that block outbound :587."""
    SMTP_INVITATIONS_ENABLED: bool = True
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "Lucky Admin <no-reply@lucky.local>"
    MAIL_OUTBOX_DIR: str = "var/mail_outbox"
    """
    When true (default), POST /v1/auth/forgot-password includes resetUrl in JSON when the email exists
    (for support: copy from browser Network tab). Set false on shared/public APIs.
    """
    PASSWORD_RESET_EXPOSE_LINK_IN_RESPONSE: bool = True

    EMAILJS_ENABLED: bool = False
    EMAILJS_SERVICE_ID: str = ""
    EMAILJS_TEMPLATE_ID: str = ""
    """Public key (EmailJS → Account → API keys → Public Key). Sent as user_id in API."""
    EMAILJS_PUBLIC_KEY: str = ""
    """Private key — required for server-side send from Railway (enable in EmailJS account)."""
    EMAILJS_PRIVATE_KEY: str = ""

    AWS_REGION: str = "ap-southeast-2"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_S3_BUCKET: str = "pranika"
    # Optional Railway Object Storage target. Legacy AWS objects remain readable.
    RAILWAY_S3_ENDPOINT_URL: str = ""
    RAILWAY_S3_REGION: str = ""
    RAILWAY_S3_BUCKET: str = ""
    RAILWAY_S3_ACCESS_KEY_ID: str = ""
    RAILWAY_S3_SECRET_ACCESS_KEY: str = ""
    AWS_S3_PREFIX: str = "dev/"
    S3_ID_PROOF_ENABLED: bool = True
    S3_ID_PROOF_SSE: bool = False
    S3_ID_PROOF_PRESIGN_TTL_SECONDS: int = 3600
    # If S3 upload fails (e.g. missing creds locally), store document in DB as data URL.
    S3_ID_PROOF_FALLBACK_ON_ERROR: bool = True
    AWS_PROFILE: str = ""

    # Set DOCS_ENABLED=true to expose /docs even when ENVIRONMENT=production (e.g. a dev deploy).
    DOCS_ENABLED: Optional[bool] = None

    @property
    def docs_enabled(self) -> bool:
        if self.DOCS_ENABLED is not None:
            return self.DOCS_ENABLED
        return not self.is_production

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    def expose_password_reset_link_in_response(self) -> bool:
        return self.ENVIRONMENT == "development" or self.PASSWORD_RESET_EXPOSE_LINK_IN_RESPONSE

    @property
    def payload_encryption_active(self) -> bool:
        return bool(self.PAYLOAD_ENCRYPTION_ENABLED)

    @property
    def payment_require_property_gateway(self) -> bool:
        if self.is_production and self.PAYMENT_REQUIRE_PROPERTY_GATEWAY:
            return True
        return self.PAYMENT_REQUIRE_PROPERTY_GATEWAY

    @property
    def payment_global_razorpay_fallback_allowed(self) -> bool:
        if self.payment_require_property_gateway:
            return False
        return self.PAYMENT_ALLOW_GLOBAL_RAZORPAY_FALLBACK

    @property
    def emailjs_invitations_enabled(self) -> bool:
        from app.infrastructure.email.emailjs_config import emailjs_invitations_ready

        return emailjs_invitations_ready(self)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def product_app_url_for_segment(self, segment_slug: str) -> str:
        mapping = {
            "hotel": self.PRODUCT_APP_HOTEL_URL,
            "hotel-stays": self.PRODUCT_APP_HOTEL_URL,
            "pg-monitor": self.PRODUCT_APP_PG_URL,
            "school-monitor": self.PRODUCT_APP_SCHOOL_URL,
            "hospital-monitor": self.PRODUCT_APP_HOSPITAL_URL,
        }
        return mapping.get(segment_slug, self.PRODUCT_APP_HOTEL_URL)


_DEV_JWT_ACCESS = "dev-jwt-access-secret-min-32-chars!!"
_DEV_JWT_REFRESH = "dev-jwt-refresh-secret-min-32-chars!"
_DEV_ADMIN_PASSWORD = "Lucky@7799"


def validate_settings_for_environment(settings: Settings) -> None:
    """Fail fast when production is misconfigured."""
    if not settings.is_production:
        return
    problems: list[str] = []
    if settings.JWT_ACCESS_SECRET == _DEV_JWT_ACCESS or settings.JWT_REFRESH_SECRET == _DEV_JWT_REFRESH:
        problems.append("JWT secrets must not use development defaults")
    if settings.ADMIN_PORTAL_PASSWORD == _DEV_ADMIN_PASSWORD:
        problems.append("ADMIN_PORTAL_PASSWORD must be changed from the default")
    if not settings.COOKIE_SECURE:
        problems.append("COOKIE_SECURE must be true in production")
    if not settings.RAZORPAY_KEY_ID.strip() or not settings.RAZORPAY_KEY_SECRET.strip():
        problems.append("RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are required in production")
    if settings.PAYLOAD_ENCRYPTION_REQUIRED and not settings.PAYLOAD_ENCRYPTION_APP_KEY.strip():
        problems.append("PAYLOAD_ENCRYPTION_APP_KEY is required when PAYLOAD_ENCRYPTION_REQUIRED is true")
    if problems:
        joined = "; ".join(problems)
        raise RuntimeError(f"Production configuration invalid: {joined}")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    validate_settings_for_environment(settings)
    return settings
/** Env vars forwarded into the FastAPI container (must match api/app/core/config.py). */
export const API_ENV_KEYS = [
  "DATABASE_URL",
  "REDIS_URL",
  "JWT_ACCESS_SECRET",
  "JWT_REFRESH_SECRET",
  "JWT_ACCESS_TTL_SECONDS",
  "JWT_REFRESH_TTL_SECONDS",
  "TOKEN_PEPPER",
  "COOKIE_SECURE",
  "COOKIE_SAME_SITE",
  "USE_INTERNAL_PLATFORM_AUTH",
  "PLATFORM_API_BASE_URL",
  "WHATSAPP_PROVIDER",
  "WHATSAPP_ACCESS_TOKEN",
  "WHATSAPP_PHONE_NUMBER_ID",
  "WHATSAPP_GRAPH_VERSION",
  "WHATSAPP_DEV_MOCK",
  "WHATSAPP_BAILEYS_AUTH_DIR",
  "WHATSAPP_BAILEYS_BRIDGE_PORT",
  "WHATSAPP_BAILEYS_BRIDGE_URL",
  "ADMIN_API_KEY",
  "INVITATION_TOKEN_PEPPER",
  "ADMIN_PORTAL_USERNAME",
  "ADMIN_PORTAL_PASSWORD",
  "ADMIN_PORTAL_DISPLAY_NAME",
  "ADMIN_SESSION_TTL_HOURS",
  "CORS_ORIGINS",
  "RATE_LIMIT",
  "INVITE_PUBLIC_BASE_URL",
  "INVITE_TTL_HOURS",
  "RAZORPAY_KEY_ID",
  "RAZORPAY_KEY_SECRET",
  "RAZORPAY_WEBHOOK_SECRET",
  "PAYLOAD_ENCRYPTION_ENABLED",
  "PAYLOAD_ENCRYPTION_REQUIRED",
  "PAYLOAD_ENCRYPTION_APP_KEY",
  "HOTEL_OWNER_NOTIFY_PHONES",
  "PRODUCT_APP_HOTEL_URL",
  "PRODUCT_APP_PG_URL",
  "PRODUCT_APP_SCHOOL_URL",
  "PRODUCT_APP_HOSPITAL_URL",
  "SMTP_HOST",
  "SMTP_PORT",
  "SMTP_USER",
  "SMTP_PASSWORD",
  "SMTP_FROM",
  "MAIL_OUTBOX_DIR",
  "PASSWORD_RESET_EXPOSE_LINK_IN_RESPONSE",
  "AWS_REGION",
  "AWS_ACCESS_KEY_ID",
  "AWS_SECRET_ACCESS_KEY",
  "AWS_S3_BUCKET",
  "RAILWAY_S3_ENDPOINT_URL",
  "RAILWAY_S3_REGION",
  "RAILWAY_S3_ACCESS_KEY_ID",
  "RAILWAY_S3_SECRET_ACCESS_KEY",
  "RAILWAY_S3_BUCKET",
  "AWS_S3_PREFIX",
  "S3_ID_PROOF_ENABLED",
  "S3_ID_PROOF_SSE",
  "S3_ID_PROOF_PRESIGN_TTL_SECONDS",
  "S3_ID_PROOF_FALLBACK_ON_ERROR",
  "AWS_PROFILE",
] as const;

export type ApiEnvKey = (typeof API_ENV_KEYS)[number];

export function containerEnvFromWorker(env: Env): Record<string, string> {
  const out: Record<string, string> = {
    ENVIRONMENT: pickString(env, "ENVIRONMENT") ?? "production",
    API_HOST: "0.0.0.0",
    API_PORT: "8080",
    PYTHONPATH: "/app",
  };

  for (const key of API_ENV_KEYS) {
    const raw = env[key as keyof Env];
    if (raw === undefined || raw === null) continue;
    if (typeof raw === "string") {
      if (raw !== "") out[key] = raw;
      continue;
    }
    if (typeof raw === "boolean") {
      out[key] = raw ? "true" : "false";
      continue;
    }
    if (typeof raw === "number") {
      out[key] = String(raw);
    }
  }

  if (!out.WHATSAPP_PROVIDER) {
    out.WHATSAPP_PROVIDER = "none";
  }
  return out;
}

function pickString(env: Env, key: keyof Env): string | undefined {
  const value = env[key];
  return typeof value === "string" && value.length > 0 ? value : undefined;
}
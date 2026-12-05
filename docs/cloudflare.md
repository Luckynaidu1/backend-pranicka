# Deploy on Cloudflare (Workers + Containers)

This repo runs the FastAPI app in a **Container** behind a thin **Worker** (`wrangler deploy`).

## Dashboard (Workers Builds)

| Setting | Value |
| --- | --- |
| **Build command** | *(empty)* |
| **Deploy command** | `npm install && npx wrangler deploy` |
| **Root directory** | `/` |

Requires a **paid** Cloudflare plan with **Containers** enabled.

## Required secrets

Set in **Workers** → your worker → **Settings** → **Variables and secrets** (or `npx wrangler secret put NAME`):

- `DATABASE_URL` — external Postgres (Neon, Supabase, etc.)
- `ADMIN_API_KEY` — min 32 chars
- `INVITATION_TOKEN_PEPPER` — min 32 chars
- `JWT_ACCESS_SECRET`, `JWT_REFRESH_SECRET` — production values
- `CORS_ORIGINS` — your frontend URLs (comma-separated)
- `ENVIRONMENT` = `production`
- `COOKIE_SECURE` = `true`

Optional: Razorpay, SMTP, AWS S3, `WHATSAPP_PROVIDER=cloud` + Meta tokens.

**Baileys (QR) WhatsApp is not supported** in Containers; use `WHATSAPP_PROVIDER=none` or `cloud`.

## After deploy

- Worker URL: `https://backend-pranicka.<subdomain>.workers.dev`
- Health: `GET /health` (container) and `GET /v1/health` (API + DB)
- First deploy may take **several minutes** before container routes succeed.

## Local

```bash
npm install
cp .dev.vars.example .dev.vars   # fill DATABASE_URL, etc.
npm run dev
```

Docker must be running for `wrangler dev` to build the image.
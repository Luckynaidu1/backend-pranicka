# Deploy on Cloudflare (Workers + Containers)

This repo runs the FastAPI app in a **Container** behind a thin **Worker** (`wrangler deploy`).

## Dashboard (Workers Builds)

| Setting | Value |
| --- | --- |
| **Build command** | *(empty)* |
| **Deploy command** | `npx wrangler deploy` |
| **Root directory** | `/` |

Requires a **paid** Cloudflare plan with **Containers** enabled.

## Fix: `containers/me` failed (after Docker build succeeds)

Your repo and Dockerfile are fine if the log shows pip install and image export completing, then:

```text
A request to the Cloudflare API (.../containers/me) failed.
```

That almost always means **account or build token**, not your code.

### 1. Workers Paid plan (required)

**Containers do not work on the Free plan.** Upgrade:

**Workers & Pages** → **Plans** → **Workers Paid** (about $5/month).

Wait a minute, then redeploy.

### 2. Workers Builds API token needs Containers permission

Git deploy uses the **build token** (not `wrangler login`). The auto-created token often has **no Containers Edit** scope.

1. **My Profile** → **API Tokens** → find the token named like `Workers Builds - …` (or create a **Custom token**).
2. **Account** permissions for your account must include:
   - **Workers Scripts** → Edit
   - **Containers** → Edit
   - **Workers Builds Configuration** → Edit (or **Workers CI** → Edit)
3. **Workers & Pages** → your worker → **Settings** → **Builds** → **API token** → select that token (or **Create new token** and pick it).
4. **Retry deployment**.

### 3. After deploy succeeds

Set **Variables and secrets** on the worker (see below). Without `DATABASE_URL`, the API will not run.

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
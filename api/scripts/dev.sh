#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Parent shells often export platform-api vars; they override this app's .env and break port/CORS/DB.
unset DATABASE_URL API_PORT API_HOST CORS_ORIGINS 2>/dev/null || true

if [[ -f .venv/bin/activate ]]; then
  # shellcheck source=/dev/null
  source .venv/bin/activate
fi

exec python run.py
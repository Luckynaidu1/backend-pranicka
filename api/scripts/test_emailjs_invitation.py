#!/usr/bin/env python3
"""Send a test invitation email via EmailJS using api/.env settings.

Usage (from platform-api/api):
  python3 scripts/test_emailjs_invitation.py you@example.com
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone

# Allow running without installing as a package when cwd is api/
sys.path.insert(0, ".")

from app.core.config import get_settings
from app.infrastructure.email.emailjs_config import emailjs_missing_fields
from app.infrastructure.email.emailjs_sender import send_invitation_emailjs


async def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python3 scripts/test_emailjs_invitation.py <to_email>", file=sys.stderr)
        raise SystemExit(2)

    to_email = sys.argv[1].strip().lower()
    settings = get_settings()
    missing = emailjs_missing_fields(settings)
    if missing:
        print("EmailJS not ready. Set in api/.env:", ", ".join(missing), file=sys.stderr)
        raise SystemExit(1)

    expires = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    token = "test-token-replace-me"
    accept_url = f"{settings.INVITE_PUBLIC_BASE_URL.rstrip('/')}?token={token}"

    await send_invitation_emailjs(
        settings,
        to_email=to_email,
        owner_name="Test Owner",
        organization_name="Test Organization",
        product_label="Hotel",
        role_label="Organization admin",
        accept_url=accept_url,
        token=token,
        expires_label=expires,
    )
    print(f"EmailJS send OK → {to_email}")


if __name__ == "__main__":
    asyncio.run(main())
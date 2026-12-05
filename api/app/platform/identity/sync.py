from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Literal, Optional

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.platform.administration.domain.enums import AccountProductType
from app.db.models.admin import Account, Invitation, TenantPortalUser
from app.platform.identity.auth.service import provision_and_login

PlatformRole = Literal["org_admin", "operator", "viewer"]


class PlatformSyncError(Exception):
    pass


def _product_slug(
    *,
    account_type: AccountProductType,
    segment_slug: Optional[str],
) -> str:
    if account_type == AccountProductType.pg:
        return "pg-monitor"
    if segment_slug in ("pg-monitor",):
        return "pg-monitor"
    return "hotel"


def product_slug_for_invitation(inv: Invitation) -> str:
    return _product_slug(account_type=inv.account_type, segment_slug=inv.segment_slug)


def product_slug_for_tenant(user: TenantPortalUser, company: Account) -> str:
    return _product_slug(account_type=company.account_type, segment_slug=user.segment_slug)


def _post_json(base_url: str, path: str, payload: dict[str, Any], timeout: float = 30.0) -> tuple[int, dict[str, Any] | str]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            if not raw:
                return resp.status, {}
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed: dict[str, Any] | str = json.loads(raw)
        except json.JSONDecodeError:
            parsed = raw or exc.reason
        return exc.code, parsed


def provision_and_login_platform_user(
    settings: Settings,
    db: Session | None = None,
    *,
    email: str,
    password: str,
    organization_name: str,
    product: str,
    role: PlatformRole = "org_admin",
) -> dict[str, Any]:
    if settings.USE_INTERNAL_PLATFORM_AUTH and db is not None:
        try:
            return provision_and_login(
                db,
                settings,
                email=email,
                password=password,
                organization_name=organization_name,
                product=product,
                role=role,
            )
        except Exception as exc:
            raise PlatformSyncError(str(exc)) from exc

    base = (settings.PLATFORM_API_BASE_URL or "").strip()
    if not base:
        raise PlatformSyncError("PLATFORM_API_BASE_URL is not configured")

    login_body = {
        "email": email.lower(),
        "password": password,
        "product": product,
        "organizationName": organization_name,
    }
    status, data = _post_json(base, "/v1/auth/login", login_body)
    if status == 200 and isinstance(data, dict) and data.get("accessToken"):
        return data
    if status == 409:
        status, data = _post_json(base, "/v1/auth/login", login_body)
        if status == 200 and isinstance(data, dict) and data.get("accessToken"):
            return data

    register_body = {
        "email": email.lower(),
        "password": password,
        "product": product,
        "organizationName": organization_name,
        "role": role,
    }
    reg_status, reg_data = _post_json(base, "/v1/auth/register", register_body)
    if reg_status not in (200, 201) and reg_status != 409:
        detail = reg_data if isinstance(reg_data, str) else reg_data.get("message", reg_data)
        raise PlatformSyncError(f"Platform registration failed ({reg_status}): {detail}")

    status, data = _post_json(base, "/v1/auth/login", login_body)
    if status != 200 or not isinstance(data, dict) or not data.get("accessToken"):
        detail = data if isinstance(data, str) else data.get("message", data)
        raise PlatformSyncError(f"Platform login failed ({status}): {detail}")
    return data
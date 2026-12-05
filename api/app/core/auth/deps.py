from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

import jwt
from fastapi import Depends, HTTPException, Request

from app.core.config import Settings, get_settings

ProductSlug = Literal["admin", "hotel", "pg-monitor", "school-monitor", "hospital-monitor"]


@dataclass
class AuthContext:
    user_id: str
    organization_id: str
    role: str
    product: str
    principal: str = "platform_user"
    hotel_property_id: Optional[str] = None


def require_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
    expected_product: Optional[ProductSlug] = None,
) -> AuthContext:
    header = request.headers.get("authorization") or ""
    if not header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = header[7:].strip()
    try:
        options = {"require": ["exp", "sub"]}
        if expected_product:
            payload = jwt.decode(
                token,
                settings.JWT_ACCESS_SECRET,
                algorithms=["HS256"],
                audience=expected_product,
                issuer="platform-api",
                options=options,
            )
        else:
            payload = jwt.decode(
                token,
                settings.JWT_ACCESS_SECRET,
                algorithms=["HS256"],
                issuer="platform-api",
                options={**options, "verify_aud": False},
            )
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None

    sub = payload.get("sub")
    org = payload.get("org")
    role = payload.get("role")
    product = payload.get("product")
    if not isinstance(sub, str) or not isinstance(org, str):
        raise HTTPException(status_code=401, detail="Invalid token claims")
    if expected_product and product != expected_product:
        raise HTTPException(status_code=401, detail="Invalid token product")

    principal = str(payload.get("principal") or "platform_user")
    hotel_property_id = payload.get("hotelPropertyId")
    if hotel_property_id is not None:
        hotel_property_id = str(hotel_property_id)

    return AuthContext(
        user_id=sub,
        organization_id=str(org),
        role=str(role or "operator"),
        product=str(product or expected_product or "hotel"),
        principal=principal,
        hotel_property_id=hotel_property_id,
    )


def forbid_viewer_mutations(auth: AuthContext) -> None:
    if auth.role == "viewer":
        raise HTTPException(status_code=403, detail="Viewer cannot modify data")


def require_food_guest_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
):
    from app.domains.hotel.services.food_qr_sessions import FoodGuestContext, parse_food_guest_session

    header = request.headers.get("authorization") or ""
    if not header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = header[7:].strip()
    ctx = parse_food_guest_session(settings, token)
    if not ctx:
        raise HTTPException(status_code=401, detail="Invalid or expired food session")
    return ctx
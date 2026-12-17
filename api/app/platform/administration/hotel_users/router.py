from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.infrastructure.security.admin_auth import require_admin_access
from app.platform.administration.hotel_users.schemas import (
    AdminSetHotelUserPasswordRequest,
    AdminSetHotelUserPasswordResponse,
    HotelUserLookupResponse,
)
from app.platform.administration.hotel_users.service import (
    admin_set_hotel_user_password,
    lookup_hotel_user_by_email,
)

router = APIRouter(
    prefix="/hotel-users",
    tags=["hotel-users"],
    dependencies=[Depends(require_admin_access)],
)


@router.get("/lookup", response_model=HotelUserLookupResponse)
def lookup_hotel_user(
    email: str = Query(min_length=3, max_length=254),
    db: Session = Depends(get_db),
) -> HotelUserLookupResponse:
    return lookup_hotel_user_by_email(db, email)


@router.post("/set-password", response_model=AdminSetHotelUserPasswordResponse)
def set_hotel_user_password(
    body: AdminSetHotelUserPasswordRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminSetHotelUserPasswordResponse:
    try:
        normalized = admin_set_hotel_user_password(
            db,
            settings,
            email=str(body.email),
            new_password=body.newPassword,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return AdminSetHotelUserPasswordResponse(
        ok=True,
        message="Password updated for all linked hotel and portal logins for this email.",
        email=normalized,
    )
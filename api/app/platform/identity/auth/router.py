from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.auth.deps import AuthContext, require_auth
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.platform.identity.auth.password_change import change_password_for_auth
from app.platform.identity.auth.password_reset import apply_password_reset, request_password_reset
from app.platform.identity.auth.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    ChangePasswordResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    ResetPasswordResponse,
)
from app.platform.identity.auth.service import (
    AuthAmbiguousLoginError,
    AuthConflictError,
    login_user,
    refresh_cookie_name,
    register_user,
    revoke_refresh_token,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["platform-auth"])


def _cookie_options(settings: Settings) -> dict:
    return {
        "httponly": True,
        "secure": settings.COOKIE_SECURE,
        "samesite": settings.COOKIE_SAME_SITE,
        "path": "/",
        "max_age": settings.JWT_REFRESH_TTL_SECONDS,
    }


def set_refresh_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(refresh_cookie_name(), token, **_cookie_options(settings))


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    try:
        register_user(db, settings, body)
    except AuthConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    login = LoginRequest(
        email=body.email,
        password=body.password,
        product=body.product,
        organizationName=body.organizationName,
    )
    data = login_user(db, settings, login, request)
    set_refresh_cookie(response, settings, data.pop("refreshToken"))
    return AuthResponse(**data)


@router.post("/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    try:
        data = login_user(db, settings, body, request)
    except AuthAmbiguousLoginError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    set_refresh_cookie(response, settings, data.pop("refreshToken"))
    return AuthResponse(**data)


@router.post("/refresh")
def refresh(
    body: RefreshRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    raw = request.cookies.get(refresh_cookie_name())
    if not raw:
        raise HTTPException(status_code=401, detail="Missing refresh cookie")
    rotated = rotate_refresh_token(db, settings, raw, request, body.product)
    set_refresh_cookie(response, settings, rotated.pop("refreshToken"))
    return {"accessToken": rotated["accessToken"], "expiresIn": settings.JWT_ACCESS_TTL_SECONDS}


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
async def forgot_password(
    body: ForgotPasswordRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    data = await request_password_reset(
        db,
        settings,
        email=body.email,
        product=body.product,
        app_origin=body.appOrigin,
    )
    reset_url = data.get("resetUrl") or data.get("devResetUrl")
    if reset_url and settings.expose_password_reset_link_in_response():
        response.headers["X-Password-Reset-Url"] = str(reset_url)
    return ForgotPasswordResponse(**data)


@router.post("/reset-password", response_model=ResetPasswordResponse)
def reset_password(
    body: ResetPasswordRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    try:
        apply_password_reset(db, settings, token=body.token, new_password=body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ResetPasswordResponse(ok=True, message="Password updated. You can sign in now.")


@router.post("/change-password", response_model=ChangePasswordResponse)
def change_password(
    body: ChangePasswordRequest,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if body.product != auth.product:
        raise HTTPException(status_code=400, detail="Product mismatch")
    try:
        change_password_for_auth(
            db,
            settings,
            auth,
            current_password=body.currentPassword,
            new_password=body.newPassword,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ChangePasswordResponse(ok=True, message="Password updated.")


@router.post("/logout")
def logout(
    body: LogoutRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    raw = request.cookies.get(refresh_cookie_name())
    if raw:
        revoke_refresh_token(db, settings, raw, body.product)
    response.delete_cookie(refresh_cookie_name(), path="/")
    return {"ok": True}

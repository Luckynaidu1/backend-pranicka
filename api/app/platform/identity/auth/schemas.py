from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

ProductSlug = Literal["admin", "hotel", "pg-monitor", "school-monitor", "hospital-monitor"]
ProvisionableRole = Literal["org_admin", "operator", "viewer"]


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    product: ProductSlug
    organizationName: Optional[str] = Field(default=None, min_length=2, max_length=120)


class RegisterRequest(LoginRequest):
    organizationName: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=128)
    role: Optional[ProvisionableRole] = None


class AuthUserOut(BaseModel):
    id: str
    email: EmailStr
    role: str
    organizationId: str


class AuthResponse(BaseModel):
    accessToken: str
    expiresIn: int
    user: AuthUserOut


class RefreshRequest(BaseModel):
    product: ProductSlug


class RefreshResponse(BaseModel):
    accessToken: str
    expiresIn: int


class LogoutRequest(BaseModel):
    product: ProductSlug


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    product: ProductSlug = "hotel"
    """Hotel app origin for reset links (e.g. http://192.168.1.5:5002 from NEXT_PUBLIC_APP_URL)."""
    appOrigin: Optional[str] = Field(default=None, max_length=512)


class ForgotPasswordResponse(BaseModel):
    ok: bool = True
    message: str
    """Plain JSON in development when the account exists — visible in browser Network tab."""
    resetUrl: Optional[str] = None
    devResetUrl: Optional[str] = None


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    token: str = Field(min_length=16, max_length=2048)
    password: str = Field(min_length=12, max_length=128)


class ResetPasswordResponse(BaseModel):
    ok: bool = True
    message: str


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    currentPassword: str = Field(min_length=1, max_length=128)
    newPassword: str = Field(min_length=12, max_length=128)
    product: ProductSlug = "hotel"


class ChangePasswordResponse(BaseModel):
    ok: bool = True
    message: str
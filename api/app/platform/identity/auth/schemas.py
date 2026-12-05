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
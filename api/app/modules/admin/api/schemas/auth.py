from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AdminLoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=128)


class AdminLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    display_name: str
    expires_at: datetime


class AdminSessionOut(BaseModel):
    username: str
    display_name: str
    expires_at: datetime
    active: bool


class AdminLogoutResponse(BaseModel):
    status: str = "logged_out"
    message: Optional[str] = None


class TenantLoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class TenantProductLoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    product: str = Field(default="hotel", max_length=64)


class PlatformProductUserOut(BaseModel):
    id: str
    email: str
    role: str
    organizationId: str


class PlatformProductLoginResponse(BaseModel):
    """Matches platform-api auth response for hotel / product apps."""

    accessToken: str
    expiresIn: int
    user: PlatformProductUserOut
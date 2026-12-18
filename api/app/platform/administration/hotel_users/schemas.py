from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

HotelUserAccountKind = Literal["tenant_portal", "platform_user", "hotel_employee"]


class AdminSetHotelUserPasswordRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    newPassword: str = Field(min_length=12, max_length=128)


class AdminSetHotelUserPasswordResponse(BaseModel):
    ok: bool = True
    message: str
    email: EmailStr


class HotelUserLookupResponse(BaseModel):
    found: bool
    email: EmailStr
    displayName: str | None = None
    accountKinds: list[HotelUserAccountKind] = Field(default_factory=list)
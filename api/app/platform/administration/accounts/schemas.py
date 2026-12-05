from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.platform.administration.domain.enums import AccountProductType, AccountScopeType
from app.validation import OrgNameStr, PhoneStr, TaxBlockValidator


class AccountCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    account_scope_type: AccountScopeType
    account_type: AccountProductType
    parent_account_id: Optional[UUID] = None

    organization_name: OrgNameStr
    display_name: Optional[str] = Field(default=None, max_length=120)
    owner_name: OrgNameStr
    owner_email: EmailStr
    owner_phone: PhoneStr

    city: Optional[str] = Field(default=None, max_length=120)
    address: Optional[str] = Field(default=None, max_length=500)

    tax_registered: bool = False
    gst_number: Optional[str] = Field(default=None, max_length=15)
    tax_number: Optional[str] = Field(default=None, max_length=10)

    subscription_definition_id: Optional[str] = Field(default=None, max_length=64)
    segment_slug: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def scope_parent_rules(self) -> "AccountCreate":
        if self.account_scope_type == AccountScopeType.company and self.parent_account_id:
            raise ValueError("Company accounts cannot have a parent")
        if self.account_scope_type == AccountScopeType.branch and not self.parent_account_id:
            raise ValueError("Branch accounts require parent_account_id (company)")
        tax_registered, gst, pan = TaxBlockValidator.apply(
            self.tax_registered,
            self.gst_number,
            self.tax_number,
        )
        object.__setattr__(self, "tax_registered", tax_registered)
        object.__setattr__(self, "gst_number", gst)
        object.__setattr__(self, "tax_number", pan)
        return self


class AccountUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    organization_name: Optional[OrgNameStr] = None
    display_name: Optional[str] = Field(default=None, max_length=120)
    owner_name: Optional[OrgNameStr] = None
    owner_email: Optional[EmailStr] = None
    owner_phone: Optional[PhoneStr] = None

    city: Optional[str] = Field(default=None, max_length=120)
    address: Optional[str] = Field(default=None, max_length=500)

    tax_registered: Optional[bool] = None
    gst_number: Optional[str] = Field(default=None, max_length=15)
    tax_number: Optional[str] = Field(default=None, max_length=10)

    subscription_definition_id: Optional[str] = Field(default=None, max_length=64)
    segment_slug: Optional[str] = Field(default=None, max_length=64)
    status: Optional[str] = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def tax_rules(self) -> "AccountUpdate":
        if self.tax_registered is None and self.gst_number is None and self.tax_number is None:
            return self
        tax_registered = self.tax_registered if self.tax_registered is not None else False
        tax_registered, gst, pan = TaxBlockValidator.apply(
            tax_registered,
            self.gst_number,
            self.tax_number,
        )
        object.__setattr__(self, "tax_registered", tax_registered)
        object.__setattr__(self, "gst_number", gst)
        object.__setattr__(self, "tax_number", pan)
        return self


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_scope_type: AccountScopeType
    account_type: AccountProductType
    parent_account_id: Optional[UUID]
    organization_name: str
    display_name: Optional[str]
    owner_name: str
    owner_email: str
    owner_phone: str
    city: Optional[str]
    address: Optional[str]
    tax_registered: bool
    gst_number: Optional[str]
    tax_number: Optional[str]
    subscription_definition_id: Optional[str]
    segment_slug: Optional[str]
    status: str
    created_at: datetime
    updated_at: datetime
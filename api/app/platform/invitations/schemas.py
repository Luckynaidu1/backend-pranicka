from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.platform.administration.domain.enums import AccountProductType, InvitationRole, InvitationStatus
from app.validation import OrgNameStr, PhoneStr, TaxBlockValidator


class InvitationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    organization_name: OrgNameStr
    owner_name: OrgNameStr
    email: EmailStr
    owner_phone: PhoneStr

    account_type: AccountProductType
    role: InvitationRole = InvitationRole.org_admin
    segment_slug: Optional[str] = Field(default=None, max_length=64)

    subscription_definition_id: Optional[str] = Field(default=None, max_length=64)
    tax_registered: bool = False
    gst_number: Optional[str] = Field(default=None, max_length=15)
    tax_number: Optional[str] = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def tax_rules(self) -> "InvitationCreate":
        tax_registered, gst, pan = TaxBlockValidator.apply(
            self.tax_registered,
            self.gst_number,
            self.tax_number,
        )
        object.__setattr__(self, "tax_registered", tax_registered)
        object.__setattr__(self, "gst_number", gst)
        object.__setattr__(self, "tax_number", pan)
        return self


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invitee_email: str
    owner_name: str
    organization_name: str
    owner_phone: str
    account_type: AccountProductType
    role: InvitationRole
    segment_slug: Optional[str]
    subscription_definition_id: Optional[str]
    tax_registered: bool
    gst_number: Optional[str]
    tax_number: Optional[str]
    status: InvitationStatus
    email_subject: str
    sent_at: datetime
    expires_at: datetime
    company_account_id: Optional[UUID]
    email_delivery: Optional[str] = None
    email_send_error: Optional[str] = Field(
        default=None,
        description="Set on create when EmailJS failed and delivery fell back to SMTP/outbox.",
    )
    accept_url: Optional[str] = Field(
        default=None,
        description="Set only on create — invite link to share when email was not sent.",
    )
    invitation_token: Optional[str] = Field(
        default=None,
        description="Set only on create — raw token for EmailJS {{token}} (not returned on list/get).",
    )


class InvitationAcceptRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    password: str = Field(min_length=12, max_length=128)
    password_confirm: str = Field(min_length=12, max_length=128)

    @model_validator(mode="after")
    def passwords_match(self) -> "InvitationAcceptRequest":
        if self.password != self.password_confirm:
            raise ValueError("Passwords do not match")
        return self


class InvitationAcceptResponse(BaseModel):
    organization_name: str
    segment_slug: str
    login_url: str
    email: str


class InvitationMailPreview(BaseModel):
    """What the invitee sees when opening the email link."""

    organization_name: str
    owner_name: str
    account_type: AccountProductType
    role: InvitationRole
    status: InvitationStatus
    expires_at: datetime
    email_subject: str
    email_html: str
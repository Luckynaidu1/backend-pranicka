"""Admin bounded context — SQLAlchemy ORM (infrastructure)."""
import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.platform.administration.domain.enums import (
    AccountProductType,
    AccountScopeType,
    InvitationRole,
    InvitationStatus,
)

account_scope_type_enum = Enum(AccountScopeType, name="account_scope_type", create_constraint=True)
account_product_type_enum = Enum(AccountProductType, name="account_product_type", create_constraint=True)
invitation_role_enum = Enum(InvitationRole, name="invitation_role", create_constraint=True)
invitation_status_enum = Enum(InvitationStatus, name="invitation_status", create_constraint=True)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "(account_scope_type = 'company' AND parent_account_id IS NULL) "
            "OR (account_scope_type = 'branch' AND parent_account_id IS NOT NULL)",
            name="accounts_scope_parent_check",
        ),
        Index("accounts_scope_type_idx", "account_scope_type"),
        Index("accounts_account_type_idx", "account_type"),
        Index("accounts_parent_idx", "parent_account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_scope_type: Mapped[AccountScopeType] = mapped_column(account_scope_type_enum, nullable=False)
    account_type: Mapped[AccountProductType] = mapped_column(account_product_type_enum, nullable=False)
    parent_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )

    organization_name: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    owner_email: Mapped[str] = mapped_column(String(320), nullable=False)
    owner_phone: Mapped[str] = mapped_column(String(32), nullable=False)

    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    tax_registered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    gst_number: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    tax_number: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    subscription_definition_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    segment_slug: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    parent: Mapped[Optional["Account"]] = relationship(
        "Account",
        remote_side="Account.id",
        back_populates="branches",
    )
    branches: Mapped[List["Account"]] = relationship("Account", back_populates="parent")


class Invitation(Base):
    __tablename__ = "invitations"
    __table_args__ = (
        Index("invitations_status_idx", "status"),
        Index("invitations_email_idx", "invitee_email"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)

    invitee_email: Mapped[str] = mapped_column(String(320), nullable=False)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    organization_name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_phone: Mapped[str] = mapped_column(String(32), nullable=False)

    account_type: Mapped[AccountProductType] = mapped_column(account_product_type_enum, nullable=False)
    role: Mapped[InvitationRole] = mapped_column(invitation_role_enum, nullable=False)
    segment_slug: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    subscription_definition_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tax_registered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    gst_number: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    tax_number: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    status: Mapped[InvitationStatus] = mapped_column(
        invitation_status_enum,
        nullable=False,
        default=InvitationStatus.pending,
    )

    email_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email_html: Mapped[str] = mapped_column(Text, nullable=False)

    company_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TenantPortalUser(Base):
    __tablename__ = "tenant_portal_users"
    __table_args__ = (Index("tenant_portal_users_email_idx", "email"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[InvitationRole] = mapped_column(invitation_role_enum, nullable=False)
    segment_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdminPortalSession(Base):
    __tablename__ = "admin_portal_sessions"
    __table_args__ = (Index("admin_portal_sessions_token_hash_idx", "token_hash", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
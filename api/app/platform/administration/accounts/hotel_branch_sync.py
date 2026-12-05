from __future__ import annotations

import uuid

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db.models.admin import Account
from app.db.models.hotel import HotelProperty
from app.db.models.identity import Organization
from app.domains.hotel.services import operations as hotel_ops
from app.platform.administration.domain.enums import AccountProductType, AccountScopeType


def _organization_for_company(db: Session, company: Account) -> Organization | None:
    """Platform org is provisioned on invitation accept using the company organization name."""
    return db.scalars(
        select(Organization).where(
            and_(
                func.lower(Organization.name) == company.organization_name.strip().lower(),
                Organization.primary_product == "hotel",
            )
        )
    ).first()


def branch_property_external_id(branch_account_id: uuid.UUID) -> str:
    return f"branch-{branch_account_id}"


def sync_hotel_property_for_branch(db: Session, branch: Account, parent: Account) -> HotelProperty | None:
    """
    When admin adds a hotel branch under a company, create a property on the owner's platform org
    so it appears on the hotel owner dashboard (same org as the invited company owner).
    """
    if branch.account_scope_type != AccountScopeType.branch:
        return None
    if branch.account_type != AccountProductType.hotel:
        return None

    org = _organization_for_company(db, parent)
    if org is None:
        return None

    external_id = branch_property_external_id(branch.id)
    existing = hotel_ops.resolve_property_for_org(db, org.id, external_id)
    if existing is not None:
        return existing

    name = (branch.display_name or branch.organization_name).strip()
    hotel_ops.create_hotel_property(
        db,
        org.id,
        {
            "externalId": external_id,
            "name": name,
            "city": branch.city,
            "address": branch.address,
            "foodServiceEnabled": True,
        },
    )
    return hotel_ops.resolve_property_for_org(db, org.id, external_id)


def sync_all_hotel_branches_for_company(db: Session, company: Account) -> int:
    """Backfill hotel properties for branches already created in admin before sync existed."""
    if company.account_scope_type != AccountScopeType.company:
        return 0
    if company.account_type != AccountProductType.hotel:
        return 0
    org = _organization_for_company(db, company)
    if org is None:
        return 0
    branches = db.scalars(
        select(Account).where(
            and_(
                Account.parent_account_id == company.id,
                Account.account_scope_type == AccountScopeType.branch,
            )
        )
    ).all()
    created = 0
    for branch in branches:
        external_id = branch_property_external_id(branch.id)
        if hotel_ops.resolve_property_for_org(db, org.id, external_id) is not None:
            continue
        if sync_hotel_property_for_branch(db, branch, company) is not None:
            created += 1
    return created
from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.platform.administration.accounts.schemas import AccountCreate, AccountUpdate
from app.platform.administration.domain.enums import AccountProductType, AccountScopeType
from app.db.models.admin import Account
from app.platform.administration.accounts.hotel_branch_sync import (
    sync_all_hotel_branches_for_company,
    sync_hotel_property_for_branch,
)
from app.platform.administration.accounts.repository import AccountRepository


class AccountService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = AccountRepository(db)

    def create(self, body: AccountCreate) -> Account:
        if body.parent_account_id:
            parent = self._repo.get(body.parent_account_id)
            if not parent or parent.account_scope_type != AccountScopeType.company:
                raise HTTPException(status_code=400, detail="parent_account_id must reference a company")
            if parent.account_type != body.account_type:
                raise HTTPException(status_code=400, detail="Branch account_type must match parent company")

        parent: Account | None = None
        if body.parent_account_id:
            parent = self._repo.get(body.parent_account_id)

        row = Account(
            account_scope_type=body.account_scope_type,
            account_type=body.account_type,
            parent_account_id=body.parent_account_id,
            organization_name=body.organization_name,
            display_name=body.display_name,
            owner_name=body.owner_name,
            owner_email=body.owner_email.lower(),
            owner_phone=body.owner_phone,
            city=body.city,
            address=body.address,
            tax_registered=body.tax_registered,
            gst_number=body.gst_number,
            tax_number=body.tax_number,
            subscription_definition_id=body.subscription_definition_id,
            segment_slug=body.segment_slug,
        )
        row = self._repo.add(row)

        if (
            body.account_scope_type == AccountScopeType.branch
            and parent is not None
            and parent.account_scope_type == AccountScopeType.company
        ):
            sync_hotel_property_for_branch(self._db, row, parent)

        return row

    def list_accounts(
        self,
        *,
        scope_type: Optional[AccountScopeType] = None,
        account_type: Optional[AccountProductType] = None,
        parent_id: Optional[UUID] = None,
    ) -> List[Account]:
        return self._repo.list_filtered(
            scope_type=scope_type,
            account_type=account_type,
            parent_id=parent_id,
        )

    def get_account(self, account_id: UUID) -> Account:
        row = self._repo.get(account_id)
        if not row:
            raise HTTPException(status_code=404, detail="Account not found")
        return row

    def update_account(self, account_id: UUID, body: AccountUpdate) -> Account:
        row = self.get_account(account_id)
        data = body.model_dump(exclude_unset=True)
        if "owner_email" in data and data["owner_email"]:
            data["owner_email"] = data["owner_email"].lower()
        for key, value in data.items():
            setattr(row, key, value)
        return self._repo.save(row)

    def sync_hotel_branches(self, company_id: UUID) -> int:
        company = self.get_account(company_id)
        if company.account_scope_type != AccountScopeType.company:
            raise HTTPException(status_code=400, detail="Only company accounts can sync hotel branches")
        return sync_all_hotel_branches_for_company(self._db, company)
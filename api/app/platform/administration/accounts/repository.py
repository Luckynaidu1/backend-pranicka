from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.platform.administration.domain.enums import AccountProductType, AccountScopeType
from app.db.models.admin import Account


class AccountRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, row: Account) -> Account:
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return row

    def get(self, account_id: UUID) -> Optional[Account]:
        return self._db.get(Account, account_id)

    def list_filtered(
        self,
        *,
        scope_type: Optional[AccountScopeType] = None,
        account_type: Optional[AccountProductType] = None,
        parent_id: Optional[UUID] = None,
    ) -> List[Account]:
        stmt = select(Account).order_by(Account.created_at.desc())
        if scope_type:
            stmt = stmt.where(Account.account_scope_type == scope_type)
        if account_type:
            stmt = stmt.where(Account.account_type == account_type)
        if parent_id:
            stmt = stmt.where(Account.parent_account_id == parent_id)
        return list(self._db.scalars(stmt).all())

    def save(self, row: Account) -> Account:
        self._db.commit()
        self._db.refresh(row)
        return row
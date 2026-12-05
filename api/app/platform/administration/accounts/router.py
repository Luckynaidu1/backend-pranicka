from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.platform.administration.accounts.schemas import AccountCreate, AccountOut, AccountUpdate
from app.platform.administration.accounts.service import AccountService
from app.infrastructure.security.admin_auth import require_admin_access
from app.platform.administration.domain.enums import AccountProductType, AccountScopeType
from app.db.models.admin import Account

router = APIRouter(
    prefix="/accounts",
    tags=["accounts"],
    dependencies=[Depends(require_admin_access)],
)


def _svc(db: Session = Depends(get_db)) -> AccountService:
    return AccountService(db)


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(body: AccountCreate, svc: AccountService = Depends(_svc)) -> Account:
    return svc.create(body)


@router.get("", response_model=List[AccountOut])
def list_accounts(
    svc: AccountService = Depends(_svc),
    scope_type: Optional[AccountScopeType] = Query(default=None, alias="scope_type"),
    account_type: Optional[AccountProductType] = Query(default=None, alias="account_type"),
    parent_id: Optional[UUID] = Query(default=None),
) -> List[Account]:
    return svc.list_accounts(scope_type=scope_type, account_type=account_type, parent_id=parent_id)


@router.get("/{account_id}", response_model=AccountOut)
def get_account(account_id: UUID, svc: AccountService = Depends(_svc)) -> Account:
    return svc.get_account(account_id)


@router.patch("/{account_id}", response_model=AccountOut)
def update_account(
    account_id: UUID,
    body: AccountUpdate,
    svc: AccountService = Depends(_svc),
) -> Account:
    return svc.update_account(account_id, body)


@router.post("/{account_id}/sync-hotel-branches")
def sync_hotel_branches(account_id: UUID, svc: AccountService = Depends(_svc)) -> dict:
    """Create missing hotel app properties for branches under this company (owner org)."""
    created = svc.sync_hotel_branches(account_id)
    return {"propertiesCreated": created}
"""Admin CRM route bundles (accounts, invitations, portal auth)."""
from fastapi import APIRouter

from app.platform.administration.accounts.router import router as accounts_router
from app.platform.administration.hotel_users.router import router as hotel_users_router
from app.platform.administration.router import router as auth_router
from app.platform.invitations.router import public_router as invitations_public_router
from app.platform.invitations.router import router as invitations_router

api_router = APIRouter(tags=["admin"])
api_router.include_router(accounts_router)
api_router.include_router(hotel_users_router)
api_router.include_router(invitations_router)

public_router = APIRouter(tags=["admin-public"])
public_router.include_router(invitations_public_router)

__all__ = ["api_router", "public_router", "auth_router"]
"""Shim — canonical hotel HTTP: `app.domains.hotel.router`."""
from app.domains.hotel.router import public_router, router

__all__ = ["router", "public_router"]
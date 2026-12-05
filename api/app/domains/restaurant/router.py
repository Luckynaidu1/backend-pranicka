"""Restaurant product API (scaffold)."""
from fastapi import APIRouter

router = APIRouter(tags=["restaurant"])


@router.get("/health")
def restaurant_health() -> dict:
    return {"product": "restaurant", "status": "not_implemented", "version": 1}
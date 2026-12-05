"""School product API (scaffold)."""
from fastapi import APIRouter

router = APIRouter(tags=["school"])


@router.get("/health")
def school_health() -> dict:
    return {"product": "school", "status": "not_implemented", "version": 1}
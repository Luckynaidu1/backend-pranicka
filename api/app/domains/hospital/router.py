"""Hospital product API (scaffold) — add PHI controls before go-live."""
from fastapi import APIRouter

router = APIRouter(tags=["hospital"])


@router.get("/health")
def hospital_health() -> dict:
    return {"product": "hospital", "status": "not_implemented", "version": 1}
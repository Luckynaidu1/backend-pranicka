"""Cross-product namespace routes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.auth.deps import AuthContext, ProductSlug, require_auth
from app.core.config import Settings, get_settings

router = APIRouter(tags=["products"])

_KNOWN: set[str] = {"admin", "hotel", "pg-monitor", "school-monitor", "hospital-monitor"}


@router.get("/products/{product}/summary")
def product_summary(
    product: str,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict:
    expected: ProductSlug | None = product if product in _KNOWN else None  # type: ignore[assignment]
    if product not in _KNOWN:
        raise HTTPException(status_code=404, detail="Unknown product")
    auth = require_auth(request, settings, expected_product=expected)
    return {
        "product": product,
        "organizationId": auth.organization_id,
        "role": auth.role,
        "message": f"{product} API namespace — extend with domain routes here.",
    }
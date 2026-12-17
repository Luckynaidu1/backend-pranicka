"""Server-side advance amounts for multi-room reservations."""
from __future__ import annotations

from typing import Any, Mapping


def online_advance_paise_from_body(*, grand_total_inr: float, body: Mapping[str, Any]) -> int:
    """Compute payable advance in paise for online checkout (never trust client totals)."""
    mode = str(body.get("onlinePaymentIntent") or body.get("paymentMode") or "advance").strip().lower()
    total_paise = max(0, int(round(grand_total_inr * 100)))
    if mode in ("pay_now", "full"):
        return max(100, total_paise) if total_paise > 0 else 0
    if mode in ("at_hotel",):
        return 0
    requested_inr = float(body.get("advancePaid") or 0)
    requested_paise = int(round(requested_inr * 100))
    cap = total_paise
    amount = min(requested_paise, cap) if cap else requested_paise
    if amount < 100 and amount > 0:
        amount = 100
    return max(0, amount)
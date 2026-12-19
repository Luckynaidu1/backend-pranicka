"""Room nightly rate rules (single guest, extra guest, AC vs non-AC adjustments)."""
from __future__ import annotations

from typing import Any, Mapping, Optional

_PRICING_FACILITIES_KEY = "__pricingRules"
_ROOM_META_KEY = "__roomMeta"


def _money_optional(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return round(n, 2) if n >= 0 else None


def normalize_pricing_rules(raw: Any) -> dict[str, Any]:
    if not raw or not isinstance(raw, dict):
        return {}
    cooling = str(raw.get("coolingType") or "ac").strip().lower()
    if cooling not in ("ac", "non_ac"):
        cooling = "ac"
    out: dict[str, Any] = {"coolingType": cooling}
    single = _money_optional(raw.get("singleGuestRate"))
    if single is not None and single > 0:
        out["singleGuestRate"] = single
    two = _money_optional(raw.get("twoGuestRate"))
    if two is not None and two > 0:
        out["twoGuestRate"] = two
    try:
        max_cap = int(raw.get("maxCapacity", raw.get("guestsIncluded", 2)))
    except (TypeError, ValueError):
        max_cap = 2
    out["maxCapacity"] = max(1, min(12, max_cap))
    try:
        guests_included = int(raw.get("guestsIncluded", 2))
    except (TypeError, ValueError):
        guests_included = 2
    out["guestsIncluded"] = max(1, min(12, guests_included))
    extra = _money_optional(raw.get("extraGuestRatePerNight"))
    if extra is not None:
        out["extraGuestRatePerNight"] = extra
    extra_bed = _money_optional(raw.get("extraBedRatePerNight"))
    if extra_bed is not None:
        out["extraBedRatePerNight"] = extra_bed
    rates_raw = raw.get("nightlyRatesByOccupancy")
    if isinstance(rates_raw, list):
        occupancy: list[float] = []
        for item in rates_raw[:12]:
            money = _money_optional(item)
            if money is not None and money > 0:
                occupancy.append(money)
        if occupancy:
            out["nightlyRatesByOccupancy"] = occupancy
    upgrade = _money_optional(raw.get("nonAcBookingUpgradePerNight"))
    if upgrade is not None:
        out["nonAcBookingUpgradePerNight"] = upgrade
    downgrade = _money_optional(raw.get("acBookingDowngradePerNight"))
    if downgrade is not None:
        out["acBookingDowngradePerNight"] = downgrade
    return out


def normalize_room_meta(raw: Any) -> dict[str, Any]:
    if not raw or not isinstance(raw, dict):
        return {}
    label = raw.get("floorLabel")
    if isinstance(label, str) and label.strip():
        return {"floorLabel": label.strip()[:64]}
    return {}


def pricing_rules_from_body(body: Mapping[str, Any]) -> dict[str, Any]:
    if "pricingRules" not in body:
        return {}
    return normalize_pricing_rules(body.get("pricingRules"))


def room_meta_from_body(body: Mapping[str, Any]) -> dict[str, Any]:
    if "floorLabel" not in body:
        return {}
    return normalize_room_meta({"floorLabel": body.get("floorLabel")})


def pricing_rules_for_api(raw: Any) -> dict[str, Any]:
    return normalize_pricing_rules(raw)


def split_facilities_and_pricing(facilities: Any) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    """Extract amenities, pricing rules, and room meta from facilities JSON."""
    amenity_strings: list[str] = []
    pricing: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    if not isinstance(facilities, list):
        return amenity_strings, pricing, meta
    for item in facilities:
        if isinstance(item, dict) and _PRICING_FACILITIES_KEY in item:
            pricing = normalize_pricing_rules(item.get(_PRICING_FACILITIES_KEY))
        elif isinstance(item, dict) and _ROOM_META_KEY in item:
            meta = normalize_room_meta(item.get(_ROOM_META_KEY))
        elif isinstance(item, str) and item.strip():
            amenity_strings.append(item.strip())
    return amenity_strings, pricing, meta


def facilities_with_pricing(
    amenity_strings: list[str],
    pricing_rules: Mapping[str, Any],
    room_meta: Optional[Mapping[str, Any]] = None,
) -> list[Any]:
    """Persist pricing rules and room meta inside facilities JSON."""
    out: list[Any] = list(amenity_strings)
    normalized = normalize_pricing_rules(pricing_rules)
    if normalized:
        out.append({_PRICING_FACILITIES_KEY: normalized})
    meta = normalize_room_meta(room_meta or {})
    if meta:
        out.append({_ROOM_META_KEY: meta})
    return out


def room_max_capacity(rules: Mapping[str, Any] | None) -> int:
    normalized = normalize_pricing_rules(rules or {})
    cap = normalized.get("maxCapacity") or normalized.get("guestsIncluded") or 2
    try:
        n = int(cap)
    except (TypeError, ValueError):
        n = 2
    return max(1, min(12, n))


def _rate_from_tiered_rules(rules: dict[str, Any], guests_count: int, base_price_fallback: float) -> float:
    cap = room_max_capacity(rules)
    count = max(1, min(cap, guests_count))
    single = float(rules.get("singleGuestRate") or 0)
    if count == 1 and single > 0:
        return single
    two = float(rules.get("twoGuestRate") or 0)
    if count == 2:
        return two if two > 0 else base_price_fallback
    two_rate = two if two > 0 else base_price_fallback
    extra_guest = float(rules.get("extraGuestRatePerNight") or 0)
    return two_rate + (count - 2) * extra_guest


def room_nightly_rate_inr(room: Any, guests_count: int) -> float:
    """Mirror hotel app roomNightlyRate — tiered occupancy + extra beds beyond max capacity."""
    try:
        fallback = float(room.base_price or 0)
    except (TypeError, ValueError):
        fallback = 0.0
    if fallback <= 0:
        fallback = 3000.0
    _, pricing, _ = split_facilities_and_pricing(getattr(room, "facilities", None))
    count = max(1, int(guests_count or 1))
    cap = room_max_capacity(pricing)
    occupancy_count = min(count, cap)
    rate = fallback
    if pricing and float(pricing.get("singleGuestRate") or 0) > 0:
        rate = _rate_from_tiered_rules(pricing, occupancy_count, fallback)
    beyond_cap = max(0, count - cap)
    if beyond_cap > 0 and pricing:
        bed_rate = float(pricing.get("extraBedRatePerNight") or 0)
        if bed_rate <= 0:
            bed_rate = float(pricing.get("extraGuestRatePerNight") or 0)
        rate += beyond_cap * bed_rate
    return max(0.0, round(rate, 2))


def estimate_stay_total_inr(room: Any, check_in: str, check_out: str, guests_count: int = 1) -> float:
    from app.domains.hotel.services import operations as ops

    nights = ops._nights(str(check_in), str(check_out))
    nightly = room_nightly_rate_inr(room, guests_count)
    return round(nightly * nights, 2)


def merge_facilities_pricing(
    current_facilities: Any,
    *,
    amenity_strings: Optional[list[str]] = None,
    pricing_rules: Optional[Mapping[str, Any]] = None,
    room_meta: Optional[Mapping[str, Any]] = None,
) -> list[Any]:
    existing_amenities, existing_pricing, existing_meta = split_facilities_and_pricing(current_facilities)
    amenities = amenity_strings if amenity_strings is not None else existing_amenities
    pricing = normalize_pricing_rules(pricing_rules) if pricing_rules is not None else existing_pricing
    meta = normalize_room_meta(room_meta) if room_meta is not None else existing_meta
    return facilities_with_pricing(amenities, pricing, meta)
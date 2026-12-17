"""Server-side payable amount resolution — never trust client amounts."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, List, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelFoodGuestCheckout, HotelProperty, HotelReservation
from app.db.models.payments import PaymentTransaction
from app.domains.hotel.services.food_qr_sessions import FoodGuestContext, prepare_guest_checkout_for_razorpay
from app.domains.hotel.services.guest_invite_db import get_invite
from app.domains.hotel.services.guest_invite_pricing import quote_invite_stay_paise
from app.domains.hotel.services.operations import _money, _resolve_booking


@dataclass
class ResolvedPayable:
    amount_paise: int
    currency: str
    property_id: uuid.UUID
    food_cart: Optional[List[dict[str, Any]]] = None


def _inflight_gateway_paise(
    db: Session, *, organization_id: uuid.UUID, order_type: str, order_id: str
) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(PaymentTransaction.amount), 0)).where(
            PaymentTransaction.organization_id == organization_id,
            PaymentTransaction.order_type == order_type,
            PaymentTransaction.order_id == order_id,
            PaymentTransaction.payment_status.in_(("INITIATED", "PENDING")),
        )
    )
    return int(total or 0)


def resolve_food_checkout_amount(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_external_id: str,
    session_id: str,
    cart_items: List[dict[str, Any]],
) -> ResolvedPayable:
    ctx = FoodGuestContext(
        session_id=session_id,
        organization_id=str(organization_id),
        property_external_id=property_external_id,
        session_code="",
        qr_token="",
    )
    amount_paise, normalized, property_uuid = prepare_guest_checkout_for_razorpay(db, ctx, cart_items)

    paid_txn = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.organization_id == organization_id,
            PaymentTransaction.order_type == "food_checkout",
            PaymentTransaction.order_id == session_id,
            PaymentTransaction.payment_status == "SUCCESS",
        )
    )
    if paid_txn:
        raise HTTPException(status_code=409, detail="Food checkout is already paid")

    checkout = db.get(HotelFoodGuestCheckout, session_id)
    if checkout and checkout.payment_verified:
        raise HTTPException(status_code=409, detail="Food checkout is already paid")

    inflight = _inflight_gateway_paise(
        db, organization_id=organization_id, order_type="food_checkout", order_id=session_id
    )
    if inflight >= amount_paise:
        raise HTTPException(status_code=409, detail="A payment is already in progress for this checkout")

    return ResolvedPayable(
        amount_paise=amount_paise,
        currency="INR",
        property_id=property_uuid,
        food_cart=normalized,
    )


def resolve_hotel_booking_amount(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_row: HotelProperty,
    booking_external_id: str,
) -> ResolvedPayable:
    booking = _resolve_booking(db, property_row.id, booking_external_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if property_row.organization_id != organization_id:
        raise HTTPException(status_code=403, detail="Booking does not belong to this organization")
    if booking.status in ("cancelled", "checked_out"):
        raise HTTPException(status_code=400, detail=f"Cannot pay booking with status {booking.status}")

    total = _money(booking.total_amount)
    paid = _money(booking.advance_paid)
    outstanding_inr = max(0.0, total - paid)
    if outstanding_inr <= 0.009:
        raise HTTPException(status_code=409, detail="Booking has no outstanding balance")

    outstanding_paise = max(100, int(round(outstanding_inr * 100)))
    inflight = _inflight_gateway_paise(
        db,
        organization_id=organization_id,
        order_type="hotel_booking",
        order_id=booking_external_id,
    )
    remaining_paise = outstanding_paise - inflight
    if remaining_paise < 100:
        raise HTTPException(status_code=409, detail="A payment is already in progress for this booking")

    return ResolvedPayable(
        amount_paise=remaining_paise,
        currency="INR",
        property_id=property_row.id,
    )


def resolve_guest_invite_booking_amount(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_row: HotelProperty,
    invite_token: str,
    guests_count: int,
    check_in: str | None = None,
    check_out: str | None = None,
) -> ResolvedPayable:
    invite = get_invite(db, invite_token)
    if not invite or invite.invite_kind != "room_book":
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.organization_id != organization_id or invite.property_id != property_row.id:
        raise HTTPException(status_code=403, detail="Invite does not belong to this property")
    if invite.status == "completed":
        raise HTTPException(status_code=409, detail="Booking already completed")
    paid_txn = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.organization_id == organization_id,
            PaymentTransaction.order_type == "guest_invite_booking",
            PaymentTransaction.order_id == invite_token,
            PaymentTransaction.payment_status == "SUCCESS",
        )
    )
    if paid_txn:
        raise HTTPException(status_code=409, detail="Invite booking is already paid")

    amount_paise = quote_invite_stay_paise(
        db, invite, guests_count=guests_count, check_in=check_in, check_out=check_out
    )
    inflight = _inflight_gateway_paise(
        db,
        organization_id=organization_id,
        order_type="guest_invite_booking",
        order_id=invite_token,
    )
    if inflight >= amount_paise:
        raise HTTPException(status_code=409, detail="A payment is already in progress for this invite")

    return ResolvedPayable(amount_paise=amount_paise, currency="INR", property_id=property_row.id)


def resolve_hotel_reservation_amount(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_row: HotelProperty,
    reservation_external_id: str,
) -> ResolvedPayable:
    reservation = db.scalars(
        select(HotelReservation).where(
            HotelReservation.property_id == property_row.id,
            HotelReservation.external_id == reservation_external_id,
        )
    ).first()
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if property_row.organization_id != organization_id:
        raise HTTPException(status_code=403, detail="Reservation does not belong to this organization")

    paid_txn = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.organization_id == organization_id,
            PaymentTransaction.order_type == "hotel_reservation",
            PaymentTransaction.order_id == reservation_external_id,
            PaymentTransaction.payment_status == "SUCCESS",
        )
    )
    if paid_txn:
        raise HTTPException(status_code=409, detail="Reservation online payment already completed")

    pending = reservation.pending_online_advance_paise
    if not pending or pending < 100:
        total = _money(reservation.total_amount)
        paid = _money(reservation.advance_paid)
        outstanding_paise = max(0, int(round((total - paid) * 100)))
        pending = outstanding_paise
    if pending < 100:
        raise HTTPException(status_code=409, detail="No online advance pending for this reservation")

    inflight = _inflight_gateway_paise(
        db,
        organization_id=organization_id,
        order_type="hotel_reservation",
        order_id=reservation_external_id,
    )
    if inflight >= pending:
        raise HTTPException(status_code=409, detail="A payment is already in progress for this reservation")

    return ResolvedPayable(amount_paise=pending, currency="INR", property_id=property_row.id)


def resolve_payable(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_row: Optional[HotelProperty],
    order_type: str,
    order_id: str,
    food_cart_items: Optional[List[dict[str, Any]]] = None,
    guests_count: Optional[int] = None,
    check_in: Optional[str] = None,
    check_out: Optional[str] = None,
) -> ResolvedPayable:
    if order_type == "food_checkout":
        if not property_row:
            raise HTTPException(status_code=400, detail="property_id required for food checkout")
        if not food_cart_items:
            raise HTTPException(status_code=400, detail="food_cart_items required for food checkout")
        return resolve_food_checkout_amount(
            db,
            organization_id=organization_id,
            property_external_id=property_row.external_id,
            session_id=order_id,
            cart_items=food_cart_items,
        )
    if order_type == "hotel_booking":
        if not property_row:
            raise HTTPException(status_code=400, detail="property_id required for hotel booking payment")
        return resolve_hotel_booking_amount(
            db,
            organization_id=organization_id,
            property_row=property_row,
            booking_external_id=order_id,
        )
    if order_type == "hotel_reservation":
        if not property_row:
            raise HTTPException(status_code=400, detail="property_id required for reservation payment")
        return resolve_hotel_reservation_amount(
            db,
            organization_id=organization_id,
            property_row=property_row,
            reservation_external_id=order_id,
        )
    if order_type == "guest_invite_booking":
        if not property_row:
            raise HTTPException(status_code=400, detail="property_id required for guest invite payment")
        if not guests_count or guests_count < 1:
            raise HTTPException(status_code=400, detail="guests_count is required for guest invite payment")
        return resolve_guest_invite_booking_amount(
            db,
            organization_id=organization_id,
            property_row=property_row,
            invite_token=order_id,
            guests_count=guests_count,
            check_in=check_in,
            check_out=check_out,
        )
    raise HTTPException(status_code=400, detail=f"Unsupported order_type: {order_type}")
"""Hotel product HTTP API (canonical router)."""
from __future__ import annotations

import json
import logging
import uuid
from datetime import date as date_type
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.auth.deps import AuthContext, forbid_viewer_mutations, require_food_guest_auth
from app.core.auth.hotel import require_hotel_auth
from app.core.database import get_db
from app.db.models.hotel import HotelProperty
from app.domains.hotel.services import operations as ops
from app.domains.hotel.services.booking_bill_image import render_booking_bill_image
from app.domains.hotel.services.booking_bills import booking_bill, send_booking_bill_whatsapp
from app.domains.hotel.services.errors import (
    HotelConflictError,
    HotelNotFoundError,
    HotelValidationError,
    map_hotel_error,
)
from app.domains.hotel.services.guest_invites import (
    complete_guest_book_via_invite,
    create_hotel_guest_invite,
    get_public_guest_invite,
    guest_invite_razorpay_create_order,
    guest_invite_razorpay_verify_payment,
    submit_guest_check_in,
    upload_guest_invite_id_proof,
)
from app.domains.hotel.services.hotel_activity_log import (
    list_hotel_activity_logs,
    summary_for_booking_create,
    summary_for_booking_patch,
    summary_for_guest_invite,
    summary_for_guest_upsert,
    summary_for_room_create,
    summary_for_room_patch,
    write_hotel_activity,
)
from app.domains.hotel.services.food_menu import (
    create_menu_category,
    create_menu_menu_category,
    create_menu_entry,
    get_property_menu_rows,
    guest_visible_menu_rows,
    replace_property_menu_rows,
)
from app.domains.hotel.services.food_razorpay import (
    create_food_razorpay_order,
    handle_razorpay_webhook_event,
    verify_food_razorpay_payment,
    verify_razorpay_webhook_signature,
)
from app.domains.hotel.services.owner_stay_notify import notify_booking_stay_event
from app.domains.hotel.services.food_guest_tracking import get_food_guest_order_track
from app.domains.hotel.services.food_qr_sessions import (
    FoodGuestContext,
    create_food_session_from_qr,
    ensure_food_qr_token,
    food_guest_session_info,
    food_guest_session_info_enriched,
    list_food_orders_for_session,
    list_food_order_reports,
    list_kitchen_food_orders,
    mark_food_session_payment_verified,
    place_food_guest_order,
    place_food_pos_order,
    submit_food_guest_room_query,
    update_food_order_status,
)
from app.domains.hotel.services.id_proof import store_id_proof_batch_binary_upload, store_id_proof_binary_upload
from app.infrastructure.storage.s3 import content_disposition_attachment
from app.domains.hotel.services import reservations as res_svc
from app.domains.hotel.services.pms_store_ops import (
    create_inventory_item,
    get_inventory_item,
    create_manual_expenditure,
    create_water_tanker,
    delete_manual_expenditure,
    expenditure_summary,
    list_inventory_alerts,
    list_inventory_items,
    list_water_tankers,
    move_inventory_item,
    update_inventory_item,
    delete_inventory_item,
)
from app.domains.hotel.services.screens import get_hotel_screen_payload
from app.domains.hotel.services.staff import (
    create_employee,
    create_staff_role,
    employee_login,
    get_employee,
    list_employees,
    list_staff_roles,
    set_employee_status,
    update_employee,
)
from app.domains.hotel.services.whatsapp import (
    get_whatsapp_status,
    logout_whatsapp,
    relink_whatsapp,
    send_whatsapp_text,
)

from app.domains.hotel.schemas import (
    BookingBillWhatsAppBody,
    BookingBody,
    BookingPatchBody,
    BookingExtendBody,
    CategoryBody,
    EmployeeLoginBody,
    GuestBookCompleteBody,
    GuestCheckInSubmissionBody,
    GuestInvitePaymentInitiateBody,
    GuestInvitePaymentVerifyBody,
    GuestInviteRazorpayCreateOrderBody,
    ReceptionCheckInCompleteBody,
    GuestUpsertBody,
    GuestInviteBody,
    FoodGuestOrderBody,
    FoodGuestRoomQueryBody,
    FoodMenuCategoryBody,
    FoodMenuMenuCategoryBody,
    FoodMenuEntryBody,
    FoodMenuReplaceBody,
    FoodOrderStatusBody,
    FoodPosOrderBody,
    FoodGuestPaymentInitiateBody,
    FoodGuestPaymentVerifyBody,
    FoodRazorpayCreateOrderBody,
    FoodRazorpayVerifyBody,
    HotelRazorpayCreateOrderBody,
    HotelRazorpayVerifyBody,
    FoodQrSessionBody,
    FoodQrTokenBody,
    HousekeepingCompleteBody,
    MaintenanceBody,
    MultiReservationBody,
    ReservationCancelRoomsBody,
    PaymentBody,
    PropertyBody,
    PmsInventoryItemCreateBody,
    PmsInventoryItemPatchBody,
    PmsInventoryMoveBody,
    PmsWaterTankerCreateBody,
    PropertyPatchBody,
    RoomBody,
    StaffRoleBody,
    WhatsAppBody,
)

router = APIRouter(tags=["hotel"])
public_router = APIRouter(tags=["hotel-public"])

logger = logging.getLogger(__name__)


def _org_id(auth: AuthContext) -> uuid.UUID:
    return uuid.UUID(auth.organization_id)


def _property_or_404(db: Session, auth: AuthContext, property_id: str):
    row = ops.resolve_property_for_org(db, _org_id(auth), property_id)
    if not row:
        raise HTTPException(status_code=404, detail="Property not found")
    if auth.principal == "hotel_employee" and auth.hotel_property_id:
        if auth.hotel_property_id != property_id:
            raise HTTPException(status_code=403, detail="Staff access is limited to your assigned branch")
    return row


def _handle(exc: Exception) -> None:
    code, msg = map_hotel_error(exc)
    raise HTTPException(status_code=code, detail=msg)


@router.get("/staff-roles")
def staff_roles(db: Session = Depends(get_db), auth: AuthContext = Depends(require_hotel_auth)) -> dict:
    return {"roles": list_staff_roles(db, _org_id(auth))}




@router.post("/staff-roles")
def staff_roles_create(
    body: StaffRoleBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    return create_staff_role(db, _org_id(auth), body.model_dump())




@router.post("/employees/login")
def employees_login(
    body: EmployeeLoginBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        result = employee_login(
            db,
            settings,
            body.username,
            body.password,
            organization_id=body.organizationId,
        )
    except HotelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return result


@router.get("/employees")
def employees_list(db: Session = Depends(get_db), auth: AuthContext = Depends(require_hotel_auth)) -> dict:
    return {"employees": list_employees(db, _org_id(auth))}


@router.post("/employees")
def employees_create(
    body: dict[str, Any],
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    try:
        return create_employee(db, settings, _org_id(auth), body)
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.get("/employees/{employee_id}")
def employees_get(
    employee_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    try:
        return get_employee(db, _org_id(auth), employee_id)
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.patch("/employees/{employee_id}")
def employees_patch(
    employee_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    try:
        return update_employee(
            db,
            settings,
            _org_id(auth),
            employee_id,
            body,
            auth_user_id=auth.user_id,
            auth_role=auth.role,
        )
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.patch("/employees/{employee_id}/status")
def employees_status(
    employee_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    status = body.get("status")
    if status not in ("active", "off"):
        raise HTTPException(status_code=400, detail="status must be active or off")
    try:
        return set_employee_status(
            db,
            settings,
            _org_id(auth),
            employee_id,
            status,
            auth_user_id=auth.user_id,
            auth_role=auth.role,
        )
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.get("/properties/{property_id}/messages/whatsapp/status")
def property_whatsapp_status(
    property_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    return get_whatsapp_status(settings, prop.external_id)


@router.post("/properties/{property_id}/messages/whatsapp/relink")
def property_whatsapp_relink(
    property_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return relink_whatsapp(settings, prop.external_id)
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/messages/whatsapp/logout")
def property_whatsapp_logout(
    property_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return logout_whatsapp(settings, prop.external_id)
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/messages/whatsapp")
def property_whatsapp_send(
    property_id: str,
    body: WhatsAppBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return send_whatsapp_text(settings, body.to, body.message, property_id=prop.external_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc




@router.post("/guest-invites")
def guest_invite_create(
    body: GuestInviteBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    try:
        invite = create_hotel_guest_invite(db, _org_id(auth), body.model_dump())
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    prop_ext = str(invite.get("propertyId") or body.propertyId or "").strip()
    if prop_ext:
        try:
            prop = ops.resolve_property_for_org(db, _org_id(auth), prop_ext)
            if prop:
                write_hotel_activity(
                    db,
                    auth=auth,
                    property_row=prop,
                    action="guest_invite.create",
                    summary=summary_for_guest_invite(invite, body.model_dump()),
                    entity_type="guest_invite",
                    entity_id=str(invite.get("token") or ""),
                    details={"roomId": invite.get("roomId"), "phone": body.phone},
                )
        except Exception:
            logger.exception("activity log guest invite")
    return invite


@public_router.get("/guest-invites/{token}")
def guest_invite_public(token: str, db: Session = Depends(get_db)) -> dict:
    data = get_public_guest_invite(db, token)
    if not data:
        raise HTTPException(status_code=404, detail="Invite not found")
    return data


@public_router.post("/guest-invites/{token}/submit-check-in")
def guest_invite_submit_check_in(
    token: str,
    body: GuestCheckInSubmissionBody,
    db: Session = Depends(get_db),
) -> dict:
    try:
        return submit_guest_check_in(db, token, body.model_dump())
    except (HotelNotFoundError, HotelValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@public_router.post("/guest-invites/{token}/id-proof-document")
async def guest_invite_id_proof_document_upload(
    token: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    """Multipart ID upload for guest QR flows (avoids huge base64 JSON on submit)."""
    payload = await file.read()
    try:
        return upload_guest_invite_id_proof(
            db,
            token,
            file_name=file.filename or "id-document",
            content_type=file.content_type or "application/octet-stream",
            payload=payload,
        )
    except HotelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc




@public_router.get("/guest-invites/{token}/payments/gateways/active")
def guest_invite_payment_gateways(
    token: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list:
    from app.domains.payments.services import guest_invite_payments as gip

    try:
        return gip.list_invite_active_gateways(db, settings, token)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@public_router.get("/guest-invites/{token}/payments/quote")
def guest_invite_payment_quote(
    token: str,
    guestsCount: int = Query(1, ge=1),
    checkIn: str | None = Query(None),
    checkOut: str | None = Query(None),
    db: Session = Depends(get_db),
) -> dict:
    from app.domains.payments.services import guest_invite_payments as gip

    try:
        return gip.quote_invite_payment(
            db, token, guests_count=guestsCount, check_in=checkIn, check_out=checkOut
        )
    except HTTPException:
        raise


@public_router.post("/guest-invites/{token}/payments/initiate")
def guest_invite_payment_initiate(
    token: str,
    body: GuestInvitePaymentInitiateBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    from app.domains.payments.services import guest_invite_payments as gip

    try:
        return gip.initiate_invite_checkout(
            db,
            settings,
            token,
            guests_count=body.guestsCount,
            gateway_name=body.gateway_name,
            idempotency_key=body.idempotency_key,
            check_in=body.checkIn,
            check_out=body.checkOut,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@public_router.post("/guest-invites/{token}/payments/{transaction_id}/verify")
def guest_invite_payment_verify(
    token: str,
    transaction_id: uuid.UUID,
    body: GuestInvitePaymentVerifyBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    from app.domains.payments.services import guest_invite_payments as gip

    return gip.verify_invite_checkout(
        db,
        settings,
        token,
        transaction_id=transaction_id,
        gateway_order_id=body.gateway_order_id,
        gateway_payment_id=body.gateway_payment_id,
        gateway_signature=body.gateway_signature,
    )


@public_router.get("/guest-invites/{token}/payments/{transaction_id}/status")
def guest_invite_payment_status(
    token: str,
    transaction_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> dict:
    from app.domains.payments.services import guest_invite_payments as gip

    return gip.invite_payment_status(db, token, transaction_id)


@public_router.post("/guest-invites/{token}/complete-booking")
def guest_invite_complete(
    token: str,
    body: GuestBookCompleteBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return complete_guest_book_via_invite(db, token, body.model_dump())
    except HotelNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (HotelConflictError, HotelValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@public_router.post("/guest-invites/{token}/razorpay/create-order")
def guest_invite_razorpay_create(
    token: str,
    body: GuestInviteRazorpayCreateOrderBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return guest_invite_razorpay_create_order(db, token, body.model_dump(), settings)
    except HTTPException:
        raise
    except HotelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        if msg == "Invite not found":
            raise HTTPException(
                status_code=404,
                detail="Booking link not found — ask reception to generate a new QR or WhatsApp link.",
            ) from exc
        raise HTTPException(status_code=404, detail=msg) from exc


@public_router.post("/guest-invites/{token}/razorpay/verify-payment")
def guest_invite_razorpay_verify(
    token: str,
    body: FoodRazorpayVerifyBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return guest_invite_razorpay_verify_payment(db, token, body.model_dump(), settings)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/properties/{property_id}/food-menu")
def property_food_menu_get(
    property_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    rows = get_property_menu_rows(db, prop)
    return {"rows": rows, "propertyId": prop.external_id, "propertyName": prop.name}


@router.put("/properties/{property_id}/food-menu")
def property_food_menu_replace(
    property_id: str,
    body: FoodMenuReplaceBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    rows = replace_property_menu_rows(db, prop, body.rows)
    return {"rows": rows, "propertyId": prop.external_id, "propertyName": prop.name}


@router.post("/properties/{property_id}/food-menu/menu-categories")
def property_food_menu_menu_category_create(
    property_id: str,
    body: FoodMenuMenuCategoryBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        rows = create_menu_menu_category(db, prop, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"rows": rows, "propertyId": prop.external_id, "propertyName": prop.name}


@router.post("/properties/{property_id}/food-menu/categories")
def property_food_menu_category_create(
    property_id: str,
    body: FoodMenuCategoryBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        rows = create_menu_category(db, prop, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"rows": rows, "propertyId": prop.external_id, "propertyName": prop.name}


@router.post("/properties/{property_id}/food-menu/entries")
def property_food_menu_entry_create(
    property_id: str,
    body: FoodMenuEntryBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    rows = create_menu_entry(db, prop, body.model_dump())
    return {"rows": rows, "propertyId": prop.external_id, "propertyName": prop.name}


@router.get("/food-guest/menu")
def food_guest_menu(
    food: FoodGuestContext = Depends(require_food_guest_auth),
    db: Session = Depends(get_db),
) -> dict:
    try:
        org_id = uuid.UUID(food.organization_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid session") from exc
    prop = ops.resolve_property_for_org(db, org_id, food.property_external_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    all_rows = get_property_menu_rows(db, prop)
    rows = guest_visible_menu_rows(all_rows, prop.external_id)
    return {"rows": rows, "propertyId": prop.external_id, "propertyName": prop.name}


@router.post("/food-qr-tokens")
def food_qr_token_ensure(
    body: FoodQrTokenBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    try:
        return ensure_food_qr_token(
            db,
            _org_id(auth),
            body.propertyId,
            room_id=body.roomId,
            label=body.label,
            rotate=bool(body.rotate),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@public_router.post("/razorpay/webhook")
async def razorpay_webhook(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    verify_razorpay_webhook_signature(settings, body, signature)
    try:
        event = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON") from exc
    if isinstance(event, dict):
        handle_razorpay_webhook_event(db, event, settings=settings)
    return {"status": "ok"}


@public_router.post("/food-sessions")
def food_session_from_qr(
    body: FoodQrSessionBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return create_food_session_from_qr(db, settings, body.qrToken)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/food-guest/session")
def food_guest_session(
    food: FoodGuestContext = Depends(require_food_guest_auth),
    db: Session = Depends(get_db),
) -> dict:
    return food_guest_session_info_enriched(db, food)


@router.get("/food-guest/orders")
def food_guest_orders(
    food: FoodGuestContext = Depends(require_food_guest_auth),
    db: Session = Depends(get_db),
) -> dict:
    return {"orders": list_food_orders_for_session(db, food)}


@router.get("/food-guest/orders/track")
def food_guest_order_track(
    food: FoodGuestContext = Depends(require_food_guest_auth),
    db: Session = Depends(get_db),
    orderId: Optional[str] = Query(None, min_length=1),
) -> dict:
    try:
        return get_food_guest_order_track(db, food, orderId)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/food-guest/orders")
def food_guest_order_place(
    body: FoodGuestOrderBody,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        items = [line.model_dump() for line in body.items]
        guest_meta: dict[str, Any] = {
            "pickupOffsetMinutes": int(body.pickupOffsetMinutes or 0),
        }
        if body.paymentMethod:
            guest_meta["paymentMethod"] = body.paymentMethod
        return place_food_guest_order(
            db,
            food,
            items,
            body.note or "",
            settings=settings,
            guest_meta=guest_meta,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/food-guest/room-queries")
def food_guest_room_query(
    body: FoodGuestRoomQueryBody,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return submit_food_guest_room_query(db, food, body.message)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/food-guest/payments/gateways/active")
def food_guest_active_gateways(
    food: FoodGuestContext = Depends(require_food_guest_auth),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> list:
    from app.domains.payments.services import guest_food_payments as gfp

    return gfp.list_food_guest_active_gateways(db, settings, food)


@router.post("/food-guest/payments/initiate")
def food_guest_payment_initiate(
    body: FoodGuestPaymentInitiateBody,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict:
    from app.domains.payments.services import guest_food_payments as gfp

    items = [line.model_dump() for line in body.items]
    return gfp.initiate_food_guest_checkout(
        db,
        settings,
        food,
        items=items,
        gateway_name=body.gateway_name,
        payment_method=body.payment_method,
        idempotency_key=body.idempotency_key,
        redirect_url=body.redirect_url,
    )


@router.get("/food-guest/payments/{transaction_id}/status")
def food_guest_payment_status(
    transaction_id: uuid.UUID,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    db: Session = Depends(get_db),
) -> dict:
    from app.domains.payments.services import guest_food_payments as gfp

    return gfp.food_guest_payment_status(db, food, transaction_id)


@router.post("/food-guest/payments/{transaction_id}/confirm")
def food_guest_payment_confirm(
    transaction_id: uuid.UUID,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict:
    from app.domains.payments.services import guest_food_payments as gfp

    return gfp.confirm_food_guest_checkout(db, settings, food, transaction_id=transaction_id)


@router.post("/food-guest/payments/{transaction_id}/verify")
def food_guest_payment_verify(
    transaction_id: uuid.UUID,
    body: FoodGuestPaymentVerifyBody,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict:
    from app.domains.payments.services import guest_food_payments as gfp

    return gfp.verify_food_guest_checkout(
        db,
        settings,
        food,
        transaction_id=transaction_id,
        gateway_order_id=body.gateway_order_id,
        gateway_payment_id=body.gateway_payment_id,
        gateway_signature=body.gateway_signature,
    )


@router.post("/food-guest/razorpay/create-order")
def food_guest_razorpay_create_order(
    body: FoodRazorpayCreateOrderBody,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict:
    from app.domains.payments.services import guest_food_payments as gfp

    items = [line.model_dump() for line in body.items]
    return gfp.initiate_food_guest_checkout(db, settings, food, items=items, gateway_name="razorpay")


@router.post("/food-guest/razorpay/verify-payment")
def food_guest_razorpay_verify_payment(
    body: FoodRazorpayVerifyBody,
    food: FoodGuestContext = Depends(require_food_guest_auth),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict:
    from sqlalchemy import select

    from app.db.models.payments import PaymentTransaction
    from app.domains.payments.services import guest_food_payments as gfp

    if body.transaction_id:
        return gfp.verify_food_guest_checkout(
            db,
            settings,
            food,
            transaction_id=uuid.UUID(body.transaction_id),
            gateway_order_id=body.razorpay_order_id,
            gateway_payment_id=body.razorpay_payment_id,
            gateway_signature=body.razorpay_signature,
        )
    txn = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.gateway_order_id == body.razorpay_order_id.strip(),
            PaymentTransaction.order_id == food.session_id,
        )
    )
    if txn:
        return gfp.verify_food_guest_checkout(
            db,
            settings,
            food,
            transaction_id=txn.id,
            gateway_order_id=body.razorpay_order_id,
            gateway_payment_id=body.razorpay_payment_id,
            gateway_signature=body.razorpay_signature,
        )
    result = verify_food_razorpay_payment(
        settings,
        razorpay_order_id=body.razorpay_order_id,
        razorpay_payment_id=body.razorpay_payment_id,
        razorpay_signature=body.razorpay_signature,
    )
    mark_food_session_payment_verified(db, food.session_id, body.razorpay_payment_id)
    return result


@router.get("/properties/{property_id}/food-orders/reports")
def food_order_reports(
    property_id: str,
    status: Optional[str] = Query(None, description="placed | preparing | served | cancelled"),
    source: Optional[str] = Query(None, description="pos | guest"),
    date_from: Optional[str] = Query(None, alias="dateFrom", description="ISO date YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, alias="dateTo", description="ISO date YYYY-MM-DD"),
    include_demo: bool = Query(False, alias="includeDemo"),
    scope: Optional[str] = Query(None, description="all | past | active"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    from datetime import datetime, time, timezone

    prop = _property_or_404(db, auth, property_id)
    if not prop.food_service_enabled:
        raise HTTPException(status_code=400, detail="Food service is not enabled for this property")
    def _parse_filter_day(raw: Optional[str], *, end_of_day: bool) -> Optional[datetime]:
        if not raw or not raw.strip():
            return None
        try:
            d = datetime.strptime(raw.strip()[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
        t = time.max if end_of_day else time.min
        return datetime.combine(d, t, tzinfo=timezone.utc)

    parsed_from = _parse_filter_day(date_from, end_of_day=False)
    parsed_to = _parse_filter_day(date_to, end_of_day=True)

    org_id = str(_org_id(auth))
    payload = list_food_order_reports(
        db,
        org_id,
        prop.external_id,
        status=status,
        source=source,
        date_from=parsed_from,
        date_to=parsed_to,
        include_demo=include_demo,
        scope=scope,
    )
    payload["propertyId"] = prop.external_id
    payload["propertyName"] = prop.name
    return payload


@router.get("/properties/{property_id}/food-orders/kitchen")
def kitchen_food_orders(
    property_id: str,
    include_legacy: bool = Query(False, description="Include old guest QR test orders (pre-POS)"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    if not prop.food_service_enabled:
        raise HTTPException(status_code=400, detail="Food service is not enabled for this property")
    return {
        "orders": list_kitchen_food_orders(db, prop.id, include_legacy=include_legacy),
        "propertyId": prop.external_id,
        "propertyName": prop.name,
    }


@router.post("/properties/{property_id}/food-orders/pos")
def pos_food_order_place(
    property_id: str,
    body: FoodPosOrderBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    if not prop.food_service_enabled:
        raise HTTPException(status_code=400, detail="Food service is not enabled for this property")
    try:
        items = [line.model_dump() for line in body.items]
        placed_by = getattr(auth, "email", None) or getattr(auth, "user_id", None)
        return place_food_pos_order(
            db,
            str(_org_id(auth)),
            prop.external_id,
            items=items,
            note=body.note or "",
            sale_name=body.saleName,
            room_number=body.roomNumber,
            placed_by=str(placed_by) if placed_by else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/properties/{property_id}/food-orders/{order_id}/status")
def kitchen_food_order_status(
    property_id: str,
    order_id: str,
    body: FoodOrderStatusBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return update_food_order_status(
            db,
            order_id,
            str(_org_id(auth)),
            prop.external_id,
            body.status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 400, detail=str(exc)) from exc


@router.get("/properties")
def properties_list(db: Session = Depends(get_db), auth: AuthContext = Depends(require_hotel_auth)) -> dict:
    props = ops.list_hotel_properties(db, _org_id(auth))
    if auth.principal == "hotel_employee" and auth.hotel_property_id:
        branch = auth.hotel_property_id
        props = [p for p in props if p.get("id") == branch or p.get("externalId") == branch]
    return {"properties": props}




@router.post("/properties")
def properties_create(
    body: PropertyBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    try:
        return ops.create_hotel_property(db, _org_id(auth), body.model_dump())
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.patch("/properties/{property_id}")
def property_patch(
    property_id: str,
    body: PropertyPatchBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        return ops.update_hotel_property_settings(db, prop, body.model_dump(exclude_unset=True))
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.get("/properties/{property_id}/pms/water-tankers")
def pms_water_tankers_list(
    property_id: str,
    date: Optional[str] = Query(None, description="ISO date YYYY-MM-DD; single-day shortcut"),
    date_from: Optional[str] = Query(None, description="Range start YYYY-MM-DD (use date_to as well)"),
    date_to: Optional[str] = Query(None, description="Range end YYYY-MM-DD"),
    recent_days: int = Query(30, ge=1, le=90, description="Used when date/range omitted"),
    search: Optional[str] = Query(None, description="Vendor or vehicle number substring"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    range_start: Optional[date_type] = None
    range_end: Optional[date_type] = None
    if date_from:
        try:
            range_start = date_type.fromisoformat(date_from[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_from") from exc
    if date_to:
        try:
            range_end = date_type.fromisoformat(date_to[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_to") from exc
    try:
        if range_start is not None and range_end is not None:
            return list_water_tankers(db, prop, date_from=range_start, date_to=range_end, search=search)
        if date:
            day = date_type.fromisoformat(date[:10])
            return list_water_tankers(db, prop, day=day, search=search)
        return list_water_tankers(db, prop, day=None, recent_days=recent_days, search=search)
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date") from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/pms/water-tankers", status_code=201)
def pms_water_tankers_create(
    property_id: str,
    body: PmsWaterTankerCreateBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    payload = body.model_dump()
    if payload["after_pct"] <= payload["before_pct"]:
        raise HTTPException(status_code=422, detail="after_pct must be greater than before_pct")
    try:
        return create_water_tanker(db, prop, payload)
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.get("/properties/{property_id}/pms/inventory/items")
def pms_inventory_items_list(
    property_id: str,
    section: Optional[str] = Query(None, description="LINEN or STORE"),
    search: Optional[str] = Query(None),
    category: Optional[str] = Query(None, description="Category name or omit/ALL for all"),
    activity_from: Optional[str] = Query(None, description="Activity range start YYYY-MM-DD"),
    activity_to: Optional[str] = Query(None, description="Activity range end YYYY-MM-DD"),
    date_from: Optional[str] = Query(None, description="Alias for activity_from (ops period bar)"),
    date_to: Optional[str] = Query(None, description="Alias for activity_to (ops period bar)"),
    include_activity: bool = Query(False),
    activity_limit: int = Query(150, ge=1, le=500),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    act_start: Optional[date_type] = None
    act_end: Optional[date_type] = None
    range_from = activity_from or date_from
    range_to = activity_to or date_to
    if range_from:
        try:
            act_start = date_type.fromisoformat(range_from[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid from date") from exc
    if range_to:
        try:
            act_end = date_type.fromisoformat(range_to[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid to date") from exc
    try:
        return list_inventory_items(
            db,
            prop,
            section=section,
            search=search,
            category=category,
            activity_from=act_start,
            activity_to=act_end,
            include_activity=include_activity,
            activity_limit=activity_limit,
        )
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/pms/inventory/items", status_code=201)
def pms_inventory_items_create(
    property_id: str,
    body: PmsInventoryItemCreateBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        return create_inventory_item(db, prop, body.model_dump())
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.get("/properties/{property_id}/pms/inventory/items/{item_id}")
def pms_inventory_item_get(
    property_id: str,
    item_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return get_inventory_item(db, prop, item_id)
    except HotelValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/properties/{property_id}/pms/inventory/items/{item_id}")
def pms_inventory_item_patch(
    property_id: str,
    item_id: str,
    body: PmsInventoryItemPatchBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    payload = body.model_dump(exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=422, detail="No fields to update")
    try:
        return update_inventory_item(db, prop, item_id, payload)
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.delete("/properties/{property_id}/pms/inventory/items/{item_id}")
def pms_inventory_item_delete(
    property_id: str,
    item_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        return delete_inventory_item(db, prop, item_id)
    except HotelValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/pms/inventory/items/{item_id}/move")
def pms_inventory_item_move(
    property_id: str,
    item_id: str,
    body: PmsInventoryMoveBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        return move_inventory_item(db, prop, item_id, body.model_dump())
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.get("/properties/{property_id}/pms/inventory/alerts")
def pms_inventory_alerts(
    property_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    return list_inventory_alerts(db, prop)


@router.get("/properties/{property_id}/pms/expenditure/summary")
def pms_expenditure_summary(
    property_id: str,
    date_from: Optional[str] = Query(None, description="Range start YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="Range end YYYY-MM-DD"),
    legacy_from: Optional[str] = Query(None, alias="from"),
    legacy_to: Optional[str] = Query(None, alias="to"),
    item: Optional[list[str]] = Query(None, description="Repeat for multiple exact ledger item labels"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    today = date_type.today()
    start = today.replace(day=1)
    end = today
    range_from = date_from or legacy_from
    range_to = date_to or legacy_to
    if range_from:
        try:
            start = date_type.fromisoformat(range_from[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid from date") from exc
    if range_to:
        try:
            end = date_type.fromisoformat(range_to[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid to date") from exc
    try:
        return expenditure_summary(db, prop, date_from=start, date_to=end, items=item)
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/pms/expenditure/entries")
def pms_create_expenditure_entry(
    property_id: str,
    body: dict,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return create_manual_expenditure(db, prop, body)
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.delete("/properties/{property_id}/pms/expenditure/entries/{entry_id}")
def pms_delete_expenditure_entry(
    property_id: str,
    entry_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return delete_manual_expenditure(db, prop, entry_id)
    except HotelValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.get("/properties/{property_id}/snapshot")
def property_snapshot(
    property_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    return ops.get_hotel_operations_snapshot(db, prop)


@router.get("/properties/{property_id}/activity-log")
def property_activity_log(
    property_id: str,
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    return {"entries": list_hotel_activity_logs(db, prop, limit=limit)}


@router.get("/properties/{property_id}/screens/{screen_id}")
def property_screen(
    property_id: str,
    screen_id: str,
    date_from: Optional[str] = Query(None, alias="date_from", description="ISO date (YYYY-MM-DD) range start"),
    date_to: Optional[str] = Query(None, alias="date_to", description="ISO date (YYYY-MM-DD) range end"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return get_hotel_screen_payload(db, prop, screen_id, date_from=date_from, date_to=date_to)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/properties/{property_id}/bootstrap-demo")
def property_bootstrap(
    property_id: str,
    force: bool = Query(False, description="Replace existing demo rooms/bookings for this property"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    if settings.is_production:
        raise HTTPException(status_code=403, detail="Demo bootstrap is disabled in production")
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    return ops.bootstrap_hotel_property_demo(db, prop, force=force)




@router.post("/properties/{property_id}/categories")
def category_create(
    property_id: str,
    body: CategoryBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        return ops.create_hotel_room_category(db, prop, body.model_dump())
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")




@router.post("/properties/{property_id}/rooms")
def room_create(
    property_id: str,
    body: RoomBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        row = ops.create_hotel_room(db, prop, body.model_dump())
    except Exception as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="room.create",
        summary=summary_for_room_create(row),
        entity_type="room",
        entity_id=str(row.get("id") or ""),
    )
    return row


@router.patch("/properties/{property_id}/rooms/{room_id}")
def room_patch(
    property_id: str,
    room_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        row = ops.update_hotel_room(db, prop, room_id, body)
    except Exception as exc:
        _handle(exc)
        raise
    if not row:
        raise HTTPException(status_code=404, detail="Room not found")
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="room.update",
        summary=summary_for_room_patch(body, row),
        entity_type="room",
        entity_id=room_id,
        details={k: body[k] for k in body if k in ("basePrice", "status", "pricingRules", "number")},
    )
    return row


@router.delete("/properties/{property_id}/rooms/{room_id}")
def room_delete(
    property_id: str,
    room_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        ok = ops.delete_hotel_room(db, prop, room_id)
    except Exception as exc:
        _handle(exc)
        raise
    if not ok:
        raise HTTPException(status_code=404, detail="Room not found")
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="room.delete",
        summary=f"Removed room {room_id}",
        entity_type="room",
        entity_id=room_id,
    )
    return {"ok": True}


@router.put("/properties/{property_id}/guests")
def guest_upsert(
    property_id: str,
    body: GuestUpsertBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        guest = ops.upsert_hotel_guest(db, prop, body.model_dump(exclude_none=False))
    except Exception as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="guest.upsert",
        summary=summary_for_guest_upsert(guest),
        entity_type="guest",
        entity_id=str(guest.get("id") or ""),
    )
    return guest


@router.get("/properties/{property_id}/guests/{guest_id}/id-proof-view")
def guest_id_proof_view(
    property_id: str,
    guest_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return ops.get_guest_id_proof_view(db, prop, guest_id)
    except Exception as exc:
        _handle(exc)
        raise


@router.get("/properties/{property_id}/guests/{guest_id}/id-proof-download")
def guest_id_proof_download(
    property_id: str,
    guest_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> Response:
    prop = _property_or_404(db, auth, property_id)
    try:
        payload, mime, file_name = ops.get_guest_id_proof_download(db, prop, guest_id)
    except Exception as exc:
        _handle(exc)
        raise
    return Response(
        content=payload,
        media_type=mime or "application/octet-stream",
        headers={"Content-Disposition": content_disposition_attachment(file_name)},
    )


@router.post("/properties/{property_id}/guests/id-proof-document")
async def guest_id_proof_binary_upload(
    property_id: str,
    file: UploadFile = File(...),
    guestId: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    """Upload ID / Aadhaar image as multipart binary (not base64 JSON)."""
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    payload = await file.read()
    try:
        return store_id_proof_binary_upload(
            property_external_id=prop.external_id,
            guest_external_id=(guestId or "").strip() or None,
            file_name=file.filename or "id-document",
            content_type=file.content_type or "application/octet-stream",
            payload=payload,
        )
    except Exception as exc:
        _handle(exc)
        raise


@router.post("/properties/{property_id}/guests/id-proof-documents")
async def guest_id_proof_batch_upload(
    property_id: str,
    slots: str = Form(...),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    """Upload multiple ID documents in one multipart request (primary + companions)."""
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        slot_list = json.loads(slots)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid slots JSON") from exc
    if not isinstance(slot_list, list) or len(slot_list) != len(files):
        raise HTTPException(status_code=400, detail="One slots entry required per file")
    items: list[dict[str, Any]] = []
    for slot, upload in zip(slot_list, files):
        if not isinstance(slot, dict):
            raise HTTPException(status_code=400, detail="Each slot must be an object")
        payload = await upload.read()
        items.append(
            {
                "guestId": slot.get("guestId"),
                "fileName": upload.filename or "id-document",
                "contentType": upload.content_type or "application/octet-stream",
                "payload": payload,
            }
        )
    try:
        documents = store_id_proof_batch_binary_upload(
            property_external_id=prop.external_id,
            items=items,
        )
    except Exception as exc:
        _handle(exc)
        raise
    return {"documents": documents}


@router.get("/properties/{property_id}/room-availability")
def room_availability(
    property_id: str,
    checkIn: str,
    checkOut: str,
    categoryId: Optional[str] = None,
    floor: Optional[int] = None,
    q: Optional[str] = None,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return res_svc.list_room_availability(
            db,
            prop,
            checkIn,
            checkOut,
            category_id=categoryId,
            floor=floor,
            q=q,
        )
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/reservations/advance-quote")
def reservation_advance_quote(
    property_id: str,
    body: MultiReservationBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return res_svc.quote_reservation_pricing(db, prop, body.model_dump())
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/reservations")
def reservation_create(
    property_id: str,
    body: MultiReservationBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        result = res_svc.create_hotel_reservation(db, prop, body.model_dump(), settings=settings)
    except Exception as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc
    res_id = str(result.get("id") or result.get("reservationId") or "")
    guest = result.get("guestName") or (body.model_dump().get("guest") or {}).get("fullName") or "Guest"
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="reservation.create",
        summary=f"Reservation for {guest}" + (f" ({res_id})" if res_id else ""),
        entity_type="reservation",
        entity_id=res_id or None,
    )
    return result


@router.get("/properties/{property_id}/reservations/{reservation_id}")
def reservation_get(
    property_id: str,
    reservation_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    row = res_svc.get_hotel_reservation(db, prop, reservation_id)
    if not row:
        raise HTTPException(status_code=404, detail="Reservation not found")
    return row


@router.post("/properties/{property_id}/reservations/{reservation_id}/cancel-rooms/quote")
def reservation_cancel_rooms_quote(
    property_id: str,
    reservation_id: str,
    body: ReservationCancelRoomsBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    try:
        return res_svc.quote_cancel_reservation_rooms(db, prop, reservation_id, body.bookingIds)
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


@router.post("/properties/{property_id}/reservations/{reservation_id}/cancel-rooms")
def reservation_cancel_rooms(
    property_id: str,
    reservation_id: str,
    body: ReservationCancelRoomsBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        return res_svc.cancel_reservation_rooms(db, prop, reservation_id, body.model_dump())
    except Exception as exc:
        _handle(exc)
    raise AssertionError("unreachable")


def _background_notify_check_in(property_db_id: uuid.UUID, booking_external_id: str) -> None:
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        prop = db.get(HotelProperty, property_db_id)
        if not prop:
            return
        settings = get_settings()
        notify_booking_stay_event(db, settings, prop, booking_external_id, "check_in")
    except Exception:
        logger.exception("background owner check-in WhatsApp notify failed")
    finally:
        db.close()


@router.post("/properties/{property_id}/reception/check-in")
async def reception_check_in_complete(
    property_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    payload: str = Form(...),
    fileSlots: str = Form(default="[]"),
    files: list[UploadFile] = File(default=[]),
) -> dict:
    """One request: optional ID files (multipart) + guest, booking, and check-in."""
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        body = ReceptionCheckInCompleteBody.model_validate(json.loads(payload))
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid reception check-in payload") from exc
    try:
        slot_list = json.loads(fileSlots)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid fileSlots JSON") from exc
    if not isinstance(slot_list, list):
        raise HTTPException(status_code=400, detail="fileSlots must be a JSON array")
    if len(slot_list) != len(files):
        raise HTTPException(status_code=400, detail="One fileSlots entry required per uploaded file")

    multipart_uploads: list[dict[str, Any]] = []
    for slot, upload in zip(slot_list, files):
        if not isinstance(slot, dict):
            raise HTTPException(status_code=400, detail="Each file slot must be an object")
        raw = await upload.read()
        multipart_uploads.append(
            {
                "role": slot.get("role"),
                "memberIndex": slot.get("memberIndex"),
                "fileName": upload.filename or "id-document",
                "contentType": upload.content_type or "application/octet-stream",
                "payload": raw,
            }
        )

    try:
        result = ops.complete_reception_check_in(
            db,
            prop,
            body.model_dump(),
            multipart_id_uploads=multipart_uploads or None,
        )
    except Exception as exc:
        _handle(exc)
        raise
    booking_external_id = str(result["booking"]["id"])
    booking = result.get("booking") or {}
    guest_name = (result.get("guest") or {}).get("fullName") or booking.get("guestName") or "Guest"
    room_ref = booking.get("roomNumber") or booking.get("roomId") or "—"
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="reception.check_in",
        summary=f"Checked in {guest_name} · room {room_ref}",
        entity_type="booking",
        entity_id=booking_external_id,
    )
    background_tasks.add_task(_background_notify_check_in, prop.id, booking_external_id)
    return {**result, "ownerWhatsapp": {"queued": True}}


@router.post("/properties/{property_id}/bookings")
def booking_create(
    property_id: str,
    body: BookingBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        booking = ops.create_hotel_booking(db, prop, body.model_dump())
    except Exception as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="booking.create",
        summary=summary_for_booking_create(booking),
        entity_type="booking",
        entity_id=str(booking.get("id") or ""),
    )
    return booking


@router.patch("/properties/{property_id}/bookings/{booking_id}")
def booking_patch(
    property_id: str,
    booking_id: str,
    body: BookingPatchBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    patch_body = body.model_dump(exclude_unset=True)
    try:
        booking = ops.patch_hotel_booking(db, prop, booking_id, patch_body)
    except Exception as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="booking.update",
        summary=summary_for_booking_patch(patch_body, booking),
        entity_type="booking",
        entity_id=booking_id,
        details=patch_body,
    )
    return booking


@router.post("/properties/{property_id}/bookings/{booking_id}/check-in")
def booking_check_in(
    property_id: str,
    booking_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        ok = ops.check_in_hotel_booking(db, prop, booking_id)
    except Exception as exc:
        _handle(exc)
        raise
    if not ok:
        raise HTTPException(status_code=404, detail="Booking not found")
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="booking.check_in",
        summary=f"Checked in booking {booking_id}",
        entity_type="booking",
        entity_id=booking_id,
    )
    owner_whatsapp = notify_booking_stay_event(db, settings, prop, booking_id, "check_in")
    return {"ok": True, "ownerWhatsapp": owner_whatsapp}


@router.post("/properties/{property_id}/bookings/{booking_id}/extend")
def booking_extend(
    property_id: str,
    booking_id: str,
    body: BookingExtendBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    previous_out = None
    try:
        existing = ops._resolve_booking(db, prop.id, booking_id)
        if existing:
            previous_out = existing.check_out
        booking_dto = ops.extend_hotel_booking(db, prop, booking_id, extra_nights=body.extraNights)
    except Exception as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc
    owner_whatsapp = notify_booking_stay_event(
        db,
        settings,
        prop,
        booking_id,
        "stay_extended",
        previous_check_out=previous_out,
    )
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="booking.extend",
        summary=f"Extended stay for booking {booking_id} (+{body.extraNights} night(s))",
        entity_type="booking",
        entity_id=booking_id,
        details={"extraNights": body.extraNights},
    )
    return {"booking": booking_dto, "ownerWhatsapp": owner_whatsapp}


@router.post("/properties/{property_id}/bookings/{booking_id}/check-out")
def booking_check_out(
    property_id: str,
    booking_id: str,
    photos: Optional[list[UploadFile]] = File(None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    if photos and len(photos) > 5:
        raise HTTPException(status_code=422, detail="Upload up to 5 room photos.")

    photo_data = []
    max_photo_bytes = 5 * 1024 * 1024
    for photo in photos or []:
        content = photo.file.read(max_photo_bytes + 1)
        if len(content) > max_photo_bytes:
            raise HTTPException(status_code=413, detail="Each room photo must be 5 MB or smaller.")
        content_type = _checkout_photo_content_type(content)
        if content_type is None:
            raise HTTPException(status_code=422, detail="Room photos must be JPEG, PNG or WebP images.")
        photo_data.append((content_type, content))

    try:
        ok = ops.check_out_hotel_booking(db, prop, booking_id, photos=photo_data)
    except Exception as exc:
        _handle(exc)
        raise
    if not ok:
        raise HTTPException(status_code=404, detail="Booking not found")
    guest_bill_whatsapp = _send_checkout_bill(db, settings, prop, booking_id)
    owner_whatsapp = notify_booking_stay_event(db, settings, prop, booking_id, "check_out")
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="booking.check_out",
        summary=f"Checked out booking {booking_id}",
        entity_type="booking",
        entity_id=booking_id,
    )
    return {"ok": True, "guestBillWhatsapp": guest_bill_whatsapp, "ownerWhatsapp": owner_whatsapp}


def _send_checkout_bill(db: Session, settings: Settings, prop: HotelProperty, booking_id: str) -> dict:
    try:
        booking = ops._resolve_booking(db, prop.id, booking_id)
        if not booking:
            return {"sent": False, "reason": "send_failed"}
        bill = booking_bill(db, prop, booking)
        return send_booking_bill_whatsapp(settings, prop.external_id, bill)
    except HotelValidationError:
        return {"sent": False, "reason": "invalid_phone"}
    except Exception as exc:
        # Checkout has already committed. Clear a failed read transaction before the owner alert.
        db.rollback()
        logging.getLogger(__name__).warning("Checkout bill WhatsApp failed for booking %s (%s)", booking_id, type(exc).__name__)
        return {"sent": False, "reason": "send_failed"}


def _checkout_photo_content_type(content: bytes) -> str | None:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def _stay_bill(db: Session, auth: AuthContext, property_id: str, booking_id: str) -> tuple[str, dict]:
    prop = _property_or_404(db, auth, property_id)
    booking = ops._resolve_booking(db, prop.id, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    try:
        return prop.external_id, booking_bill(db, prop, booking)
    except (HotelNotFoundError, HotelValidationError) as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc


@router.get("/properties/{property_id}/bookings/{booking_id}/bill")
def booking_bill_preview(
    property_id: str,
    booking_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    return _stay_bill(db, auth, property_id, booking_id)[1]


@router.get("/properties/{property_id}/bookings/{booking_id}/bill/image")
def booking_bill_image_download(
    property_id: str,
    booking_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> Response:
    _, bill = _stay_bill(db, auth, property_id, booking_id)
    return Response(
        render_booking_bill_image(bill),
        media_type="image/png",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": content_disposition_attachment(f"stay-bill-{bill['bookingId']}.png"),
        },
    )


@router.post("/properties/{property_id}/bookings/{booking_id}/bill/whatsapp")
def booking_bill_send_whatsapp(
    property_id: str,
    booking_id: str,
    body: Optional[BookingBillWhatsAppBody] = None,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    forbid_viewer_mutations(auth)
    branch, bill = _stay_bill(db, auth, property_id, booking_id)
    try:
        return send_booking_bill_whatsapp(settings, branch, bill, to=body.to if body else None)
    except (HotelValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/properties/{property_id}/bookings/{booking_id}/checkout-photos")
def checkout_photo_list(
    property_id: str,
    booking_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    prop = _property_or_404(db, auth, property_id)
    booking = ops._resolve_booking(db, prop.id, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return {"positions": ops.list_checkout_photo_positions(db, booking.id)}


@router.get("/properties/{property_id}/bookings/{booking_id}/checkout-photos/{position}")
def checkout_photo_download(
    property_id: str,
    booking_id: str,
    position: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> Response:
    prop = _property_or_404(db, auth, property_id)
    booking = ops._resolve_booking(db, prop.id, booking_id)
    photo = ops.get_checkout_photo(db, booking.id, position) if booking else None
    if not photo:
        raise HTTPException(status_code=404, detail="Room photo not found")
    extension = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[photo.content_type]
    return Response(
        content=photo.content,
        media_type=photo.content_type,
        headers={
            "Content-Disposition": content_disposition_attachment(f"room-photo-{position}.{extension}"),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/properties/{property_id}/bookings/{booking_id}/cancel")
def booking_cancel(
    property_id: str,
    booking_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    try:
        ok = ops.cancel_hotel_booking(db, prop, booking_id)
    except Exception as exc:
        _handle(exc)
        raise
    if not ok:
        raise HTTPException(status_code=404, detail="Booking not found")
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="booking.cancel",
        summary=f"Cancelled booking {booking_id}",
        entity_type="booking",
        entity_id=booking_id,
    )
    return {"ok": True}


@router.post("/properties/{property_id}/payments")
def payment_create(
    property_id: str,
    body: PaymentBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    payload = body.model_dump()
    try:
        payment = ops.create_hotel_payment(db, prop, payload)
    except Exception as exc:
        _handle(exc)
        raise AssertionError("unreachable") from exc
    amt = payload.get("amount")
    write_hotel_activity(
        db,
        auth=auth,
        property_row=prop,
        action="payment.create",
        summary=f"Recorded payment{f' ₹{amt}' if amt is not None else ''} for booking {payload.get('bookingId') or '—'}",
        entity_type="payment",
        entity_id=str(payment.get("id") or ""),
    )
    return payment


@router.post("/properties/{property_id}/razorpay/create-order")
def hotel_razorpay_create_order(
    property_id: str,
    body: HotelRazorpayCreateOrderBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    from app.domains.payments.schemas.gateway_schemas import PaymentInitiateIn
    from app.domains.payments.services import payment_service as pay_svc

    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    org_id = uuid.UUID(str(auth.organization_id))
    if not body.bookingId:
        if body.amountInr is None:
            raise HTTPException(status_code=400, detail="bookingId or amountInr is required")
        amount_paise = int(round(float(body.amountInr) * 100))
        receipt = (body.receipt or f"chk_{property_id}")[:40]
        return create_food_razorpay_order(
            settings,
            amount=amount_paise,
            currency="INR",
            receipt=receipt,
        )
    pay_body = PaymentInitiateIn(
        order_id=body.bookingId,
        order_type="hotel_booking",
        property_id=property_id,
        gateway_name=body.gateway_name or "razorpay",
        idempotency_key=body.idempotency_key,
    )
    out = pay_svc.initiate_payment(db, settings, organization_id=org_id, property_row=prop, body=pay_body)
    checkout = out.checkout or {}
    if checkout.get("provider") == "razorpay":
        return {
            "order_id": checkout.get("order_id"),
            "amount": checkout.get("amount"),
            "currency": checkout.get("currency"),
            "key_id": checkout.get("key_id"),
            "transaction_id": str(out.transaction_id),
        }
    return {
        "transaction_id": str(out.transaction_id),
        "gateway_name": out.gateway_name,
        "checkout": checkout,
    }


@router.post("/properties/{property_id}/razorpay/verify-payment")
def hotel_razorpay_verify_payment(
    property_id: str,
    body: HotelRazorpayVerifyBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> dict:
    from app.domains.payments.schemas.gateway_schemas import PaymentVerifyIn
    from app.domains.payments.services import payment_service as pay_svc

    forbid_viewer_mutations(auth)
    _property_or_404(db, auth, property_id)
    org_id = uuid.UUID(str(auth.organization_id))
    if body.transaction_id:
        txn = pay_svc.get_transaction_for_org(db, uuid.UUID(body.transaction_id), org_id)
    else:
        from sqlalchemy import select

        from app.db.models.payments import PaymentTransaction

        txn = db.scalar(
            select(PaymentTransaction).where(
                PaymentTransaction.organization_id == org_id,
                PaymentTransaction.gateway_order_id == body.razorpay_order_id.strip(),
            )
        )
        if not txn:
            return verify_food_razorpay_payment(
                settings,
                razorpay_order_id=body.razorpay_order_id,
                razorpay_payment_id=body.razorpay_payment_id,
                razorpay_signature=body.razorpay_signature,
            )
    status = pay_svc.verify_payment(
        db,
        settings,
        txn,
        PaymentVerifyIn(
            gateway_order_id=body.razorpay_order_id,
            gateway_payment_id=body.razorpay_payment_id,
            gateway_signature=body.razorpay_signature,
        ),
    )
    return {
        "verified": status.payment_status == "SUCCESS",
        "razorpay_order_id": body.razorpay_order_id,
        "razorpay_payment_id": body.razorpay_payment_id,
    }




@router.post("/properties/{property_id}/rooms/{room_id}/housekeeping/start")
def hk_start(
    property_id: str,
    room_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    ok = ops.start_hotel_room_cleaning(db, prop, room_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Room not found")
    return {"ok": True}


@router.post("/properties/{property_id}/rooms/{room_id}/housekeeping/complete")
def hk_complete(
    property_id: str,
    room_id: str,
    body: HousekeepingCompleteBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    ok = ops.complete_hotel_room_cleaning(db, prop, room_id, body.checklistSkipped)
    if not ok:
        raise HTTPException(status_code=404, detail="Room not found")
    return {"ok": True}




@router.post("/properties/{property_id}/rooms/{room_id}/maintenance")
def maintenance(
    property_id: str,
    room_id: str,
    body: MaintenanceBody,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    ok = ops.report_hotel_room_maintenance(db, prop, room_id, body.note)
    if not ok:
        raise HTTPException(status_code=404, detail="Room not found")
    return {"ok": True}


@router.post("/properties/{property_id}/notifications/{notification_id}/read")
def notification_read(
    property_id: str,
    notification_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> dict:
    forbid_viewer_mutations(auth)
    prop = _property_or_404(db, auth, property_id)
    ok = ops.mark_hotel_notification_read(db, prop, notification_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"ok": True}

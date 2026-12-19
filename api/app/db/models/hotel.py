"""SQLAlchemy models for Drizzle `hotel_*` tables (existing `platform` DB)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

HotelRoomStatusEnum = ENUM(
    "available",
    "occupied",
    "reserved",
    "dirty",
    "cleaning",
    "inspection",
    "maintenance",
    name="hotel_room_status",
    create_type=False,
)
HotelBookingStatusEnum = ENUM(
    "pending",
    "confirmed",
    "checked_in",
    "checked_out",
    "cancelled",
    name="hotel_booking_status",
    create_type=False,
)
HotelPaymentMethodEnum = ENUM("cash", "card", "upi", name="hotel_payment_method", create_type=False)
HotelHousekeepingStatusEnum = ENUM(
    "pending",
    "in_progress",
    "completed",
    "inspection",
    name="hotel_housekeeping_status",
    create_type=False,
)


class HotelProperty(Base):
    __tablename__ = "hotel_properties"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[Optional[str]] = mapped_column(String(80))
    address: Mapped[Optional[str]] = mapped_column(Text)
    food_service_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelPropertyOwnerNotify(Base):
    __tablename__ = "hotel_property_owner_notify"

    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), primary_key=True
    )
    whatsapp_primary: Mapped[str] = mapped_column(String(32), default="")
    whatsapp_secondary: Mapped[str] = mapped_column(String(32), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelRoomCategory(Base):
    __tablename__ = "hotel_room_categories"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    base_price: Mapped[str] = mapped_column(Numeric(12, 2), nullable=False)
    max_guests: Mapped[int] = mapped_column(Integer, default=2)


class HotelRoom(Base):
    __tablename__ = "hotel_rooms"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    category_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_room_categories.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    number: Mapped[str] = mapped_column(String(16), nullable=False)
    floor: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(HotelRoomStatusEnum, default="available")
    facilities: Mapped[Any] = mapped_column(JSONB, default=list)
    base_price: Mapped[str] = mapped_column(Numeric(12, 2), nullable=False)
    assigned_staff_id: Mapped[Optional[str]] = mapped_column(String(64))
    urgent_cleaning: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        insert_default=func.now(),
    )


class HotelGuest(Base):
    __tablename__ = "hotel_guests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(320), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    id_proof_type: Mapped[str] = mapped_column(String(40), default="")
    id_proof_number: Mapped[str] = mapped_column(String(64), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    id_proof_document_name: Mapped[Optional[str]] = mapped_column(String(255))
    id_proof_document_data_url: Mapped[Optional[str]] = mapped_column(Text)
    id_proof_document_mime_type: Mapped[Optional[str]] = mapped_column(String(128))
    id_proof_document_back_name: Mapped[Optional[str]] = mapped_column(String(255))
    id_proof_document_back_data_url: Mapped[Optional[str]] = mapped_column(Text)
    id_proof_document_back_mime_type: Mapped[Optional[str]] = mapped_column(String(128))
    created_at: Mapped[date] = mapped_column(Date, nullable=False)


class HotelReservation(Base):
    __tablename__ = "hotel_reservations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_guest_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_guests.id"))
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    nights: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(HotelBookingStatusEnum, default="confirmed")
    source: Mapped[str] = mapped_column(String(32), default="walk_in")
    booking_date: Mapped[date] = mapped_column(Date, nullable=False)
    subtotal_amount: Mapped[str] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    tax_amount: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    total_amount: Mapped[str] = mapped_column(Numeric(12, 2), nullable=False)
    advance_paid: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    pending_online_advance_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    payment_reference: Mapped[Optional[str]] = mapped_column(String(64))
    payment_notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        insert_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        insert_default=func.now(),
    )


class HotelBooking(Base):
    __tablename__ = "hotel_bookings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reservation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_reservations.id"), nullable=True
    )
    guest_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_guests.id"))
    room_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_rooms.id"))
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    guests_count: Mapped[int] = mapped_column(Integer, nullable=False)
    adults_count: Mapped[Optional[int]] = mapped_column(Integer)
    children_count: Mapped[Optional[int]] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(HotelBookingStatusEnum, default="confirmed")
    advance_paid: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    total_amount: Mapped[str] = mapped_column(Numeric(12, 2), nullable=False)
    special_requests: Mapped[Optional[str]] = mapped_column(Text)
    purpose_of_visit: Mapped[Optional[str]] = mapped_column(String(160))
    companion_id_proofs: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[date] = mapped_column(Date, nullable=False)
    checked_in_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class HotelCheckoutPhoto(Base):
    __tablename__ = "hotel_checkout_photos"

    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_bookings.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class HotelPayment(Base):
    __tablename__ = "hotel_payments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    booking_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_bookings.id"))
    amount: Mapped[str] = mapped_column(Numeric(12, 2), nullable=False)
    method: Mapped[str] = mapped_column(HotelPaymentMethodEnum, nullable=False)
    paid_at: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)


class HotelHousekeepingTask(Base):
    __tablename__ = "hotel_housekeeping_tasks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    room_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_rooms.id"))
    status: Mapped[str] = mapped_column(HotelHousekeepingStatusEnum, default="pending")
    assigned_to: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    maintenance_note: Mapped[Optional[str]] = mapped_column(Text)
    checklist_skipped: Mapped[Optional[Any]] = mapped_column(JSONB)
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        insert_default=func.now(),
    )


class HotelNotification(Base):
    __tablename__ = "hotel_notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelStaffRole(Base):
    __tablename__ = "hotel_staff_roles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)


class HotelFoodQrToken(Base):
    __tablename__ = "hotel_food_qr_tokens"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    property_external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    room_external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    room_number: Mapped[Optional[str]] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelFoodOrder(Base):
    __tablename__ = "hotel_food_orders"

    external_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    property_external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    session_code: Mapped[str] = mapped_column(String(32), nullable=False)
    items: Mapped[Any] = mapped_column(JSONB, nullable=False, default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    total_inr: Mapped[str] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="placed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    room_external_id: Mapped[Optional[str]] = mapped_column(String(64))
    room_number: Mapped[Optional[str]] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16), default="guest")
    sale_name: Mapped[Optional[str]] = mapped_column(String(160))
    placed_by: Mapped[Optional[str]] = mapped_column(String(160))
    guest_meta: Mapped[Any] = mapped_column(JSONB, nullable=False, default=dict)


class HotelFoodGuestCheckout(Base):
    __tablename__ = "hotel_food_guest_checkouts"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    cart_items: Mapped[Any] = mapped_column(JSONB, nullable=False, default=list)
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    razorpay_order_id: Mapped[Optional[str]] = mapped_column(String(64))
    razorpay_payment_id: Mapped[Optional[str]] = mapped_column(String(64))
    payment_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelPropertyFoodMenu(Base):
    __tablename__ = "hotel_property_food_menus"

    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rows: Mapped[Any] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelRazorpayWebhookEvent(Base):
    __tablename__ = "hotel_razorpay_webhook_events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelGuestInvite(Base):
    __tablename__ = "hotel_guest_invites"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    property_external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    room_external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    invite_kind: Mapped[str] = mapped_column(String(32), default="check_in")
    status: Mapped[str] = mapped_column(String(32), default="awaiting_guest")
    booking_external_id: Mapped[Optional[str]] = mapped_column(String(64))
    guest_external_id: Mapped[Optional[str]] = mapped_column(String(64))
    intake_json: Mapped[Optional[str]] = mapped_column(Text)
    offer_json: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelPmsWaterTankerLog(Base):
    __tablename__ = "hotel_pms_water_tanker_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    vendor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    vehicle_number: Mapped[str] = mapped_column(String(32), nullable=False)
    capacity_liters: Mapped[int] = mapped_column(Integer, nullable=False)
    tank_cap_liters: Mapped[int] = mapped_column(Integer, default=40_000)
    before_pct: Mapped[str] = mapped_column(Numeric(6, 2), nullable=False)
    after_pct: Mapped[str] = mapped_column(Numeric(6, 2), nullable=False)
    expected_pct_gain: Mapped[Optional[str]] = mapped_column(Numeric(8, 3))
    actual_pct_gain: Mapped[Optional[str]] = mapped_column(Numeric(8, 3))
    net_liters_added: Mapped[Optional[int]] = mapped_column(Integer)
    is_short_delivery: Mapped[bool] = mapped_column(Boolean, default=False)
    cost_amount: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    tanker_photo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    vehicle_photo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    before_level_photo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    after_level_photo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_by: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelPmsExpenditureLedger(Base):
    __tablename__ = "hotel_pms_expenditure_ledger"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_ref_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    item_label: Mapped[str] = mapped_column(String(240), nullable=False)
    item_name: Mapped[Optional[str]] = mapped_column(String(160))
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    quantity: Mapped[str] = mapped_column(Numeric(12, 2), default="1")
    unit_rate: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    total_amount: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    note: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelPmsInventoryItem(Base):
    __tablename__ = "hotel_pms_inventory_item"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    section: Mapped[str] = mapped_column(String(16), nullable=False)
    category: Mapped[str] = mapped_column(String(120), default="")
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="Pcs")
    unit_cost: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    qty_in_store: Mapped[int] = mapped_column(Integer, default=0)
    qty_in_use: Mapped[int] = mapped_column(Integer, default=0)
    qty_in_washing: Mapped[int] = mapped_column(Integer, default=0)
    qty_damaged: Mapped[int] = mapped_column(Integer, default=0)
    total_master: Mapped[int] = mapped_column(Integer, default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class HotelPmsInventoryLedger(Base):
    __tablename__ = "hotel_pms_inventory_ledger"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_pms_inventory_item.id", ondelete="CASCADE"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    total_expense: Mapped[str] = mapped_column(Numeric(12, 2), default="0")
    note: Mapped[Optional[str]] = mapped_column(Text)
    from_bucket: Mapped[Optional[str]] = mapped_column(String(16))
    to_bucket: Mapped[Optional[str]] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HotelEmployee(Base):
    __tablename__ = "hotel_employees"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_properties.id"))
    staff_role_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hotel_staff_roles.id"))
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), default="")
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    username: Mapped[str] = mapped_column(String(80), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    company: Mapped[Optional[str]] = mapped_column(String(160))
    permissions: Mapped[Any] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(16), default="active")


class HotelActivityLog(Base):
    __tablename__ = "hotel_activity_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[Optional[str]] = mapped_column(String(64))
    actor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(32))
    entity_id: Mapped[Optional[str]] = mapped_column(String(64))
    details: Mapped[Any] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

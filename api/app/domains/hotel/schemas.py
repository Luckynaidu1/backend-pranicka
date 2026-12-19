from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class StaffRoleBody(BaseModel):
    label: str
    description: Optional[str] = None
    externalId: Optional[str] = None


class EmployeeLoginBody(BaseModel):
    username: str
    password: str = Field(min_length=1, max_length=128)
    organizationId: Optional[str] = None


class WhatsAppBody(BaseModel):
    to: str
    message: str


class BookingBillWhatsAppBody(BaseModel):
    to: str = Field(min_length=1, max_length=40)


class GuestInviteBody(BaseModel):
    roomId: str
    phone: str
    checkIn: str
    checkOut: str
    inviteKind: Optional[str] = "check_in"
    propertyId: Optional[str] = None
    token: Optional[str] = None
    allotFromTime: Optional[str] = None
    allotToTime: Optional[str] = None
    lockedTotalInr: Optional[float] = None
    guestsCount: Optional[int] = None


class BackIdProofBody(BaseModel):
    idProofDocumentBackName: Optional[str] = None
    idProofDocumentBackDataUrl: Optional[str] = None
    idProofDocumentBackBase64: Optional[str] = None
    idProofDocumentBackMimeType: Optional[str] = None


class CompanionIdProofBody(BackIdProofBody):
    fullName: str = Field(min_length=1, max_length=160)
    idProofType: Optional[str] = ""
    relation: Optional[str] = ""
    idProofDocumentName: Optional[str] = None
    idProofDocumentDataUrl: Optional[str] = None
    idProofDocumentBase64: Optional[str] = None
    idProofDocumentMimeType: Optional[str] = None


class GuestCheckInSubmissionBody(BackIdProofBody):
    fullName: str = Field(min_length=1, max_length=160)
    phone: str = Field(min_length=1, max_length=32)
    email: Optional[str] = ""
    idProofType: Optional[str] = ""
    idProofNumber: Optional[str] = ""
    address: Optional[str] = ""
    idProofDocumentName: Optional[str] = None
    idProofDocumentDataUrl: Optional[str] = None
    idProofDocumentBase64: Optional[str] = None
    idProofDocumentMimeType: Optional[str] = None
    purposeOfVisit: Optional[str] = None
    guestsCount: int = Field(default=1, ge=1)
    members: Optional[list[CompanionIdProofBody]] = None


class BookingPatchBody(BaseModel):
    guestsCount: Optional[int] = Field(default=None, ge=1)
    checkOut: Optional[str] = None
    specialRequests: Optional[str] = None
    purposeOfVisit: Optional[str] = None
    companionIdProofs: Optional[list[CompanionIdProofBody]] = None


class ReceptionCheckInCompleteBody(BaseModel):
    roomId: str
    checkIn: str
    checkOut: str
    guestsCount: int = Field(default=1, ge=1)
    advancePaid: float = 0
    totalAmount: Optional[float] = None
    discountAmount: float = 0
    discountReason: Optional[str] = None
    allotFromTime: Optional[str] = None
    allotToTime: Optional[str] = None
    purposeOfVisit: Optional[str] = None
    specialRequests: Optional[str] = None
    existingBookingId: Optional[str] = None
    guest: GuestUpsertBody
    companionIdProofs: Optional[list[CompanionIdProofBody]] = None


class FoodQrTokenBody(BaseModel):
    propertyId: str
    roomId: str = Field(min_length=1)
    label: Optional[str] = None
    rotate: Optional[bool] = False


class FoodQrSessionBody(BaseModel):
    qrToken: str = Field(min_length=1)


class FoodGuestOrderLine(BaseModel):
    name: str
    quantity: int = Field(ge=1)
    priceInr: float = Field(gt=0)


class FoodGuestOrderBody(BaseModel):
    items: list[FoodGuestOrderLine] = Field(min_length=1)
    note: Optional[str] = ""
    pickupOffsetMinutes: Optional[int] = Field(default=0, ge=0, le=60)
    paymentMethod: Optional[Literal["upi", "card", "room"]] = None


class FoodGuestRoomQueryBody(BaseModel):
    message: str = Field(min_length=3, max_length=2000)


class FoodPosOrderBody(BaseModel):
    items: list[FoodGuestOrderLine] = Field(min_length=1)
    note: Optional[str] = ""
    saleName: str = Field(min_length=1, description="Guest name, table, or walk-in label")
    roomNumber: Optional[str] = None


class FoodOrderStatusBody(BaseModel):
    status: Literal["placed", "preparing", "served", "cancelled"]


class FoodRazorpayCreateOrderBody(BaseModel):
    items: list[FoodGuestOrderLine] = Field(min_length=1)
    currency: str = "INR"
    receipt: Optional[str] = None
    amount: Optional[int] = Field(
        default=None,
        ge=100,
        description="Deprecated — server computes amount from items",
    )


class FoodRazorpayVerifyBody(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str
    transaction_id: Optional[str] = None


class FoodGuestPaymentInitiateBody(BaseModel):
    items: list[FoodGuestOrderLine] = Field(min_length=1)
    gateway_name: Optional[Literal["paytm", "phonepe", "razorpay"]] = None
    payment_method: Optional[str] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=64)
    redirect_url: Optional[str] = Field(default=None, max_length=512)


class FoodGuestPaymentVerifyBody(BaseModel):
    transaction_id: str
    gateway_order_id: str
    gateway_payment_id: str
    gateway_signature: str = ""


class HotelRazorpayCreateOrderBody(BaseModel):
    bookingId: Optional[str] = Field(default=None, min_length=1)
    amountInr: Optional[float] = Field(default=None, gt=0, description="Required when bookingId is omitted (legacy advance checkout)")
    receipt: Optional[str] = None
    gateway_name: Optional[Literal["paytm", "phonepe", "razorpay"]] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=64)


class HotelRazorpayVerifyBody(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str
    transaction_id: Optional[str] = None


class FoodMenuReplaceBody(BaseModel):
    rows: list[dict[str, Any]] = Field(min_length=0)


class FoodMenuMenuCategoryBody(BaseModel):
    name: str = Field(min_length=2)


class FoodMenuCategoryBody(BaseModel):
    categoryName: str
    menuCategoryId: str = ""
    serviceSlot: str = "all_day"
    timeFrom: Optional[str] = None
    timeTo: Optional[str] = None


class FoodMenuEntryItemBody(BaseModel):
    name: str
    description: Optional[str] = None
    price: float = Field(gt=0)
    veg: bool = True
    available: Optional[bool] = True


class FoodMenuEntryBody(BaseModel):
    categoryName: str
    serviceSlot: Optional[str] = "all_day"
    timeFrom: Optional[str] = None
    timeTo: Optional[str] = None
    item: Optional[FoodMenuEntryItemBody] = None


class GuestBookCompleteBody(BackIdProofBody):
    fullName: str
    phone: str
    email: Optional[str] = ""
    idProofType: str = ""
    idProofNumber: str = ""
    address: str = ""
    idProofDocumentName: Optional[str] = None
    idProofDocumentDataUrl: Optional[str] = None
    idProofDocumentBase64: Optional[str] = None
    idProofDocumentMimeType: Optional[str] = None
    guestsCount: int = 1
    members: Optional[list[CompanionIdProofBody]] = None
    advancePaid: float = 0
    purposeOfVisit: Optional[str] = None
    specialRequests: Optional[str] = None
    checkIn: Optional[str] = None
    checkOut: Optional[str] = None
    paymentMethod: Optional[str] = None
    razorpay_order_id: Optional[str] = None
    razorpay_payment_id: Optional[str] = None
    razorpay_signature: Optional[str] = None


class GuestInvitePaymentInitiateBody(BaseModel):
    guestsCount: int = Field(default=1, ge=1)
    checkIn: Optional[str] = None
    checkOut: Optional[str] = None
    gateway_name: Optional[Literal["paytm", "phonepe", "razorpay"]] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=64)


class GuestInvitePaymentVerifyBody(BaseModel):
    gateway_order_id: str
    gateway_payment_id: str
    gateway_signature: str = ""


class GuestInviteRazorpayCreateOrderBody(BaseModel):
    amountInr: Optional[float] = Field(default=None, gt=0, description="Deprecated — server computes amount")
    guestsCount: int = Field(default=1, ge=1)
    checkIn: Optional[str] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=64)
    checkOut: Optional[str] = None
    receipt: Optional[str] = None


class GuestUpsertBody(BackIdProofBody):
    id: Optional[str] = None
    fullName: str
    email: Optional[str] = ""
    phone: Optional[str] = ""
    idProofType: Optional[str] = ""
    idProofNumber: Optional[str] = ""
    address: Optional[str] = ""
    idProofDocumentName: Optional[str] = None
    idProofDocumentDataUrl: Optional[str] = None
    idProofDocumentBase64: Optional[str] = None
    idProofDocumentMimeType: Optional[str] = None


class PropertyBody(BaseModel):
    externalId: str
    name: str
    city: Optional[str] = None
    address: Optional[str] = None
    foodServiceEnabled: Optional[bool] = False


class PmsTankerPhotosBody(BaseModel):
    tanker_photo_url: Optional[str] = None
    vehicle_photo_url: Optional[str] = None
    before_level_photo_url: Optional[str] = None
    after_level_photo_url: Optional[str] = None


class PmsWaterTankerCreateBody(BaseModel):
    arrival_time: str
    vendor_name: str = Field(min_length=1, max_length=160)
    vehicle_number: str = Field(min_length=1, max_length=32)
    capacity_liters: int = Field(gt=0)
    tank_cap_liters: int = Field(default=40_000, gt=0)
    before_pct: float = Field(ge=0, le=100)
    after_pct: float = Field(ge=0, le=100)
    cost_amount: float = Field(ge=0)
    verified_by: Optional[str] = None
    photos: Optional[PmsTankerPhotosBody] = None


class PmsInventoryItemCreateBody(BaseModel):
    section: str = Field(pattern="^(LINEN|STORE)$")
    category: Optional[str] = None
    item_name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="Pcs", max_length=32)
    unit_cost: float = Field(ge=0)
    qty_in_store: int = Field(ge=0, default=0)
    qty_in_use: int = Field(ge=0, default=0)
    qty_in_washing: int = Field(ge=0, default=0)
    qty_damaged: int = Field(ge=0, default=0)
    reorder_level: int = Field(ge=0, default=5)
    note: Optional[str] = None


class PmsInventoryMoveBody(BaseModel):
    action_type: str
    quantity: int = Field(gt=0)
    note: Optional[str] = None
    source_bucket: Optional[str] = None
    unit_cost: Optional[float] = Field(default=None, ge=0)
    laundry_amount: Optional[float] = Field(
        default=None,
        ge=0,
        description="Optional total laundry bill for SEND_TO_WASHING / RECEIVE_FROM_WASHING (posts to Expenditure when set)",
    )
    occurred_at: Optional[str] = Field(
        default=None,
        description="Activity date YYYY-MM-DD or ISO datetime (defaults to now)",
    )


class PmsInventoryItemPatchBody(BaseModel):
    item_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    category: Optional[str] = Field(default=None, max_length=120)
    unit: Optional[str] = Field(default=None, max_length=32)
    unit_cost: Optional[float] = Field(default=None, ge=0)
    qty_in_store: Optional[int] = Field(default=None, ge=0)
    qty_in_use: Optional[int] = Field(default=None, ge=0)
    qty_in_washing: Optional[int] = Field(default=None, ge=0)
    qty_damaged: Optional[int] = Field(default=None, ge=0)
    adjust_note: Optional[str] = Field(default=None, max_length=500)


class PropertyPatchBody(BaseModel):
    name: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None
    foodServiceEnabled: Optional[bool] = None
    ownerNotifyWhatsappPrimary: Optional[str] = None
    ownerNotifyWhatsappSecondary: Optional[str] = None


class CategoryBody(BaseModel):
    name: str
    description: Optional[str] = ""
    basePrice: float
    maxGuests: int = 2
    externalId: Optional[str] = None


class RoomPricingRulesBody(BaseModel):
    singleGuestRate: float = Field(gt=0)
    guestsIncluded: int = Field(default=2, ge=1, le=12)
    extraGuestRatePerNight: float = Field(default=0, ge=0)
    nightlyRatesByOccupancy: Optional[list[float]] = Field(default=None, min_length=1, max_length=12)
    coolingType: str = Field(default="ac", pattern="^(ac|non_ac)$")
    nonAcBookingUpgradePerNight: Optional[float] = Field(default=None, ge=0)
    acBookingDowngradePerNight: Optional[float] = Field(default=None, ge=0)


class RoomBody(BaseModel):
    number: str
    floor: int
    categoryId: str
    basePrice: float
    status: Optional[str] = "available"
    facilities: Optional[list] = None
    externalId: Optional[str] = None
    assignedStaffId: Optional[str] = None
    urgentCleaning: Optional[bool] = False
    notes: Optional[str] = None
    pricingRules: Optional[RoomPricingRulesBody] = None


class BookingBody(BaseModel):
    guestId: str
    roomId: str
    checkIn: str
    checkOut: str
    guestsCount: int = 1
    advancePaid: float = 0
    totalAmount: Optional[float] = None
    specialRequests: Optional[str] = None
    purposeOfVisit: Optional[str] = None
    companionIdProofs: Optional[list[CompanionIdProofBody]] = None


class BookingExtendBody(BaseModel):
    extraNights: int = 1


class PaymentBody(BaseModel):
    bookingId: str
    amount: float
    method: str
    paidAt: Optional[str] = None
    note: Optional[str] = None


class HousekeepingCompleteBody(BaseModel):
    checklistSkipped: Optional[list[str]] = None


class MaintenanceBody(BaseModel):
    note: str


class ReservationGuestBody(BackIdProofBody):
    fullName: str
    phone: str = ""
    email: Optional[str] = ""
    idProofType: str = ""
    idProofNumber: str = ""
    address: str = ""
    idProofDocumentName: Optional[str] = None
    idProofDocumentDataUrl: Optional[str] = None
    idProofDocumentBase64: Optional[str] = None
    idProofDocumentMimeType: Optional[str] = None


class ReservationRoomLineBody(BaseModel):
    roomId: str
    adults: int = 1
    children: int = 0
    guestsCount: Optional[int] = None
    specialRequests: Optional[str] = None
    guest: Optional[ReservationGuestBody] = None


class MultiReservationBody(BaseModel):
    checkIn: str
    checkOut: str
    source: str = "walk_in"
    status: str = "confirmed"
    primaryGuest: ReservationGuestBody
    usePrimaryGuestForAllRooms: bool = True
    rooms: list[ReservationRoomLineBody]
    discountAmount: float = 0
    taxAmount: float = 0
    advancePaid: float = 0
    onlinePaymentIntent: Optional[Literal["pay_now", "advance", "partial", "at_hotel"]] = None
    paymentMethod: Optional[str] = None
    paymentReference: Optional[str] = None
    paymentNotes: Optional[str] = None
    billWhatsappPhone: Optional[str] = Field(
        default=None,
        max_length=32,
        description="Guest WhatsApp for confirmation bill (falls back to primaryGuest.phone).",
    )


class ReservationCancelRoomsBody(BaseModel):
    """Cancel one or more room lines on a multi-room reservation."""

    bookingIds: list[str] = Field(min_length=1)
    refundExcessAdvance: bool = False
    note: Optional[str] = None
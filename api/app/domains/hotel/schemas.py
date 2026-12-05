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


class GuestInviteBody(BaseModel):
    roomId: str
    phone: str
    checkIn: str
    checkOut: str
    inviteKind: Optional[str] = "check_in"
    propertyId: Optional[str] = None
    token: Optional[str] = None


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


class GuestBookCompleteBody(BaseModel):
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
    advancePaid: float = 0
    purposeOfVisit: Optional[str] = None
    specialRequests: Optional[str] = None


class GuestUpsertBody(BaseModel):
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


class ReservationGuestBody(BaseModel):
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
    paymentMethod: Optional[str] = None
    paymentReference: Optional[str] = None
    paymentNotes: Optional[str] = None
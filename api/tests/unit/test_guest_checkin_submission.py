from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
import uuid

import pytest

from app.domains.hotel.schemas import GuestBookCompleteBody, GuestCheckInSubmissionBody
from app.domains.hotel.services import guest_invite_pricing, guest_invites
from app.domains.hotel.services.errors import HotelValidationError


def _checkin_invite():
    return SimpleNamespace(
        token="checkin-token",
        invite_kind="check_in",
        organization_id=uuid.uuid4(),
        property_external_id="hotel-1",
        status="awaiting_guest",
        guest_external_id=None,
    )


def _body():
    return {
        "fullName": "Aarav Mehta",
        "phone": "55512345",
        "email": "aarav@example.com",
        "idProofType": "Passport",
        "idProofNumber": "P123456",
        "idProofDocumentName": "passport.jpg",
        "idProofDocumentDataUrl": "data:image/jpeg;base64,aWQtcGhvdG8=",
        "idProofDocumentMimeType": "image/jpeg",
    }


def test_submit_guest_checkin_saves_guest_and_links_invite(monkeypatch):
    invite = _checkin_invite()
    invite.intake_json = None
    guest = {"id": "guest-1"}
    db = SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(guest_invites, "get_invite", lambda _db, _token: invite)
    monkeypatch.setattr(
        guest_invites.ops,
        "resolve_property_for_org",
        lambda *_args: SimpleNamespace(external_id="hotel-1"),
    )
    monkeypatch.setattr(guest_invites.ops, "upsert_hotel_guest", lambda *_args, **_kwargs: guest)

    result = guest_invites.submit_guest_check_in(db, "checkin-token", _body())

    assert result["status"] == "guest_submitted"
    assert result["guestId"] == "guest-1"
    assert result["alreadySubmitted"] is False
    assert result.get("intake")
    assert invite.guest_external_id == "guest-1"
    assert invite.status == "guest_submitted"
    assert invite.intake_json


def test_submit_guest_checkin_is_idempotent(monkeypatch):
    invite = _checkin_invite()
    invite.status = "guest_submitted"
    invite.guest_external_id = "guest-1"
    db = SimpleNamespace(commit=lambda: pytest.fail("must not commit twice"))
    monkeypatch.setattr(guest_invites, "get_invite", lambda _db, _token: invite)

    result = guest_invites.submit_guest_check_in(db, "checkin-token", _body())

    assert result["alreadySubmitted"] is True
    assert result["guestId"] == "guest-1"


def test_room_booking_invite_cannot_submit_checkin_intake(monkeypatch):
    invite = _checkin_invite()
    invite.invite_kind = "room_book"
    monkeypatch.setattr(guest_invites, "get_invite", lambda _db, _token: invite)

    with pytest.raises(ValueError, match="Check-in invite not found"):
        guest_invites.submit_guest_check_in(SimpleNamespace(), "checkin-token", _body())


def _aadhaar_guest(label):
    ref = f"s3://test-documents/{label}"
    return {
        "fullName": label,
        "idProofType": "Aadhaar",
        "idProofNumber": "123456789012",
        "idProofDocumentName": "front.jpg",
        "idProofDocumentMimeType": "image/jpeg",
        "idProofDocumentDataUrl": f"{ref}/front.jpg",
        "idProofDocumentBackName": "back.jpg",
        "idProofDocumentBackMimeType": "image/jpeg",
        "idProofDocumentBackDataUrl": f"{ref}/back.jpg",
    }


def test_whatsapp_checkin_requires_both_sides_and_keeps_them_in_review(monkeypatch):
    invite = _checkin_invite()
    db = SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(guest_invites, "get_invite", lambda *_args: invite)
    monkeypatch.setattr(
        guest_invites.ops, "resolve_property_for_org", lambda *_args: SimpleNamespace(external_id="hotel-1")
    )
    saved = []
    def upsert(_db, _prop, payload, *, resolve_document_urls):
        assert not resolve_document_urls
        saved.append(payload)
        return {**payload, "id": "guest-1"}

    monkeypatch.setattr(guest_invites.ops, "upsert_hotel_guest", upsert)

    primary = _aadhaar_guest("primary")
    companion = _aadhaar_guest("companion")
    payload = GuestCheckInSubmissionBody.model_validate({
        **primary, "phone": "9000000000", "guestsCount": 2, "members": [companion],
    }).model_dump()
    incomplete = {**payload, "members": [{**payload["members"][0], "idProofDocumentBackDataUrl": None}]}
    with pytest.raises(HotelValidationError, match="Aadhaar back for guest 2"):
        guest_invites.submit_guest_check_in(db, invite.token, incomplete)
    assert not saved

    result = guest_invites.submit_guest_check_in(db, invite.token, payload)
    assert result["intake"]["primaryGuest"]["idProofDocumentBack"]["dataUrl"] == primary["idProofDocumentBackDataUrl"]
    assert result["intake"]["members"][0]["idProofDocumentBack"]["dataUrl"] == companion["idProofDocumentBackDataUrl"]


def test_whatsapp_booking_forwards_each_guests_aadhaar_documents(monkeypatch):
    invite = _checkin_invite()
    invite.invite_kind = "room_book"
    invite.room_external_id = "room-1"
    invite.check_in = date.today()
    invite.check_out = invite.check_in + timedelta(days=1)
    db = SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(guest_invites, "get_invite", lambda *_args: invite)
    monkeypatch.setattr(
        guest_invites.ops, "resolve_property_for_org", lambda *_args: SimpleNamespace(external_id="hotel-1")
    )
    monkeypatch.setattr(guest_invite_pricing, "quote_invite_stay_total_inr", lambda *_args, **_kwargs: (1000, None, 1))
    primary_saved = []
    booking_saved = []
    monkeypatch.setattr(
        guest_invites.ops, "upsert_hotel_guest",
        lambda _db, _prop, body: primary_saved.append(body) or {"id": "guest-1"},
    )
    monkeypatch.setattr(
        guest_invites.ops, "create_hotel_booking",
        lambda _db, _prop, body: booking_saved.append(body) or {"id": "booking-1"},
    )
    primary = _aadhaar_guest("primary")
    companion = _aadhaar_guest("companion")
    payload = GuestBookCompleteBody.model_validate({
        **primary, "phone": "9000000000", "guestsCount": 2, "members": [companion], "paymentMethod": "cash",
    }).model_dump()
    result = guest_invites.complete_guest_book_via_invite(db, invite.token, payload)
    assert result["bookingId"] == "booking-1"
    assert primary_saved[0]["idProofDocumentBackDataUrl"] == primary["idProofDocumentBackDataUrl"]
    assert booking_saved[0]["companionIdProofs"][0]["idProofDocumentBackDataUrl"] == companion["idProofDocumentBackDataUrl"]

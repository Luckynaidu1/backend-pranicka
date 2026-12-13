from __future__ import annotations

from types import SimpleNamespace
import uuid

import pytest

from app.domains.hotel.services import guest_invites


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
    monkeypatch.setattr(guest_invites.ops, "upsert_hotel_guest", lambda *_args: guest)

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
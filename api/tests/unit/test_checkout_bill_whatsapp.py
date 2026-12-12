from contextlib import ExitStack
from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.core.auth.deps import AuthContext
from app.db.models.hotel import HotelGuest, HotelRoom
from app.domains.hotel import router as hotel_router
from app.domains.hotel.services import booking_bill_image, booking_bills, whatsapp
from app.infrastructure.whatsapp import baileys_client


class CheckoutBillWhatsAppTests(TestCase):
    def setUp(self):
        self.property = SimpleNamespace(id=uuid4(), external_id="hotel-1", name="Test Hotel")
        self.booking = SimpleNamespace(
            id=uuid4(), external_id="stay-1", status="checked_in", room_id=uuid4(), guest_id=uuid4(),
            check_in=date(2026, 12, 10), check_out=date(2026, 12, 11), total_amount=1200, advance_paid=200,
        )
        self.guest = SimpleNamespace(property_id=self.property.id, full_name="Test Guest", phone="98765 43210")
        self.room = SimpleNamespace(id=self.booking.room_id, property_id=self.property.id, number="101", category_id=None)
        self.db = Mock()
        records = {HotelGuest: self.guest, HotelRoom: self.room}
        self.db.get.side_effect = lambda model, _id: records[model]
        self.settings = object()
        app = FastAPI()
        app.include_router(hotel_router.router)
        app.dependency_overrides[hotel_router.get_db] = lambda: self.db
        app.dependency_overrides[hotel_router.get_settings] = lambda: self.settings
        app.dependency_overrides[hotel_router.require_hotel_auth] = lambda: AuthContext("u", "o", "operator", "hotel")
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.client = stack.enter_context(TestClient(app))
        self.url = "/properties/hotel-1/bookings/stay-1"
        stack.enter_context(patch.object(hotel_router, "_property_or_404", return_value=self.property))
        stack.enter_context(patch.object(hotel_router.ops, "_resolve_booking", return_value=self.booking))
        stack.enter_context(patch.object(booking_bills, "_food_orders", return_value=([], 0)))
        self.owner_notification = stack.enter_context(
            patch.object(hotel_router, "notify_booking_stay_event", return_value={"notified": []}),
        )
        self.send = stack.enter_context(patch.object(booking_bills, "send_whatsapp_image"))

    def test_checkout_sends_bill_after_commit_and_duplicate_checkout_does_not_resend(self):
        def send(settings, number, image, *, property_id):
            self.db.commit.assert_called_once()
            self.assertIs(settings, self.settings)
            self.assertEqual(self.booking.status, "checked_out")
            self.assertEqual(self.room.status, "dirty")
            self.assertEqual((number, property_id), ("+919876543210", "hotel-1"))
            with Image.open(BytesIO(image)) as bill:
                self.assertEqual(bill.format, "PNG")
                self.assertEqual(bill.width, 960)
                bill.verify()
            return {"sent": True}

        self.send.side_effect = send
        self.assertEqual(self.client.post(f"{self.url}/check-out").json()["guestBillWhatsapp"], {"sent": True})
        self.assertEqual(self.client.post(f"{self.url}/check-out").status_code, 409)
        self.send.assert_called_once()
        self.owner_notification.assert_called_once()
        download = self.client.get(f"{self.url}/bill/image")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.headers["content-type"], "image/png")
        self.assertEqual(download.headers["cache-control"], "private, no-store")
        self.assertEqual(download.content, self.send.call_args.args[2])

    def test_checkout_with_photos_succeeds_when_whatsapp_fails(self):
        self.send.side_effect = ValueError("WhatsApp disconnected")
        response = self.client.post(
            f"{self.url}/check-out", files={"photos": ("room.jpg", b"\xff\xd8\xffphoto", "image/jpeg")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["guestBillWhatsapp"], {"sent": False, "reason": "send_failed"})
        self.assertEqual(self.booking.status, "checked_out")
        self.db.commit.assert_called_once()
        self.owner_notification.assert_called_once()

    def test_invalid_saved_number_allows_checkout_and_manual_resend(self):
        self.guest.phone = ""
        response = self.client.post(f"{self.url}/check-out")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["guestBillWhatsapp"], {"sent": False, "reason": "invalid_phone"})
        self.send.assert_not_called()

        self.send.return_value = {"sent": True}
        response = self.client.post(f"{self.url}/bill/whatsapp", json={"to": "+44 7700 900123"})
        self.assertEqual(response.json(), {"sent": True})
        self.assertEqual(self.send.call_args.args[1], "+447700900123")

    def test_bill_image_uses_hotel_name_and_only_shows_food_when_ordered(self):
        bill = booking_bills.booking_bill(self.db, self.property, self.booking)
        pantry_order = {"items": [], "description": "Breakfast", "amount": 200, "payment": "room"}
        food_bill = dict(bill, foodOrders=[pantry_order], foodDue=200, totalDue=1200)
        for data in (bill, food_bill):
            has_food = bool(data["foodOrders"])
            with self.subTest(has_food=has_food), patch.object(booking_bill_image._BillImage, "text", autospec=True) as draw:
                booking_bill_image.render_booking_bill_image(data)
                labels = [str(call.args[3]) for call in draw.call_args_list]
                self.assertEqual(labels[0], self.property.name)
                self.assertFalse(
                    any(
                        misspelling in label
                        for label in labels
                        for misspelling in ("Pranicka", "Pranica")
                    )
                )
                self.assertEqual(any("food" in label.lower() for label in labels), has_food)
                self.assertEqual("Breakfast" in labels, has_food)


class WhatsAppImageTests(TestCase):
    def test_baileys_bridge_receives_the_png_and_guest_number(self):
        settings = SimpleNamespace(WHATSAPP_BAILEYS_BRIDGE_URL="http://bridge.example")
        image = b"example PNG bytes"
        with patch.object(baileys_client, "ensure_baileys_bridge"), patch.object(baileys_client.httpx, "post") as post:
            post.return_value = httpx.Response(200, json={"sent": True, "messageId": "message-1"})
            result = baileys_client.send_baileys_image(settings, "hotel-1", "+919876543210", image)

        post.assert_called_once_with(
            "http://bridge.example/send-image?session=hotel-1", content=image,
            headers={"Content-Type": "image/png", "X-WhatsApp-Recipient": "+919876543210"}, timeout=60.0,
        )
        self.assertEqual(result["messageId"], "message-1")

    def test_cloud_uploads_media_and_sends_it_as_an_image(self):
        settings = SimpleNamespace(
            WHATSAPP_PROVIDER="cloud", WHATSAPP_ACCESS_TOKEN="sample-token",
            WHATSAPP_PHONE_NUMBER_ID="123", WHATSAPP_GRAPH_VERSION="v23.0",
        )
        image = b"example PNG bytes"
        with patch.object(whatsapp.httpx, "Client") as client:
            post = client.return_value.__enter__.return_value.post
            post.side_effect = [
                httpx.Response(200, json={"id": "media-1"}),
                httpx.Response(200, json={"messages": [{"id": "message-1"}]}),
            ]
            result = whatsapp.send_whatsapp_image(settings, "+919876543210", image, property_id="hotel-1")

        upload, send = post.call_args_list
        self.assertTrue(upload.args[0].endswith("/123/media"))
        self.assertEqual(upload.kwargs["files"]["file"], ("stay-bill.png", image, "image/png"))
        self.assertTrue(send.args[0].endswith("/123/messages"))
        self.assertEqual(send.kwargs["json"], {
            "messaging_product": "whatsapp", "to": "919876543210", "type": "image", "image": {"id": "media-1"},
        })
        self.assertEqual(result, {"sent": True, "messageId": "message-1", "mode": "cloud_api"})

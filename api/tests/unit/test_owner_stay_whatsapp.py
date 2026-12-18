from datetime import date, datetime
from unittest import TestCase
from zoneinfo import ZoneInfo

from app.domains.hotel.services.owner_stay_notify import _format_stay_message

IST = ZoneInfo("Asia/Kolkata")


class OwnerStayWhatsAppFormatTests(TestCase):
    def test_check_in_message_has_tick_on_check_in_only(self):
        event_at = datetime(2026, 12, 16, 19, 2, tzinfo=IST)
        msg = _format_stay_message(
            event="check_in",
            room_number="103",
            guest_name="t saddam hussan",
            phone="9391288431",
            guests_count=2,
            amount="800",
            check_in=date(2026, 12, 16),
            check_out=date(2026, 12, 18),
            event_at=event_at,
        )
        self.assertIn("Check in ✓", msg)
        self.assertNotIn("Check out\n", msg)
        self.assertIn("Date:16/12/2026", msg)
        self.assertIn("Time:07:02pm", msg)
        self.assertIn("Room:103", msg)
        self.assertIn("Amount:800", msg)
        self.assertIn("Name:t saddam hussan", msg)
        self.assertIn("Number:9391288431", msg)
        self.assertIn("Number of persons:-02", msg)

    def test_check_out_message_uses_actual_checkout_time(self):
        event_at = datetime(2026, 12, 18, 10, 30, tzinfo=IST)
        msg = _format_stay_message(
            event="check_out",
            room_number="103",
            guest_name="Guest",
            phone="9391288431",
            guests_count=2,
            amount="800",
            check_in=date(2026, 12, 16),
            check_out=date(2026, 12, 18),
            event_at=event_at,
        )
        self.assertIn("Check out\n", msg)
        self.assertNotIn("Check in ✓", msg)
        self.assertIn("Time:10:30am", msg)
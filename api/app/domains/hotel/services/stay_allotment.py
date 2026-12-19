"""Parse room handover / vacate times stored in booking special_requests."""
from __future__ import annotations

import re
from typing import Optional, Tuple

DEFAULT_ALLOT_FROM_TIME = "14:00"
DEFAULT_ALLOT_TO_TIME = "11:00"

_ALLOT_LINE = re.compile(
    r"Room allotment:\s*(\d{1,2}:\d{2}\s*[AP]M)\s+on\s+.+?\s+to\s+(\d{1,2}:\d{2}\s*[AP]M)\s+on",
    re.IGNORECASE,
)


def _twelve_hour_to_hhmm(value: str) -> str:
    raw = (value or "").strip().upper()
    m = re.match(r"(\d{1,2}):(\d{2})\s*(AM|PM)", raw)
    if not m:
        return DEFAULT_ALLOT_FROM_TIME
    hour = int(m.group(1))
    minute = int(m.group(2))
    meridiem = m.group(3)
    if meridiem == "AM":
        hour = 0 if hour == 12 else hour
    else:
        hour = 12 if hour == 12 else hour + 12
    return f"{hour:02d}:{minute:02d}"


def parse_allotment_times_from_special_requests(text: Optional[str]) -> Tuple[str, str]:
    if not text:
        return DEFAULT_ALLOT_FROM_TIME, DEFAULT_ALLOT_TO_TIME
    for line in text.splitlines():
        match = _ALLOT_LINE.search(line.strip())
        if match:
            return _twelve_hour_to_hhmm(match.group(1)), _twelve_hour_to_hhmm(match.group(2))
    return DEFAULT_ALLOT_FROM_TIME, DEFAULT_ALLOT_TO_TIME
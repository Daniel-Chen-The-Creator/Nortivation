"""HTTP retry deadlines shared by independent sync workers."""

import math
from email.utils import parsedate_to_datetime


def retry_after(header, now):
    value = (header or "").strip()
    if value.isascii() and value.isdigit() and len(value) <= 10:
        return now + int(value)
    try:
        stamp = parsedate_to_datetime(value)
        if stamp.tzinfo:
            return max(now, math.ceil(stamp.timestamp()))
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return 0

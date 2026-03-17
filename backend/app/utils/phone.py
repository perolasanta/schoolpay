# This module provides utility functions for normalizing phone numbers.
# used by notification_service and school_mode_service to ensure we have consistent phone formats and to route demo schools' SMS to the demo phone.

def normalize_phone(raw_phone: str | None) -> str | None:
    if not raw_phone:
        return None
    digits = "".join(ch for ch in str(raw_phone) if ch.isdigit())
    if not digits:
        return None
    if digits.startswith("234") and len(digits) >= 13:
        return digits
    if digits.startswith("0") and len(digits) >= 11:
        return "234" + digits[1:]
    return digits

"""Input validation and normalization helpers."""

import re

INDIAN_MOBILE_REGEX = re.compile(r"^[6-9]\d{9}$")


def normalize_and_validate_whatsapp(raw_number: str) -> str:
    """Validate that WhatsApp input contains only digits and matches Indian 10-digit format."""
    cleaned = raw_number.strip()
    if not cleaned:
        raise ValueError("WhatsApp mobile number is required.")
    if not cleaned.isdigit():
        raise ValueError("Only numbers are allowed")
    if not INDIAN_MOBILE_REGEX.match(cleaned):
        raise ValueError(
            "Please enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9."
        )
    return cleaned


def normalize_and_validate_otp(raw_otp: str) -> str:
    """Validate that OTP contains only numeric digits (6 digits)."""
    cleaned = raw_otp.strip()
    if not cleaned:
        raise ValueError("OTP is required.")
    if not cleaned.isdigit():
        raise ValueError("Only numbers are allowed")
    if len(cleaned) != 6:
        raise ValueError("OTP must be a 6-digit numeric code.")
    return cleaned

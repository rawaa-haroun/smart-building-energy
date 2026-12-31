"""
validators.py
Input and business-rule checks for the Energy Waste Detection System.
Every function returns the CLEANED value if valid, or raises ValidationError
with a clear message that the GUI can show to the user.
"""
import re
from datetime import datetime, date

METER_TYPES = ("Lighting", "Air-Con", "General")
MAX_KWH_PER_DAY = 5000          # upper limit for one reading (catches typing errors)
MAX_FLOOR_AREA = 1_000_000      # sqm

_BUILDING_ID = re.compile(r"^B\d{3}$")
_METER_ID = re.compile(r"^M\d{3}$")


class ValidationError(Exception):
    """Raised when user input breaks a validation or business rule."""


def validate_required(value, field_name):
    """Input: any value. Output: trimmed text. Rejects empty input."""
    text = "" if value is None else str(value).strip()
    if not text:
        raise ValidationError(f"{field_name} cannot be empty.")
    return text


def validate_building_id(value):
    text = validate_required(value, "Building ID").upper()
    if not _BUILDING_ID.match(text):
        raise ValidationError("Building ID must look like B001 (letter B + 3 digits).")
    return text


def validate_meter_id(value):
    text = validate_required(value, "Meter ID").upper()
    if not _METER_ID.match(text):
        raise ValidationError("Meter ID must look like M001 (letter M + 3 digits).")
    return text


def validate_record_id(value):
    """Accepts 'ER-0435', 'er0435' or '435' and returns the number 435."""
    text = validate_required(value, "Record ID").upper().replace("ER-", "").replace("ER", "")
    if not text.isdigit() or int(text) <= 0:
        raise ValidationError("Record ID must look like ER-0435 (or just the number 435).")
    return int(text)


def validate_meter_type(value):
    text = validate_required(value, "Meter type")
    for allowed in METER_TYPES:
        if text.lower() == allowed.lower():
            return allowed
    raise ValidationError(f"Meter type must be one of: {', '.join(METER_TYPES)}.")


def validate_number(value, field_name):
    """Converts to float and rejects text, NaN and infinity."""
    text = validate_required(value, field_name)
    try:
        number = float(text)
    except ValueError:
        raise ValidationError(f"{field_name} must be a number.")
    if number != number or number in (float("inf"), float("-inf")):
        raise ValidationError(f"{field_name} must be a valid number.")
    return number


def validate_floor_area(value):
    area = validate_number(value, "Floor area")
    if area <= 0:
        raise ValidationError("Floor area must be greater than 0.")
    if area > MAX_FLOOR_AREA:
        raise ValidationError(f"Floor area cannot exceed {MAX_FLOOR_AREA:,} sqm.")
    return round(area, 2)


def validate_kwh(value, field_name):
    kwh = validate_number(value, field_name)
    if kwh < 0:
        raise ValidationError(f"{field_name} cannot be negative.")
    if kwh > MAX_KWH_PER_DAY:
        raise ValidationError(f"{field_name} cannot exceed {MAX_KWH_PER_DAY} kWh per day.")
    return round(kwh, 2)


def validate_time(value, field_name):
    """Accepts 24-hour HH:MM and returns it zero-padded, e.g. '8:00' -> '08:00'."""
    text = validate_required(value, field_name)
    try:
        return datetime.strptime(text, "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValidationError(f"{field_name} must be in 24-hour HH:MM format (e.g. 08:00).")


def validate_operating_hours(start, end):
    start = validate_time(start, "Operating start time")
    end = validate_time(end, "Operating end time")
    if end <= start:
        raise ValidationError("Operating end time must be later than the start time.")
    return start, end


def validate_date(value, field_name="Date", allow_future=False):
    """Accepts YYYY-MM-DD. Rejects invalid dates (e.g. 2026-02-30) and future dates."""
    text = validate_required(value, field_name)
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError(f"{field_name} must be a valid date in YYYY-MM-DD format.")
    if not allow_future and parsed > date.today():
        raise ValidationError(f"{field_name} cannot be in the future.")
    return parsed.isoformat()


def validate_date_range(start, end):
    """Optional filters: returns (start, end), either may be None."""
    start = validate_date(start, "Start date", allow_future=True) if start else None
    end = validate_date(end, "End date", allow_future=True) if end else None
    if start and end and end < start:
        raise ValidationError("End date cannot be earlier than the start date.")
    return start, end


# ---- Settings -------------------------------------------------------------
def validate_setting(key, value):
    if key == "tariff_rate":
        n = validate_number(value, "Tariff rate (RM/kWh)")
        if not 0 < n <= 5:
            raise ValidationError("Tariff rate must be greater than 0 and not more than RM 5.00/kWh.")
        return n
    if key == "baseline_days":
        n = validate_number(value, "Baseline days")
        if n != int(n) or not 7 <= n <= 60:
            raise ValidationError("Baseline days must be a whole number between 7 and 60.")
        return int(n)
    if key == "spike_threshold_pct":
        n = validate_number(value, "Spike threshold (%)")
        if not 10 <= n <= 200:
            raise ValidationError("Spike threshold must be between 10 and 200 percent.")
        return n
    if key == "allowed_after_hours_ratio":
        n = validate_number(value, "Allowed after-hours ratio")
        if not 0 <= n <= 0.5:
            raise ValidationError("Allowed after-hours ratio must be between 0 and 0.5 (e.g. 0.10 = 10%).")
        return n
    raise ValidationError(f"Unknown setting: {key}")


# ---- Accounts ----------------------------------------------------------
_USERNAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,19}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_username(value):
    text = validate_required(value, "Username")
    if not _USERNAME.match(text):
        raise ValidationError("Username must be 4-20 characters: start with a letter, then letters, digits or _ only.")
    return text


def validate_password(value):
    text = "" if value is None else str(value)
    if len(text) < 8:
        raise ValidationError("Password must be at least 8 characters.")
    if " " in text:
        raise ValidationError("Password cannot contain spaces.")
    if not any(c.isalpha() for c in text) or not any(c.isdigit() for c in text):
        raise ValidationError("Password must contain at least one letter and one digit.")
    return text


def validate_email(value):
    text = validate_required(value, "Email").lower()
    if not _EMAIL.match(text) or len(text) > 80:
        raise ValidationError("Please enter a valid email address (e.g. name@company.com).")
    return text


def validate_text(value, field_name, min_length=2, max_length=80):
    text = validate_required(value, field_name)
    if not min_length <= len(text) <= max_length:
        raise ValidationError(f"{field_name} must be {min_length}-{max_length} characters.")
    return text

import re


def validate_required_name(value, field_label="Name"):
    """Validate that a required name field is non-blank and return the stripped value."""
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ValueError(f"{field_label} is required and cannot be blank.")
    return cleaned


def validate_mobile_number(value, field_label="Mobile number"):
    """
    Normalize common formatting characters (spaces, hyphens, parentheses, leading '+')
    and validate that the phone number contains 10 to 15 digits.
    """
    raw = str(value or "").strip()
    if not raw:
        raise ValueError(f"{field_label} is required.")

    cleaned = re.sub(r"[\s\-()]", "", raw)
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]

    if not re.fullmatch(r"\d{10,15}", cleaned):
        raise ValueError("Enter a valid mobile number (10 to 15 digits).")

    return cleaned

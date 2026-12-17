import html
import re


def sanitize_user_input(text, max_length=None):
    """
    Strips raw HTML tags and control characters to protect against
    cross-site scripting (XSS) when user text is stored or reflected in bot replies.
    """
    if not text:
        return ""
    # Strip entire script and style blocks including their contents
    cleaned = re.sub(r"(?is)<script.*?>.*?</script>", "", str(text))
    cleaned = re.sub(r"(?is)<style.*?>.*?</style>", "", cleaned)
    # Strip any remaining HTML tags
    cleaned = re.sub(r"<[^>]*>", "", cleaned)
    # Strip dangerous protocols
    cleaned = re.sub(r"(?i)javascript:", "", cleaned)
    cleaned = re.sub(r"(?i)data:text/html", "", cleaned)
    # Strip null bytes and non-printable control characters
    cleaned = "".join(ch for ch in cleaned if ch in ("\n", "\t", "\r") or ord(ch) >= 32)
    cleaned = cleaned.strip()
    if max_length and len(cleaned) > max_length:
        cleaned = cleaned[:max_length]
    return cleaned


def build_media_url(file_field, default=""):
    """
    Returns media URL for an ImageField / FileField, prepending site base URL
    if configured in settings, ensuring images render reliably on decoupled frontends.
    """
    if not file_field or not hasattr(file_field, "url") or not getattr(file_field, "name", None):
        return default
    try:
        url = file_field.url
    except Exception:
        return default

    from django.conf import settings
    base_url = getattr(settings, "BACKEND_BASE_URL", "") or getattr(settings, "SITE_URL", "")
    if base_url and url.startswith("/"):
        return f"{base_url.rstrip('/')}{url}"
    return url

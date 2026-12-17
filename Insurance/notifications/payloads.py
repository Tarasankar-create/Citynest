"""
Insurance Notification Payloads
Build structured message dicts for each event type. These are passed to the
notification service and also forwarded as webhook / FCM data payloads.
"""


# ---------------------------------------------------------------------------
# InsuranceQuoteRequest events
# ---------------------------------------------------------------------------

def build_new_quote_payload(quote) -> dict:
    """New quote request — admin alert."""
    provider_name = quote.provider.short_name if quote.provider else "General"
    return {
        "notification_type": "new_insurance_quote_admin",
        "quote_id": quote.quote_id,
        "client_name": quote.client_name,
        "mobile": quote.client_mobile,
        "email": quote.client_email,
        "provider": provider_name,
        "plan": quote.plan_name or "—",
        "request_type": quote.get_request_type_display(),
        "property_type": quote.property_type,
        "coverage_amount": quote.coverage_amount or "—",
        "message": (
            f"New Insurance {quote.get_request_type_display()}: {quote.quote_id} "
            f"from {quote.client_name} ({quote.client_mobile}) "
            f"— {provider_name} / {quote.plan_name or 'Any Plan'}."
        ),
    }


def build_quote_confirmation_payload(quote) -> dict:
    """Acknowledgement to the client who submitted a quote request."""
    provider_name = quote.provider.name if quote.provider else "CityNest Insurance Partner"
    return {
        "notification_type": "insurance_quote_confirmation_client",
        "quote_id": quote.quote_id,
        "client_name": quote.client_name,
        "provider": provider_name,
        "message": (
            f"Hi {quote.client_name}, your insurance quote request ({quote.quote_id}) "
            f"with {provider_name} has been received. "
            f"Our advisor will reach you at {quote.client_mobile} shortly."
        ),
    }


def build_callback_confirmation_payload(quote) -> dict:
    """30-minute callback confirmation to the client."""
    provider_name = quote.provider.name if quote.provider else "Property Insurance Specialist"
    return {
        "notification_type": "insurance_callback_confirmation_client",
        "quote_id": quote.quote_id,
        "client_name": quote.client_name,
        "provider": provider_name,
        "message": (
            f"Hi {quote.client_name}, your callback request ({quote.quote_id}) with "
            f"{provider_name} is confirmed. An advisor will call you at "
            f"{quote.client_mobile} within 30 minutes."
        ),
    }


def build_quote_status_updated_payload(quote) -> dict:
    """Status change update — sent to the client."""
    return {
        "notification_type": "insurance_quote_status_updated_client",
        "quote_id": quote.quote_id,
        "client_name": quote.client_name,
        "status": quote.status,
        "status_display": quote.get_status_display(),
        "message": (
            f"Hi {quote.client_name}, your insurance quote request {quote.quote_id} "
            f"status is now: {quote.get_status_display().upper()}."
        ),
    }


def build_expert_assigned_payload(quote) -> dict:
    """Notify the assigned expert about a new lead."""
    provider_name = quote.provider.short_name if quote.provider else "General"
    return {
        "notification_type": "insurance_quote_expert_assigned",
        "quote_id": quote.quote_id,
        "client_name": quote.client_name,
        "mobile": quote.client_mobile,
        "provider": provider_name,
        "request_type": quote.get_request_type_display(),
        "message": (
            f"You have been assigned Insurance lead {quote.quote_id} "
            f"— {quote.client_name} ({quote.client_mobile}) "
            f"seeking {provider_name} cover."
        ),
    }

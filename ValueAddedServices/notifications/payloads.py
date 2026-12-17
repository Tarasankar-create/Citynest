def build_new_vas_request_payload(req) -> dict:
    return {
        "notification_type": "new_vas_request_admin",
        "request_id": req.request_id,
        "service_type": req.service_type,
        "client_name": req.client_name,
        "client_mobile": req.client_mobile,
        "city": req.city,
        "message": f"New {req.get_service_type_display()} request ({req.request_id}) from {req.client_name} in {req.city}.",
    }


def build_new_rent_agreement_payload(agreement) -> dict:
    callback_suffix = " (Callback requested)" if getattr(agreement, "request_callback", False) else ""
    return {
        "notification_type": "new_rent_agreement_admin",
        "agreement_id": agreement.agreement_id,
        "service_name": agreement.service_name,
        "name": agreement.name,
        "email": agreement.email,
        "phone_number": agreement.phone_number,
        "request_callback": bool(getattr(agreement, "request_callback", False)),
        "message": f"New Rent Agreement request ({agreement.agreement_id}) for {agreement.service_name} from {agreement.name}{callback_suffix}.",
    }


def build_rent_agreement_updated_payload(agreement) -> dict:
    return {
        "notification_type": "rent_agreement_status_updated",
        "agreement_id": agreement.agreement_id,
        "service_name": agreement.service_name,
        "name": agreement.name,
        "status": agreement.status,
        "message": f"Rent Agreement {agreement.agreement_id} ({agreement.service_name}) status is now: {agreement.get_status_display().upper()}.",
    }

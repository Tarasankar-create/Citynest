from datetime import timedelta
import re
from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
from Inspection.models import InspectionSlot, InspectionStatus
from django.utils import timezone
from .utils import sanitize_user_input


def extract_contact_info(text):
    """Extracts phone number and email from text if present."""
    phone_match = re.search(r"(?:\+91[\-\s]?)?[6789]\d{9}", text)
    email_match = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", text)
    return {
        "mobile": phone_match.group(0) if phone_match else None,
        "email": email_match.group(0) if email_match else None,
    }


def handle_lead_capture(data, session=None):
    """
    Creates an Enquiry or Site Visit request directly from Chat.
    Includes mobile validation, input sanitization, and duplicate lead prevention.
    """
    raw_name = data.get("name") or (session.visitor_name if session else "CityNest Chat Visitor")
    name = sanitize_user_input(raw_name, max_length=150) or "CityNest Chat Visitor"
    raw_mobile = data.get("mobile") or (session.visitor_phone if session else "")
    email = data.get("email") or (session.visitor_email if session else "")
    listing_id = data.get("listing_id") or (session.context_data.get("listing_id") if session else None)
    enquiry_type_str = data.get("enquiry_type", "GENERAL").upper()
    enquiry_type = EnquiryType.VISIT if enquiry_type_str == "VISIT" else EnquiryType.GENERAL
    raw_message = data.get("message") or f"Inquiry initiated via CityNest Smart Assistant for listing {listing_id or 'general real estate'}."
    message = sanitize_user_input(raw_message, max_length=2000)

    # 1. Clean and validate Indian 10-digit mobile number
    clean_mobile = re.sub(r"[^\d]", "", str(raw_mobile))
    if clean_mobile.startswith("91") and len(clean_mobile) == 12:
        clean_mobile = clean_mobile[2:]

    if not clean_mobile or not re.match(r"^[6-9]\d{9}$", clean_mobile):
        return {
            "success": False,
            "error": "invalid_mobile",
            "reply": "Please share a valid 10-digit Indian mobile number (e.g., 9876543210) so our property coordinator can reach you.",
            "quick_replies": [],
        }
    mobile = clean_mobile

    # 2. Duplicate prevention (within 30 minutes)
    recent_cutoff = timezone.now() - timedelta(minutes=30)
    existing_enquiry = Enquiry.objects.filter(
        mobile=mobile,
        listing_id=listing_id,
        created_at__gte=recent_cutoff,
    ).first()

    chat_thread_id = None
    buyer_user = session.user if (session and session.user) else None

    if existing_enquiry:
        enquiry = existing_enquiry
        is_duplicate = True
    else:
        enquiry = Enquiry.objects.create(
            listing_id=listing_id,
            buyer=buyer_user,
            name=name,
            mobile=mobile,
            email=email or None,
            message=message,
            enquiry_type=enquiry_type,
            contact_type="chatbot",
            notes=f"Source: CityNest Chatbot (Session {session.session_id if session else 'Direct'})",
            status=EnquiryStatus.NEW,
        )
        is_duplicate = False

    # Bridge chatbot lead to PropertyChat thread
    if listing_id:
        try:
            from PropertyChat.services import initiate_or_send_chat_message
            from LoginAccess.models import Admin, UserRoles
            chat_buyer = buyer_user
            if not chat_buyer and mobile:
                clean_m = mobile[-10:] if len(mobile) >= 10 else mobile
                chat_buyer = Admin.objects.filter(mobile_number__endswith=clean_m).first()
                if not chat_buyer and name:
                    chat_buyer = Admin.objects.create_user(
                        name=name,
                        mobile_number=clean_m,
                        email=email or None,
                        role=UserRoles.BUYER,
                    )
            if chat_buyer:
                th, _, _ = initiate_or_send_chat_message(
                    buyer=chat_buyer,
                    property_id=listing_id,
                    custom_message=message,
                )
                chat_thread_id = th.thread_id
        except Exception:
            pass

    # If scheduled date is provided, book an InspectionSlot if slot is available
    inspection_id = None
    scheduled_datetime = data.get("scheduled_datetime")
    if scheduled_datetime and listing_id:
        try:
            # Check for conflicting slot within 45-minute inspection window
            has_conflict = InspectionSlot.objects.filter(
                listing_id=listing_id,
                scheduled_datetime__gte=scheduled_datetime - timedelta(minutes=45),
                scheduled_datetime__lte=scheduled_datetime + timedelta(minutes=45),
                status__in=[InspectionStatus.CONFIRMED, InspectionStatus.IN_PROGRESS],
            ).exists()

            if not has_conflict:
                auto_agent = None
                try:
                    from Inspection.services import assign_available_agent
                    auto_agent = assign_available_agent(listing_id=listing_id, scheduled_datetime=scheduled_datetime)
                except Exception:
                    pass

                slot = InspectionSlot.objects.create(
                    listing_id=listing_id,
                    agent=auto_agent,
                    buyer_name=name,
                    buyer_mobile=mobile,
                    scheduled_datetime=scheduled_datetime,
                    booking_source="BUYER",
                    status=InspectionStatus.PENDING,
                    remarks=f"Booked via Chatbot Session {session.session_id if session else ''}",
                )
                inspection_id = slot.id
        except Exception:
            pass

    # Update session visitor info
    if session:
        session.visitor_name = name
        session.visitor_phone = mobile
        if email:
            session.visitor_email = email
        session.save(update_fields=["visitor_name", "visitor_phone", "visitor_email", "updated_at"])

    if is_duplicate:
        reply = (
            f"Thank you, {name}! We already have your active inquiry (Ref: #ENQ-{enquiry.id}) in our queue. "
            f"Our property coordinator will connect with you at {mobile} shortly."
        )
    elif enquiry_type == EnquiryType.VISIT:
        reply = (
            f"Thank you, {name}! 🎉 Your site visit request (Ref: #ENQ-{enquiry.id}) "
            f"has been scheduled. Our property coordinator will call you at {mobile} to confirm the timings."
        )
    else:
        reply = (
            f"Thank you, {name}! 🎉 Your inquiry (Ref: #ENQ-{enquiry.id}) has been sent directly to the owner/agent. "
            f"You will receive a callback at {mobile} shortly."
        )

    return {
        "success": True,
        "duplicate": is_duplicate,
        "enquiry_id": enquiry.id,
        "inspection_id": inspection_id,
        "chat_thread_id": chat_thread_id,
        "reply": reply,
        "quick_replies": [
            {"label": "Calculate Home Loan EMI", "action": "calc_emi", "payload": {}},
            {"label": "Search More Properties", "action": "search_properties", "payload": {}},
            {"label": "Check Locality Price Trends", "action": "check_trends", "payload": {}},
        ],
    }

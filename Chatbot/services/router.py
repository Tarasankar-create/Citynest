import logging
import re
from Chatbot.models import ChatSession, ChatMessage
from .property_svc import search_properties
from .lead_svc import handle_lead_capture, extract_contact_info
from .trends_svc import get_locality_rates_and_trends, get_latest_real_estate_news
from .services_svc import search_service_providers
from .loan_svc import calculate_home_loan_emi
from .faq_svc import match_faq
from .ai_agent import query_llm_assistant
from .role_svc import detect_user_role, get_role_configuration, handle_role_specific_query
from .utils import sanitize_user_input

logger = logging.getLogger(__name__)


DEFAULT_GREETING = (
    "Hello! 👋 I'm **NestBot**, your CityNest real estate assistant.\n\n"
    "How can I help you today? You can:\n"
    "• 🔍 **Search Properties & Projects** (e.g., *'3 BHK flats in Patia'*)\n"
    "• 📅 **Book a Site Visit / Inspection**\n"
    "• 📊 **Check Locality Price Trends & Rates**\n"
    "• 💰 **Calculate Home Loan EMI**\n"
    "• 🛠️ **Find Verified Home Services & Venues**\n"
    "• 💡 **Ask Real Estate FAQs & Guidelines**"
)

DEFAULT_QUICK_REPLIES = [
    {"label": "🔍 3 BHK in Patia", "action": "search_properties", "payload": {"query": "3 BHK in Patia"}},
    {"label": "📊 Locality Price Trends", "action": "check_trends", "payload": {"locality": "Patia"}},
    {"label": "💰 Calculate Loan EMI", "action": "calc_emi", "payload": {}},
    {"label": "🛠️ Find Home Services", "action": "search_services", "payload": {}},
    {"label": "📰 Latest News", "action": "latest_news", "payload": {}},
]


def classify_intent(text, action=None, context=None):
    """
    Classifies the user intent into one of:
    - greeting
    - property_search
    - site_visit
    - lead_capture
    - price_trends
    - news
    - service_booking
    - loan_calculator
    - faq
    - general
    """
    if action:
        action_map = {
            "search_properties": "property_search",
            "search_projects": "property_search",
            "book_visit": "site_visit",
            "check_trends": "price_trends",
            "city_overview": "price_trends",
            "latest_news": "news",
            "search_services": "service_booking",
            "calc_emi": "loan_calculator",
            "apply_loan": "loan_calculator",
            "view_plans": "faq",
            "faq": "faq",
            "contact_support": "faq",
            "request_callback": "site_visit",
        }
        if action in action_map:
            return action_map[action]

    lowered = text.lower().strip()

    # Greetings
    if re.match(r"^(hi|hello|hey|hola|namaste|good\s*(?:morning|afternoon|evening)|help)$", lowered):
        return "greeting"

    # Loan / EMI
    if any(k in lowered for k in ["emi", "home loan", "interest rate", "calculate emi", "loan amount", "tenure"]):
        return "loan_calculator"

    # News
    if any(k in lowered for k in ["news", "article", "market news", "press release"]):
        return "news"

    # Rates & Trends
    if any(k in lowered for k in ["trend", "price per sqft", "price/sqft", "growth rate", "rates in", "price trend", "average rate"]):
        return "price_trends"

    # Services / Venues
    if any(k in lowered for k in [
        "electrician", "plumber", "painter", "painting", "interior", "architect",
        "mandap", "banquet", "pest control", "carpenter", "catering", "event hall"
    ]):
        return "service_booking"

    # Site Visit / Lead
    if any(k in lowered for k in ["visit", "schedule inspection", "book site", "call me", "callback", "book appointment", "contact owner"]):
        return "site_visit"

    # Check FAQ / Guidelines
    faq_match = match_faq(text)
    if faq_match:
        return "faq"

    # Property Search
    if any(k in lowered for k in [
        "bhk", "flat", "apartment", "villa", "plot", "land", "house", "duplex",
        "buy", "rent", "lease", "sale", "commercial", "shop", "office", "patia",
        "nayapalli", "chandrasekharpur", "saheed nagar", "property", "properties", "project",
        "budget", "lakh", "lakhs", "lac", "lacs", "crore", "crores", "cr"
    ]):
        return "property_search"

    if context and context.get("last_search_criteria"):
        if any(k in lowered for k in ["filter", "reset", "clear", "under", "below", "more", "cheaper", "upto", "within", "price"]):
            return "property_search"

    return "general"


def process_chat_message(text, session_id=None, user=None, context=None, action=None, action_payload=None):
    """
    Main dispatch function: handles message processing, executes appropriate service,
    persists history, and returns structured JSON response.
    """
    context = context or {}
    action_payload = action_payload or {}
    text = sanitize_user_input(text, max_length=2000)

    # 1. Retrieve or create Session
    if session_id:
        session, _ = ChatSession.objects.get_or_create(session_id=session_id)
        # Prevent cross-user session hijacking: if session is owned by another user, fork safely
        if session.user and user and user.is_authenticated and session.user != user:
            session = ChatSession.objects.create(
                user=user,
                visitor_name=getattr(user, "name", "") or "",
            )
    else:
        session = ChatSession.objects.create(
            user=user if (user and user.is_authenticated) else None,
            visitor_name=getattr(user, "name", "") if (user and user.is_authenticated) else "",
        )

    if user and user.is_authenticated and not session.user:
        session.user = user
        if not session.visitor_name and getattr(user, "name", None):
            session.visitor_name = user.name
        session.save(update_fields=["user", "visitor_name", "updated_at"])

    # Merge incoming context into session
    if context:
        session.context_data.update(context)
        session.save(update_fields=["context_data", "updated_at"])

    # Check if contact information was provided in the text (e.g. "my number is 9876543210")
    contacts = extract_contact_info(text)
    if contacts["mobile"]:
        session.visitor_phone = contacts["mobile"]
    if contacts["email"]:
        session.visitor_email = contacts["email"]
    session.save(update_fields=["visitor_phone", "visitor_email", "updated_at"])

    # Save User's incoming message
    ChatMessage.objects.create(
        session=session,
        sender=ChatMessage.SENDER_USER,
        text=text,
        payload={"action": action, "action_payload": action_payload, "context": context},
    )

    # Detect user role (BUYER, OWNER, BUILDER, BUILDER_AGENT, SERVICE_PROVIDER)
    role = detect_user_role(user=user, context=session.context_data)

    reply = ""
    payload_data = {}
    quick_replies = []
    intent = "general"

    try:
        # Check role-specific workflows first
        role_res = handle_role_specific_query(
            text,
            user=user,
            role=role,
            action=action,
            action_payload=action_payload,
        )
        if role_res.get("handled"):
            reply = role_res["reply"]
            payload_data = role_res.get("data", {})
            quick_replies = role_res.get("quick_replies", [])
            intent = f"{role.lower()}_assistant"
        else:
            # 2. Determine Intent
            intent = classify_intent(text, action=action, context=session.context_data)

            # 3. Route according to Intent
            if intent == "greeting":
                role_cfg = get_role_configuration(role, user=user)
                reply = role_cfg["greeting"]
                quick_replies = role_cfg["quick_replies"]

            elif intent == "property_search":
                search_query = action_payload.get("query") or text
                res = search_properties(search_query, context=session.context_data)
                reply = res["summary"]
                payload_data = {"properties": res["properties"], "criteria": res["criteria"]}
                quick_replies = res["quick_replies"]
                # Save criteria into session context for multi-turn conversational filtering
                session.context_data["last_search_criteria"] = res["criteria"]
                session.save(update_fields=["context_data", "updated_at"])

            elif intent in ["site_visit", "lead_capture"]:
                lead_data = {
                    "name": action_payload.get("name") or session.visitor_name or "Visitor",
                    "mobile": action_payload.get("mobile") or contacts["mobile"] or session.visitor_phone,
                    "email": action_payload.get("email") or contacts["email"] or session.visitor_email,
                    "listing_id": action_payload.get("id") or session.context_data.get("listing_id"),
                    "enquiry_type": "VISIT" if intent == "site_visit" else "GENERAL",
                    "message": text,
                }
                res = handle_lead_capture(lead_data, session=session)
                reply = res["reply"]
                payload_data = {"enquiry_id": res.get("enquiry_id"), "success": res.get("success")}
                quick_replies = res.get("quick_replies", DEFAULT_QUICK_REPLIES)

            elif intent == "price_trends":
                locality = action_payload.get("locality")
                if not locality:
                    # Check if locality mentioned in text
                    for loc in ["Patia", "Nayapalli", "Chandrasekharpur", "Saheed Nagar", "Khandagiri", "Cuttack", "Bhubaneswar"]:
                        if loc.lower() in text.lower():
                            locality = loc
                            break
                res = get_locality_rates_and_trends(locality)
                reply = res["reply"]
                payload_data = {k: v for k, v in res.items() if k not in ["reply", "quick_replies"]}
                quick_replies = res["quick_replies"]

            elif intent == "news":
                res = get_latest_real_estate_news(limit=3)
                reply = res["reply"]
                payload_data = {"news": res.get("news", [])}
                quick_replies = res["quick_replies"]

            elif intent == "service_booking":
                service_query = action_payload.get("query") or text
                res = search_service_providers(service_query)
                reply = res["reply"]
                payload_data = {"providers": res["providers"]}
                quick_replies = res["quick_replies"]

            elif intent == "loan_calculator":
                principal_override = action_payload.get("price") or action_payload.get("amount")
                res = calculate_home_loan_emi(text, principal_override=principal_override)
                reply = res["reply"]
                payload_data = {"calculation": res["calculation"]}
                quick_replies = res["quick_replies"]

            elif intent == "faq":
                faq_res = match_faq(text)
                if faq_res:
                    reply = faq_res["reply"]
                    quick_replies = faq_res["quick_replies"]
                else:
                    reply = (
                        "CityNest offers complete end-to-end real estate assistance. "
                        "You can search verified listings, view price trends, book site inspections, or calculate home loan EMIs."
                    )
                    quick_replies = DEFAULT_QUICK_REPLIES

            else:
                # General / Open-ended query: Try LLM first if configured
                llm_reply = query_llm_assistant(text, context_data=session.context_data)
                if llm_reply:
                    reply = llm_reply
                    intent = "ai_assisted"
                else:
                    reply = (
                        "I'm here to help you find properties, compare rates, book inspections, "
                        "or connect with verified service providers. What would you like to explore?"
                    )
                quick_replies = DEFAULT_QUICK_REPLIES

    except Exception as exc:
        logger.exception("Unexpected error in chatbot processing: %s", exc)
        reply = (
            "I encountered a temporary hiccup while processing your request. "
            "Please try rephrasing, or explore verified properties, home loans, and price trends below."
        )
        intent = "error_fallback"
        payload_data = {"error": "internal_service_error"}
        quick_replies = DEFAULT_QUICK_REPLIES

    # 4. Save Bot's response to History
    bot_message = ChatMessage.objects.create(
        session=session,
        sender=ChatMessage.SENDER_BOT,
        text=reply,
        intent=intent,
        payload={"data": payload_data, "quick_replies": quick_replies},
    )

    return {
        "session_id": session.session_id,
        "message_id": bot_message.id,
        "reply": reply,
        "intent": intent,
        "data": payload_data,
        "quick_replies": quick_replies,
    }

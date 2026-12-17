import logging
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from Listings.models import PropertyListing
from Builder.models import BuilderProject
from LoginAccess.models import Admin, InAppNotification, NotificationType
from .models import PropertyChatThread, PropertyChatMessage

logger = logging.getLogger(__name__)


def resolve_property_and_seller(property_id):
    """
    Finds either PropertyListing (LST...) or BuilderProject (PRJ...) and resolves:
    - property instance
    - property_type ('LISTING' or 'PROJECT')
    - seller Admin user
    - seller_role ('OWNER', 'BUILDER', or 'BUILDER_AGENT')
    - metadata dict (title, price, image, city, locality, seller_name, seller_phone)
    """
    prop_id = str(property_id or "").strip()
    if not prop_id:
        raise ValidationError({"property_id": "Property ID is required."})

    # 1. Try PropertyListing first
    listing = PropertyListing.objects.filter(
        Q(listing_id__iexact=prop_id) | Q(listing_id=prop_id)
    ).first()

    if listing:
        seller_user_id = str(getattr(listing, "user", "") or "").strip()
        seller = Admin.objects.filter(user_id=seller_user_id).first()
        if not seller and seller_user_id.isdigit():
            seller = Admin.objects.filter(pk=int(seller_user_id)).first()
        if not seller and seller_user_id:
            seller = Admin.objects.filter(Q(email__iexact=seller_user_id) | Q(mobile_number=seller_user_id)).first()

        # Determine seller role
        seller_role = "OWNER"
        if seller:
            role_norm = str(seller.role or "").strip().upper()
            if role_norm in ("BUILDER_AGENT", "AGENT"):
                seller_role = "BUILDER_AGENT"
            elif role_norm == "BUILDER":
                seller_role = "BUILDER"
            elif role_norm == "OWNER":
                seller_role = "OWNER"
            elif seller_user_id.startswith("BA"):
                seller_role = "BUILDER_AGENT"
            elif seller_user_id.startswith("BL"):
                seller_role = "BUILDER"
            else:
                seller_role = "OWNER"
        elif seller_user_id.startswith("BA"):
            seller_role = "BUILDER_AGENT"
        elif seller_user_id.startswith("BL"):
            seller_role = "BUILDER"

        # Resolve primary image
        img_url = ""
        first_media = listing.media_files.first() if hasattr(listing, "media_files") else None
        if first_media and first_media.image:
            try:
                img_url = first_media.image.url
            except Exception:
                img_url = str(first_media.image)

        price_str = ""
        if listing.property_price:
            unit = getattr(listing, "price_unit", "") or ""
            price_str = f"₹ {listing.property_price:,.0f} {unit}".strip()

        # Check availability status (SOLD, RENTED, AVAILABLE)
        avail_raw = str(getattr(listing, "availability_status", None) or getattr(listing, "property_status", "available") or "available").lower()
        is_available = True
        closed_reason = ""
        if avail_raw in ("sold", "rented"):
            is_available = False
            closed_reason = f"This property has been marked as {avail_raw.upper()}. Inquiries and messaging are closed."
        elif not getattr(listing, "is_active", True) or str(getattr(listing, "moderation_status", "")).lower() not in ("approved", ""):
            is_available = False
            closed_reason = "This property listing is currently inactive or pending moderation."

        return {
            "instance": listing,
            "property_id": listing.listing_id,
            "property_type": PropertyChatThread.PROPERTY_TYPE_LISTING,
            "seller": seller,
            "seller_role": seller_role,
            "property_title": listing.listing_title or f"Property {listing.listing_id}",
            "property_price": price_str,
            "property_image": img_url,
            "property_city": listing.city or "",
            "property_locality": listing.locality or "",
            "seller_name": getattr(seller, "name", "") or getattr(listing, "owner_name", "Property Owner"),
            "seller_phone": getattr(seller, "mobile_number", "") or getattr(listing, "owner_phone", ""),
            "share_mobile_number": bool(getattr(listing, "share_mobile_number", False)),
            "is_available": is_available,
            "availability_status": avail_raw.upper(),
            "closed_reason": closed_reason,
        }

    # 2. Try BuilderProject
    project = BuilderProject.objects.filter(
        Q(project_id__iexact=prop_id) | Q(project_id=prop_id)
    ).select_related("builder").first()

    if project:
        seller = project.builder
        if not seller and getattr(project, "builder_id", None):
            seller = Admin.objects.filter(pk=project.builder_id).first()

        seller_role = "BUILDER"
        if seller and str(seller.role).upper() in ("BUILDER_AGENT", "AGENT"):
            seller_role = "BUILDER_AGENT"

        img_url = ""
        first_media = project.media_files.first() if hasattr(project, "media_files") else None
        if first_media and getattr(first_media, "image", None):
            try:
                img_url = first_media.image.url
            except Exception:
                img_url = str(first_media.image)

        price_str = ""
        min_p = getattr(project, "min_price", None)
        max_p = getattr(project, "max_price", None)
        if min_p and max_p:
            price_str = f"₹ {min_p:,.0f} - {max_p:,.0f}"
        elif min_p:
            price_str = f"From ₹ {min_p:,.0f}"

        # Check project lifecycle status
        is_available = True
        closed_reason = ""
        if not getattr(project, "is_active", True) or str(getattr(project, "moderation_status", "")).lower() not in ("approved", ""):
            is_available = False
            closed_reason = "This project is currently inactive or pending moderation."

        return {
            "instance": project,
            "property_id": project.project_id,
            "property_type": PropertyChatThread.PROPERTY_TYPE_PROJECT,
            "seller": seller,
            "seller_role": seller_role,
            "property_title": project.project_name or f"Project {project.project_id}",
            "property_price": price_str,
            "property_image": img_url,
            "property_city": getattr(project, "city", ""),
            "property_locality": getattr(project, "locality", ""),
            "seller_name": getattr(seller, "name", "Project Developer"),
            "seller_phone": getattr(seller, "mobile_number", ""),
            "share_mobile_number": False,
            "is_available": is_available,
            "availability_status": "AVAILABLE" if is_available else "INACTIVE",
            "closed_reason": closed_reason,
        }

    raise ValidationError({"property_id": f"Property or Project with ID '{prop_id}' was not found."})


def build_dynamic_greeting_message(buyer, prop_meta):
    """
    Generates dynamic contextual initial inquiry message:
    'Hi, I am {Buyer Name}. I am interested in your property "{Title}" (Ref: {ID}) in {Locality, City}. Could you please share more details?'
    """
    buyer_name = getattr(buyer, "name", None) or "Buyer"
    title = prop_meta.get("property_title") or prop_meta.get("property_id")
    ref_id = prop_meta.get("property_id")
    loc = prop_meta.get("property_locality") or ""
    city = prop_meta.get("property_city") or ""
    location_parts = [p for p in [loc, city] if p]
    location_str = f" in {', '.join(location_parts)}" if location_parts else ""

    return (
        f"Hi, I am {buyer_name}. I am interested in your property \"{title}\" (Ref: {ref_id}){location_str}. "
        f"Could you please share more details and site visit availability?"
    )


@transaction.atomic
def initiate_or_send_chat_message(buyer, property_id, custom_message=None, attachment_url=""):
    """
    Main entry point when a buyer clicks 'Send Message' on any property/project:
    1. Reopens or creates PropertyChatThread.
    2. Sends initial dynamic greeting or buyer custom message.
    3. Dispatches InAppNotification to the property seller.
    """
    prop_meta = resolve_property_and_seller(property_id)
    if not prop_meta.get("is_available", True):
        raise ValidationError({"detail": prop_meta.get("closed_reason") or "This property is closed for inquiries."})

    seller = prop_meta["seller"]
    resolved_prop_id = prop_meta["property_id"]

    if not seller:
        raise ValidationError({"detail": "This property's seller account is not currently available for messaging."})

    if seller and seller.pk == buyer.pk:
        raise ValidationError({"detail": "You cannot initiate a chat on your own property listing."})

    # Look for existing thread between this buyer and property
    thread = PropertyChatThread.objects.filter(
        property_id=resolved_prop_id,
        buyer=buyer,
    ).first()

    is_new_thread = False
    if not thread:
        is_new_thread = True
        thread = PropertyChatThread.objects.create(
            property_id=resolved_prop_id,
            property_type=prop_meta["property_type"],
            buyer=buyer,
            seller=seller,
            seller_role=prop_meta["seller_role"],
            property_title=prop_meta["property_title"],
            property_price=prop_meta["property_price"],
            property_image=prop_meta["property_image"],
            property_city=prop_meta["property_city"],
            property_locality=prop_meta["property_locality"],
            buyer_name=getattr(buyer, "name", "") or "",
            buyer_phone=getattr(buyer, "mobile_number", "") or "",
            buyer_email=getattr(buyer, "email", "") or "",
            seller_name=prop_meta.get("seller_name", "") or "",
            seller_phone=prop_meta.get("seller_phone", "") or "",
            seller_contact_shared=bool(prop_meta.get("share_mobile_number", False)),
            status=PropertyChatThread.STATUS_ACTIVE,
        )
    else:
        if thread.status == PropertyChatThread.STATUS_BLOCKED:
            raise ValidationError({"detail": "This conversation is blocked. Messages cannot be sent."})
        # Re-activate thread if archived
        if thread.status != PropertyChatThread.STATUS_ACTIVE:
            thread.status = PropertyChatThread.STATUS_ACTIVE

    # Determine message text
    is_system_generated = False
    clean_custom = (custom_message or "").strip()
    if clean_custom:
        msg_text = clean_custom
    else:
        msg_text = build_dynamic_greeting_message(buyer, prop_meta)
        is_system_generated = True

    # Create message
    now = timezone.now()
    message = PropertyChatMessage.objects.create(
        thread=thread,
        sender=buyer,
        sender_role="BUYER",
        text=msg_text,
        is_system_generated=is_system_generated,
        attachment_url=attachment_url or "",
        is_read=False,
    )

    # Update thread stats and restore if previously deleted
    thread.buyer_deleted = False
    thread.seller_deleted = False
    thread.last_message_text = msg_text
    thread.last_message_sender = buyer
    thread.last_message_at = now
    thread.save(update_fields=[
        "status", "last_message_text", "last_message_sender", "last_message_at", "updated_at",
        "buyer_deleted", "seller_deleted"
    ])

    # Send InAppNotification to Seller
    try:
        buyer_display = getattr(buyer, "name", None) or "An interested buyer"
        title_snippet = prop_meta["property_title"][:40]
        InAppNotification.send_notification(
            recipient=seller,
            title=f"New Chat Inquiry on {title_snippet}",
            message=f"{buyer_display} sent a message: \"{msg_text[:100]}\"",
            notification_type=getattr(NotificationType, "CHAT", NotificationType.LEAD),
            action_url=f"/my-chat?thread_id={thread.thread_id}&property_id={thread.property_id}&tab=selling",
            send_push=True,
        )
    except Exception as e:
        logger.warning("Failed to dispatch in-app notification: %s", e)

    return thread, message, is_new_thread


def is_user_authorized_for_thread(thread, user):
    """
    Checks if user is authorized to view or reply to this thread.
    Returns (is_authorized, role_string).
    Supports:
    - Thread Buyer
    - Thread Seller (Owner, Builder)
    - Admin / Superuser
    - Assigned Builder Agent on Project lead
    - Assigned City Nest Agent on Listing enquiry
    """
    if not user or not user.is_authenticated:
        return False, None

    if user.pk == thread.buyer_id:
        return True, "BUYER"

    if user.pk == thread.seller_id:
        return True, thread.seller_role or "OWNER"

    if getattr(user, "is_superuser", False) or getattr(user, "is_admin", False) or str(getattr(user, "role", "")).upper() == "ADMIN":
        return True, "ADMIN"

    # Check assigned agent delegation on project
    if thread.property_type == PropertyChatThread.PROPERTY_TYPE_PROJECT:
        try:
            from Builder.models import BuilderLead
            has_assigned_agent = BuilderLead.objects.filter(
                project__project_id=thread.property_id,
                assigned_agent=user,
            ).filter(Q(buyer=thread.buyer) | Q(mobile=thread.buyer_phone)).exists()
            if has_assigned_agent:
                return True, "BUILDER_AGENT"
        except Exception:
            pass

    # Check assigned agent delegation on listing
    if thread.property_type == PropertyChatThread.PROPERTY_TYPE_LISTING:
        try:
            from Enquiry.models import Enquiry
            has_assigned_enquiry = Enquiry.objects.filter(
                listing_id=thread.property_id,
                assigned_agent=user,
            ).filter(Q(buyer=thread.buyer) | Q(mobile=thread.buyer_phone)).exists()
            if has_assigned_enquiry:
                return True, "AGENT"
        except Exception:
            pass

    return False, None


@transaction.atomic
def reply_to_thread(thread, sender, text, attachment_url=""):
    """
    Sends a follow-up reply in an existing thread.
    Can be sent by Buyer, Owner, Builder, or assigned Agent.
    """
    clean_text = (text or "").strip()
    if not clean_text and not attachment_url:
        raise ValidationError({"message": "Message text or attachment is required."})

    # Check thread status
    if thread.status == PropertyChatThread.STATUS_BLOCKED:
        raise ValidationError({"detail": "This conversation is blocked. Messages cannot be sent."})

    # Check property availability
    try:
        prop_meta = resolve_property_and_seller(thread.property_id)
        if not prop_meta.get("is_available", True):
            raise ValidationError({"detail": prop_meta.get("closed_reason") or "This property is closed for inquiries."})
    except ValidationError:
        raise
    except Exception:
        pass

    # Authorize sender
    is_auth, resolved_role = is_user_authorized_for_thread(thread, sender)
    if not is_auth:
        raise ValidationError({"detail": "You are not a participant in this conversation thread."})

    if resolved_role == "BUYER":
        sender_role = "BUYER"
        recipient = thread.seller
    else:
        sender_role = resolved_role or thread.seller_role or "OWNER"
        recipient = thread.buyer

    now = timezone.now()
    message = PropertyChatMessage.objects.create(
        thread=thread,
        sender=sender,
        sender_role=sender_role,
        text=clean_text,
        is_system_generated=False,
        attachment_url=attachment_url or "",
        is_read=False,
    )

    thread.buyer_deleted = False
    thread.seller_deleted = False
    thread.last_message_text = clean_text
    thread.last_message_sender = sender
    thread.last_message_at = now
    if thread.status == PropertyChatThread.STATUS_ARCHIVED:
        thread.status = PropertyChatThread.STATUS_ACTIVE
    thread.save(update_fields=[
        "status", "last_message_text", "last_message_sender", "last_message_at", "updated_at",
        "buyer_deleted", "seller_deleted"
    ])

    # Notify recipient
    try:
        sender_display = getattr(sender, "name", None) or sender_role.title()
        title_snippet = (thread.property_title or thread.property_id)[:40]
        recip_tab = "buying" if recipient == thread.buyer else "selling"
        InAppNotification.send_notification(
            recipient=recipient,
            title=f"New message from {sender_display} on {title_snippet}",
            message=clean_text[:100],
            notification_type=getattr(NotificationType, "CHAT", NotificationType.LEAD),
            action_url=f"/my-chat?thread_id={thread.thread_id}&property_id={thread.property_id}&tab={recip_tab}",
            send_push=True,
        )
    except Exception as e:
        logger.warning("Failed to dispatch in-app notification: %s", e)

    return message


def mark_thread_messages_as_read(thread, user):
    """
    Marks all unread messages received by the user in this thread as read.
    """
    unread_qs = thread.chat_messages.filter(is_read=False).exclude(sender=user)
    updated_count = unread_qs.update(is_read=True, read_at=timezone.now())
    return updated_count


def get_user_chat_overview_property_wise(user, tab=None, property_id=None):
    """
    High-performance Property-Wise chat aggregation.
    Supports ?tab=buying or ?tab=selling.
    Auto-detects active role:
    - BUYER -> defaults to 'buying'
    - OWNER / BUILDER / BUILDER_AGENT -> defaults to 'selling'
    """
    user_role = getattr(user, "role", "BUYER")

    # Determine tab
    clean_tab = str(tab or "").strip().lower()
    if clean_tab in ("buying", "buy", "buyer"):
        mode = "buying"
    elif clean_tab in ("selling", "sell", "owner", "builder", "builder_agent", "leads"):
        mode = "selling"
    else:
        # Default based on user role
        if user_role in ("OWNER", "BUILDER", "BUILDER_AGENT", "CITY_NEST_AGENT"):
            mode = "selling"
        else:
            mode = "buying"

    if mode == "buying":
        threads_qs = PropertyChatThread.objects.filter(buyer=user)
    else:
        # Seller mode: Owner, Builder, Builder Agent
        # Include threads where seller=user OR listing belongs to user OR user is assigned agent
        user_id_str = getattr(user, "user_id", "") or str(user.pk)
        owned_listing_ids = list(PropertyListing.objects.filter(user=user_id_str).values_list("listing_id", flat=True))
        owned_project_ids = list(BuilderProject.objects.filter(builder=user).values_list("project_id", flat=True))
        managed_props = set(owned_listing_ids + owned_project_ids)

        agent_prop_filter = Q()
        try:
            from Builder.models import BuilderLead
            from Enquiry.models import Enquiry
            agent_lead_pids = list(BuilderLead.objects.filter(assigned_agent=user, project__isnull=False).values_list("project__project_id", flat=True))
            agent_enq_lids = list(Enquiry.objects.filter(assigned_agent=user, listing_id__isnull=False).values_list("listing_id", flat=True))
            all_agent_props = set(agent_lead_pids + agent_enq_lids)
            if all_agent_props:
                agent_prop_filter = Q(property_id__in=all_agent_props)
        except Exception:
            pass

        threads_qs = PropertyChatThread.objects.filter(
            Q(seller=user) | Q(property_id__in=managed_props) | agent_prop_filter
        )

    if property_id:
        threads_qs = threads_qs.filter(property_id__iexact=str(property_id).strip())

    threads_qs = threads_qs.select_related("buyer", "seller", "last_message_sender").order_by("-updated_at")

    # Group threads property-wise
    properties_map = {}
    total_unread_all = 0

    for thread in threads_qs:
        # Check if thread is locally deleted for this user
        is_buyer = (user.pk == thread.buyer_id)
        if is_buyer and thread.buyer_deleted:
            # If buyer deleted this thread and no new message arrived after deletion, hide it
            if not thread.buyer_cleared_at or thread.last_message_at <= thread.buyer_cleared_at:
                continue
        elif not is_buyer and thread.seller_deleted:
            # If seller deleted this thread and no new message arrived after deletion, hide it
            if not thread.seller_cleared_at or thread.last_message_at <= thread.seller_cleared_at:
                continue

        # Calculate unread count for this user in this thread (excluding cleared messages)
        unread_qs = thread.chat_messages.filter(is_read=False).exclude(sender=user)
        if is_buyer and thread.buyer_cleared_at:
            unread_qs = unread_qs.filter(created_at__gt=thread.buyer_cleared_at)
        elif not is_buyer and thread.seller_cleared_at:
            unread_qs = unread_qs.filter(created_at__gt=thread.seller_cleared_at)
        unread_count = unread_qs.count()
        total_unread_all += unread_count

        pid = thread.property_id
        if pid not in properties_map:
            properties_map[pid] = {
                "property_id": thread.property_id,
                "property_type": thread.property_type,
                "property_title": thread.property_title or f"Property #{thread.property_id}",
                "property_price": thread.property_price,
                "property_image": thread.property_image,
                "city": thread.property_city,
                "locality": thread.property_locality,
                "seller_role": thread.seller_role,
                "seller_name": thread.seller_name,
                "total_unread": 0,
                "total_threads": 0,
                "latest_activity": thread.updated_at.isoformat(),
                "threads": [],
            }

        prop_node = properties_map[pid]
        prop_node["total_unread"] += unread_count
        prop_node["total_threads"] += 1

        # Build thread card
        last_sender = thread.last_message_sender
        last_sender_is_me = (last_sender.pk == user.pk) if last_sender else False

        # Determine last message text (mask if cleared and no new messages)
        last_msg_display = thread.last_message_text
        if is_buyer and thread.buyer_cleared_at and thread.last_message_at <= thread.buyer_cleared_at:
            last_msg_display = ""
        elif not is_buyer and thread.seller_cleared_at and thread.last_message_at <= thread.seller_cleared_at:
            last_msg_display = ""

        thread_card = {
            "thread_id": thread.thread_id,
            "status": thread.status,
            "unread_count": unread_count,
            "created_at": thread.created_at.isoformat(),
            "updated_at": thread.updated_at.isoformat(),
            "last_message": {
                "text": last_msg_display,
                "is_me": last_sender_is_me,
                "sender_id": last_sender.pk if last_sender else None,
                "sender_name": getattr(last_sender, "name", "") if last_sender else "",
                "created_at": thread.last_message_at.isoformat() if thread.last_message_at else thread.updated_at.isoformat(),
            },
            # Counterpart details
            "buyer": {
                "id": thread.buyer.pk,
                "user_id": getattr(thread.buyer, "user_id", ""),
                "name": thread.buyer_name or getattr(thread.buyer, "name", "Buyer"),
                "phone": thread.buyer_phone or getattr(thread.buyer, "mobile_number", ""),
                "email": thread.buyer_email or getattr(thread.buyer, "email", ""),
            },
            "seller": {
                "id": thread.seller.pk,
                "user_id": getattr(thread.seller, "user_id", ""),
                "name": thread.seller_name or getattr(thread.seller, "name", "Seller"),
                "role": thread.seller_role,
                "role_label": thread.seller_role.replace("_", " ").title(),
                "phone": thread.seller_phone or getattr(thread.seller, "mobile_number", ""),
            },
        }
        prop_node["threads"].append(thread_card)

    return {
        "user_role": user_role,
        "active_tab": mode,
        "total_unread_count": total_unread_all,
        "properties_count": len(properties_map),
        "properties": list(properties_map.values()),
    }


def mask_phone_number(phone_str):
    """
    Masks a phone number: e.g. '9876543210' -> '+91 98*****210'.
    Preserves first 2 and last 3 digits.
    """
    import re
    digits = re.sub(r"[^\d]", "", str(phone_str or ""))
    if not digits:
        return ""
    if len(digits) < 7:
        return "+91 ********"
    short_digits = digits[-10:] if len(digits) >= 10 else digits
    prefix = short_digits[:2]
    suffix = short_digits[-3:]
    return f"+91 {prefix}*****{suffix}"


def mask_email_address(email_str):
    """
    Masks an email address: e.g. 'suresh.owner@example.com' -> 'su***@example.com'.
    """
    email = str(email_str or "").strip()
    if not email:
        return ""
    if "@" not in email:
        return "****"
    name_part, domain_part = email.split("@", 1)
    if len(name_part) <= 2:
        masked_name = name_part[0] + "***"
    else:
        masked_name = name_part[:2] + "***" + name_part[-1]
    return f"{masked_name}@{domain_part}"


@transaction.atomic
def share_thread_contact(thread, user):
    """
    Explicitly shares verified contact information with the counterpart in the thread.
    Unmasks phone number and email for the counterpart and creates a system notice message.
    """
    is_auth, resolved_role = is_user_authorized_for_thread(thread, user)
    if not is_auth:
        raise ValidationError({"detail": "You are not authorized for this conversation thread."})

    is_buyer = (resolved_role == "BUYER")
    if is_buyer:
        if thread.buyer_contact_shared:
            return thread, "Contact details are already shared."
        thread.buyer_contact_shared = True
        sharer_name = thread.buyer_name or getattr(user, "name", "Buyer")
        sharer_phone = thread.buyer_phone or getattr(user, "mobile_number", "")
        recipient = thread.seller
    else:
        if thread.seller_contact_shared:
            return thread, "Contact details are already shared."
        thread.seller_contact_shared = True
        sharer_name = thread.seller_name or getattr(user, "name", "Seller")
        sharer_phone = thread.seller_phone or getattr(user, "mobile_number", "")
        recipient = thread.buyer

    thread.save(update_fields=["buyer_contact_shared", "seller_contact_shared", "updated_at"])

    # Create in-chat system notice
    sys_text = f"📞 {sharer_name} has shared their verified contact number: {sharer_phone}."
    now = timezone.now()
    PropertyChatMessage.objects.create(
        thread=thread,
        sender=user,
        sender_role="SYSTEM",
        text=sys_text,
        is_system_generated=True,
        is_read=False,
    )
    thread.last_message_text = sys_text
    thread.last_message_sender = user
    thread.last_message_at = now
    thread.save(update_fields=["last_message_text", "last_message_sender", "last_message_at", "updated_at"])

    # Notify counterpart
    try:
        title_snippet = (thread.property_title or thread.property_id)[:40]
        recip_tab = "buying" if recipient == thread.buyer else "selling"
        InAppNotification.send_notification(
            recipient=recipient,
            title=f"Contact Shared on {title_snippet}",
            message=f"{sharer_name} shared their phone number: {sharer_phone}",
            notification_type=getattr(NotificationType, "CHAT", NotificationType.LEAD),
            action_url=f"/my-chat?thread_id={thread.thread_id}&property_id={thread.property_id}&tab={recip_tab}",
            send_push=True,
        )
    except Exception as e:
        logger.warning("Failed to dispatch in-app notification: %s", e)

    return thread, "Contact details shared successfully."


def record_user_presence(user):
    """
    Records that a user is actively online.
    Caches presence status for 120 seconds and last_seen for 30 days.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return
    import time
    from django.core.cache import cache
    now_ts = time.time()
    cache.set(f"user_presence_online:{user.id}", now_ts, timeout=120)
    cache.set(f"user_presence_last_seen:{user.id}", now_ts, timeout=60 * 60 * 24 * 30)


def get_user_presence(user):
    """
    Computes online status and human-friendly 'last seen' string for a user.
    Returns:
    {
        "is_online": bool,
        "status_text": "Online" | "Active just now" | "Last seen 5m ago" | "Last seen yesterday" | "Offline",
        "last_seen_at": ISO8601 string or None
    }
    """
    if not user:
        return {"is_online": False, "status_text": "Offline", "last_seen_at": None}

    import time
    from datetime import datetime
    from django.core.cache import cache
    from django.utils import timezone

    online_ts = cache.get(f"user_presence_online:{user.id}")
    if online_ts and (time.time() - online_ts < 120):
        return {
            "is_online": True,
            "status_text": "Online",
            "last_seen_at": timezone.now().isoformat(),
        }

    last_seen_ts = cache.get(f"user_presence_last_seen:{user.id}")
    if not last_seen_ts and getattr(user, "last_login", None):
        last_seen_ts = user.last_login.timestamp()

    if not last_seen_ts:
        return {"is_online": False, "status_text": "Offline", "last_seen_at": None}

    diff_sec = int(time.time() - last_seen_ts)
    if diff_sec < 60:
        status_text = "Active just now"
    elif diff_sec < 3600:
        status_text = f"Last seen {diff_sec // 60}m ago"
    elif diff_sec < 86400:
        status_text = f"Last seen {diff_sec // 3600}h ago"
    elif diff_sec < 172800:
        status_text = "Last seen yesterday"
    else:
        status_text = f"Last seen {diff_sec // 86400}d ago"

    dt_iso = datetime.fromtimestamp(last_seen_ts, tz=timezone.get_current_timezone()).isoformat()
    return {
        "is_online": False,
        "status_text": status_text,
        "last_seen_at": dt_iso,
    }


# ==============================================================================
# QUICK REPLIES / CANNED RESPONSE CATALOG
# ==============================================================================

QUICK_REPLIES_BUYER = [
    {"id": "price_neg", "category": "Pricing", "text": "Is the price negotiable?"},
    {"id": "visit_avail", "category": "Site Visit", "text": "Can we schedule a site visit this weekend?"},
    {"id": "avail_check", "category": "Availability", "text": "Is this property still available?"},
    {"id": "floor_plan", "category": "Details", "text": "Could you please share the floor plan and brochure?"},
    {"id": "maint_charges", "category": "Charges", "text": "What are the maintenance and parking charges?"},
    {"id": "ready_possession", "category": "Possession", "text": "Is this ready to move or under construction?"},
]

QUICK_REPLIES_SELLER = [
    {"id": "confirm_avail", "category": "Availability", "text": "Yes, this property is currently available."},
    {"id": "visit_slots", "category": "Site Visit", "text": "Site visits are open Monday to Sunday (10 AM - 6 PM). What time suits you?"},
    {"id": "price_info", "category": "Pricing", "text": "The price is slightly negotiable for serious buyers."},
    {"id": "share_details", "category": "Details", "text": "I will share the brochure and floor plan shortly."},
    {"id": "loc_pin", "category": "Location", "text": "The property is located in a prime neighborhood with great connectivity."},
    {"id": "loan_assist", "category": "Financing", "text": "Bank loan assistance is available with approved partners."},
]


def get_quick_replies(user=None, role=None, property_type=None, thread=None):
    """
    Returns high-converting quick reply chips contextual to the user's role in the chat.
    """
    target_role = "BUYER"
    if thread and user:
        if user.pk != thread.buyer_id:
            target_role = "SELLER"
    elif role:
        r_upper = str(role).strip().upper()
        if r_upper in ("OWNER", "BUILDER", "BUILDER_AGENT", "SELLER", "AGENT"):
            target_role = "SELLER"
        else:
            target_role = "BUYER"
    elif user:
        u_role = getattr(user, "role", "BUYER")
        if u_role in ("OWNER", "BUILDER", "BUILDER_AGENT", "CITY_NEST_AGENT"):
            target_role = "SELLER"

    if target_role == "SELLER":
        return list(QUICK_REPLIES_SELLER)
    return list(QUICK_REPLIES_BUYER)


# ==============================================================================
# CLEAR & DELETE CHAT HISTORY (FOR ME)
# ==============================================================================

def clear_thread_history_for_user(thread, user):
    """
    Clears message history locally for the requesting user (sets cleared_at timestamp).
    Counterpart's message history is completely unaffected.
    """
    now = timezone.now()
    if user.pk == thread.buyer_id:
        thread.buyer_cleared_at = now
        thread.save(update_fields=["buyer_cleared_at"])
        return "BUYER", now
    else:
        thread.seller_cleared_at = now
        thread.save(update_fields=["seller_cleared_at"])
        return "SELLER", now


def delete_thread_for_user(thread, user):
    """
    Hides the thread from requesting user's 'My Chat' list and clears message history.
    Counterpart's thread is completely unaffected.
    If a new message arrives from the counterpart, the thread will automatically reappear.
    """
    now = timezone.now()
    if user.pk == thread.buyer_id:
        thread.buyer_deleted = True
        thread.buyer_cleared_at = now
        thread.save(update_fields=["buyer_deleted", "buyer_cleared_at"])
        return "BUYER", now
    else:
        thread.seller_deleted = True
        thread.seller_cleared_at = now
        thread.save(update_fields=["seller_deleted", "seller_cleared_at"])
        return "SELLER", now


import logging
from LoginAccess.models import Admin, InAppNotification, NotificationType
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from .payloads import (
    build_new_booking_provider_payload,
    build_new_sp_registered_admin_payload,
    build_service_listing_submitted_payload,
    build_service_listing_resubmitted_payload,
    build_service_listing_status_payload,
    build_service_listing_payment_pending_payload,
    build_new_review_provider_payload,
    build_review_reply_customer_payload,
    build_review_dispute_admin_payload,
    build_booking_completed_review_prompt_payload,
    build_edit_request_submitted_payload,
    build_edit_request_status_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(
    user,
    title: str,
    body: str,
    payload: dict,
    notif_type=NotificationType.SYSTEM,
    action_url: str = "",
    send_email: bool = False,
):
    if not user:
        return

    # 1. In-App Notification (Navbar Bell Icon)
    try:
        from django.utils import timezone
        from datetime import timedelta
        # Prevent rapid duplicate inbox entries for identical notification message and link
        recent_cutoff = timezone.now() - timedelta(seconds=15)
        duplicate_exists = InAppNotification.objects.filter(
            recipient=user,
            title=title,
            message=body,
            action_url=action_url,
            created_at__gte=recent_cutoff,
        ).exists()
        if not duplicate_exists:
            InAppNotification.send_notification(
                recipient=user,
                title=title,
                message=body,
                notification_type=notif_type,
                action_url=action_url,
            )
    except Exception as exc:
        logger.debug("InAppNotification failed for user_pk=%s: %s", getattr(user, "pk", None), exc)

    # 2. Push Notification via FCM
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.exception("FCM failed for user_pk=%s: %s", getattr(user, "pk", None), exc)

    # 3. Webhook Dispatch
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed: %s", exc)

    # 4. Optional Email Delivery
    if send_email and getattr(user, "email", None):
        try:
            from django.conf import settings
            from django.core.mail import send_mail
            name = getattr(user, "name", "") or "Partner"
            from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "support@citynest.com")
            send_mail(
                f"CityNest: {title}",
                f"Hello {name},\n\n{body}\n\nBest regards,\nThe CityNest Team",
                from_email,
                [user.email],
                fail_silently=True,
            )
        except Exception as exc:
            logger.debug("Email failed for user_pk=%s: %s", getattr(user, "pk", None), exc)


def dispatch_service_provider_notifications(entity_type: str, entity_pk: int, event: str) -> None:
    from ServiceProvider.models import ServiceBooking, ServiceProviderProfile, ProviderServiceListing

    if entity_type == "booking":
        if event == "completed":
            booking = ServiceBooking.objects.filter(pk=entity_pk).select_related("provider", "customer").first()
            if not booking or not booking.customer:
                return
            action_url = f"/services/reviews/new?booking_id={booking.booking_id}"
            if not InAppNotification.objects.filter(recipient=booking.customer, action_url=action_url).exists():
                payload = build_booking_completed_review_prompt_payload(booking)
                _send_to_user(
                    booking.customer,
                    f"How was your service with {booking.provider.business_name}?",
                    payload["message"],
                    payload,
                    notif_type=getattr(NotificationType, "SERVICE", NotificationType.SYSTEM),
                    action_url=action_url,
                )
            return

        booking = ServiceBooking.objects.filter(pk=entity_pk).select_related("provider__user", "service_listing__user").first()
        if not booking:
            return
        payload = build_new_booking_provider_payload(booking)
        provider_user = (
            (booking.provider.user if booking.provider else None)
            or (booking.service_listing.user if booking.service_listing else None)
        )
        is_call_req = "call" in str(getattr(booking, "service_type", "")).lower()
        notif_title = "New Callback Request! 📞" if is_call_req else "New Slot Booking Request! 📅"

        # Notify Provider (deduplicated against view-level fallback)
        if provider_user:
            from datetime import timedelta
            from django.utils import timezone
            recent_dup = InAppNotification.objects.filter(
                recipient=provider_user,
                message__contains=booking.customer_mobile or "",
                created_at__gte=timezone.now() - timedelta(seconds=30),
            ).exists()
            if not recent_dup:
                _send_to_user(
                    provider_user,
                    notif_title,
                    payload["message"],
                    payload,
                    notif_type=getattr(NotificationType, "SERVICE", NotificationType.LEAD),
                    action_url="/service-provider/bookings",
                )
        # Notify Admins
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(
                admin_user,
                "New Service Booking",
                payload["message"],
                payload,
                notif_type=NotificationType.LEAD,
                action_url="/admin/bookings",
            )

    elif entity_type == "provider":
        profile = ServiceProviderProfile.objects.filter(pk=entity_pk).first()
        if not profile:
            return
        payload = build_new_sp_registered_admin_payload(profile)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(
                admin_user,
                "New Service Partner",
                payload["message"],
                payload,
                notif_type=NotificationType.APPROVAL,
                action_url=f"/admin/service-providers/{profile.id}",
            )

    elif entity_type == "listing":
        listing = ProviderServiceListing.objects.filter(pk=entity_pk).select_related("provider", "user", "selected_plan", "override_plan").first()
        if not listing:
            return

        if event == "submitted":
            payload = build_service_listing_submitted_payload(listing)
            admins = Admin.objects.filter(role="ADMIN", is_active=True)
            for admin_user in admins.iterator():
                _send_to_user(
                    admin_user,
                    "New Service Listing Pending Review",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=payload.get("action_url", f"/admin/service-listings/{listing.listing_id}/approval"),
                )
        elif event in ("resubmitted", "reapproval_requested"):
            is_reapproval = (event == "reapproval_requested")
            payload = build_service_listing_resubmitted_payload(listing, is_reapproval=is_reapproval)
            admins = Admin.objects.filter(role="ADMIN", is_active=True)
            admin_title = "Service Listing Re-Approval Requested" if is_reapproval else "Service Listing Resubmitted"
            for admin_user in admins.iterator():
                _send_to_user(
                    admin_user,
                    admin_title,
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=payload.get("action_url", f"/admin/service-listings/{listing.listing_id}/approval"),
                )
        elif event == "approved":
            payload = build_service_listing_status_payload(listing, "approved")
            if listing.user:
                title = (
                    "Service Listing Approved with Special Offer! 🎉"
                    if getattr(listing, "is_plan_overridden", False)
                    else "Service Listing Approved! 🎉"
                )
                _send_to_user(
                    listing.user,
                    title,
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=payload["action_url"],
                    send_email=True,
                )
        elif event == "override_removed":
            payload = build_service_listing_status_payload(listing, "override_removed")
            if listing.user:
                _send_to_user(
                    listing.user,
                    "Custom Discount Removed — Standard Plan Restored",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=payload["action_url"],
                    send_email=True,
                )
        elif event in ("active", "live"):
            payload = build_service_listing_status_payload(listing, "active")
            if listing.user:
                _send_to_user(
                    listing.user,
                    "Service Listing Live! 🚀",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=payload["action_url"],
                    send_email=True,
                )
        elif event in ("needs_revision", "revision"):
            payload = build_service_listing_status_payload(listing, "needs_revision")
            if listing.user:
                _send_to_user(
                    listing.user,
                    "Listing Revisions Requested ⚠️",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=payload["action_url"],
                    send_email=True,
                )
        elif event in ("quota_reset", "reset_quota"):
            payload = build_service_listing_status_payload(listing, "quota_reset")
            if listing.user:
                _send_to_user(
                    listing.user,
                    "Edit Request Quota Reset 🔄",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.SYSTEM,
                    action_url=payload["action_url"],
                    send_email=True,
                )
        elif event in ("payment_pending", "payment_link_generated"):
            payload = build_service_listing_payment_pending_payload(listing)
            if listing.user:
                _send_to_user(
                    listing.user,
                    "Venue Listing Payment Link Ready",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=listing.payment_link or f"/services/dashboard/listings/{listing.listing_id}",
                )
        elif event == "rejected":
            payload = build_service_listing_status_payload(listing, "rejected")
            if listing.user:
                _send_to_user(
                    listing.user,
                    "Service Listing Rejected ❌",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.SYSTEM,
                    action_url=payload["action_url"],
                    send_email=True,
                )

    elif entity_type == "review":
        from ServiceProvider.models import ServiceProviderReview
        review = ServiceProviderReview.objects.filter(pk=entity_pk).select_related("provider__user", "customer").first()
        if not review:
            return

        if event == "created":
            payload = build_new_review_provider_payload(review)
            if review.provider and review.provider.user:
                _send_to_user(
                    review.provider.user,
                    "New Customer Review Received ⭐",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.SYSTEM,
                    action_url=f"/services/providers/{review.provider.id}/reviews",
                )
        elif event == "replied":
            payload = build_review_reply_customer_payload(review)
            if review.customer:
                _send_to_user(
                    review.customer,
                    "Service Provider Replied to Your Review 💬",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.SYSTEM,
                    action_url=f"/services/providers/{review.provider.id}/reviews",
                )
        elif event == "disputed":
            payload = build_review_dispute_admin_payload(review)
            admins = Admin.objects.filter(role="ADMIN", is_active=True)
            for admin_user in admins.iterator():
                _send_to_user(
                    admin_user,
                    "Service Provider Review Disputed ⚠️",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.SYSTEM,
                    action_url=f"/admin/service-provider/reviews/{review.id}/moderate",
                )


    elif entity_type == "edit_request":
        from ServiceProvider.models import ProviderServiceListingEditRequest
        edit_req = ProviderServiceListingEditRequest.objects.filter(pk=entity_pk).select_related("listing", "provider", "user").first()
        if not edit_req:
            return

        if event == "created":
            payload = build_edit_request_submitted_payload(edit_req)
            admins = Admin.objects.filter(role="ADMIN", is_active=True)
            for admin_user in admins.iterator():
                _send_to_user(
                    admin_user,
                    "Service Listing Edit Requested 📝",
                    payload["message"],
                    payload,
                    notif_type=NotificationType.APPROVAL,
                    action_url=payload.get("action_url", f"/admin/service-listings/edit-requests/{edit_req.id}"),
                )
        elif event in ("approved", "rejected", "needs_revision", "quota_reset", "cancelled"):
            payload = build_edit_request_status_payload(edit_req, event)
            title_map = {
                "approved": "Listing Edit Approved! 🎉",
                "rejected": "Listing Edit Request Rejected",
                "needs_revision": "Revision Requested on Listing Edit ⚠️",
                "quota_reset": "Edit Request Quota Reset 🔄",
                "cancelled": "Listing Edit Request Cancelled",
            }
            title = title_map.get(event, "Listing Edit Request Update")
            target_user = edit_req.user or (edit_req.provider.user if edit_req.provider else None)
            if target_user:
                _send_to_user(
                    target_user,
                    title,
                    payload["message"],
                    payload,
                    notif_type=NotificationType.SYSTEM if event == "quota_reset" else NotificationType.APPROVAL,
                    action_url=payload.get("action_url", f"/services/dashboard/listings/{edit_req.listing.listing_id}"),
                )

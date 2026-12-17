import logging

from .payloads import (
    build_user_welcome_payload,
    build_admin_new_user_payload,
    build_subscription_confirmation_payload,
    build_subscription_expiry_alert_payload,
    build_account_status_updated_payload,
    build_kyc_verification_payload,
    build_payment_link_generated_payload,
)
from .fcm import send_fcm_notification
from .webhooks import post_webhook

logger = logging.getLogger(__name__)

_PAYLOAD_BUILDERS = {
    "user_welcome": build_user_welcome_payload,
    "admin_new_user": build_admin_new_user_payload,
    "subscription_confirmation": build_subscription_confirmation_payload,
    "subscription_expiry_alert": build_subscription_expiry_alert_payload,
    "account_status_updated": build_account_status_updated_payload,
    "kyc_verification_result": build_kyc_verification_payload,
    "kyc_verification_requested": build_kyc_verification_payload,
    "payment_link_generated": build_payment_link_generated_payload,
}

_FCM_TITLE_BODY = {
    "user_welcome": lambda u: (
        "Welcome to CityNest!",
        f"Hi {u.name}, your account is ready.",
    ),
    "admin_new_user": lambda u: (
        "New User Registration",
        f"{u.name} ({u.role}) has registered. User ID: {u.user_id}",
    ),
    "subscription_confirmation": lambda u: (
        "Subscription Confirmed",
        f"Your {u.plan_type or 'account'} plan is active.",
    ),
    "subscription_expiry_alert": lambda u: (
        "Subscription Expiry Alert",
        f"Your subscription is expiring soon. Check your account for details.",
    ),
    "account_status_updated": lambda u: (
        "Account Status Update",
        f"Your account status is now {getattr(u, 'account_status', 'updated')}.",
    ),
    "kyc_verification_result": lambda u: (
        "Identity & Business Verified 🎉" if getattr(u, "is_verified", False) or getattr(u, "verification_status", "") == "VERIFIED"
        else ("Verification Action Required ⚠️" if getattr(u, "verification_status", "") in ("REJECTED", "UNVERIFIED") else "Documents Under Review ⏳"),
        (
            f"Congratulations {u.name}! Your account and credentials have been verified via live registry."
            if getattr(u, "is_verified", False) or getattr(u, "verification_status", "") == "VERIFIED"
            else (
                f"Your verification status has been updated: {getattr(u, 'rejection_reason', '') or 'Please review submitted credentials in your profile'}."
                if getattr(u, "verification_status", "") in ("REJECTED", "UNVERIFIED")
                else f"Hi {u.name}, your documents are queued for verification review."
            )
        ),
    ),
    "kyc_verification_requested": lambda u: (
        "KYC Verification Requested",
        f"{u.name} ({u.role}) submitted documents for verification.",
    ),
    "payment_link_generated": lambda u: (
        "Payment Link Ready",
        f"Your profile is verified. Complete payment: {getattr(u, 'payment_link', '')}",
    ),
}



def send_notification_email(
    recipient_email: str,
    subject: str,
    title: str,
    message: str,
    action_url: str = "",
    action_text: str = "View Details",
    async_send: bool = True,
    extra_actions: list = None,
) -> bool:
    """
    Dispatches a branded CityNest notification email to the recipient.
    Optionally accepts `extra_actions` as a list of {"label", "url", "color"} dicts
    to render multiple CTA buttons (e.g., Yes / No confirmation links).
    """
    import threading
    from django.core.mail import EmailMultiAlternatives
    from django.conf import settings

    from LoginAccess.services import email_delivery_configured

    if not recipient_email or not email_delivery_configured():
        return False

    def _deliver():
        from_email = getattr(settings, "DEFAULT_FROM_EMAIL", None) or "CityNest <noreply@citynest.com>"
        action_button_html = ""
        if extra_actions:
            buttons = []
            for act in extra_actions:
                lbl = act.get("label", "Open")
                url = act.get("url", "")
                bg = act.get("color", "#0284c7")
                if url:
                    buttons.append(
                        f'<a href="{url}" style="background-color: {bg}; color: #ffffff; text-decoration: none; '
                        f'padding: 11px 20px; border-radius: 6px; font-weight: 600; display: inline-block; margin: 4px 6px;">{lbl}</a>'
                    )
            if buttons:
                action_button_html = f'<div style="text-align: center; margin: 28px 0;">{"".join(buttons)}</div>'
        elif action_url:
            action_button_html = f"""
            <div style="text-align: center; margin: 28px 0;">
                <a href="{action_url}" style="background-color: #0284c7; color: #ffffff; text-decoration: none; padding: 12px 28px; border-radius: 6px; font-weight: 600; display: inline-block;">
                    {action_text}
                </a>
            </div>
            """
        html_content = f"""
        <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 520px; margin: auto; padding: 28px; border: 1px solid #e2e8f0; border-radius: 12px; background-color: #ffffff;">
            <div style="text-align: center; margin-bottom: 24px;">
                <span style="font-size: 26px; font-weight: 800; color: #0284c7; letter-spacing: -0.5px;">CityNest</span>
            </div>
            <h3 style="color: #0f172a; margin-top: 0;">{title}</h3>
            <p style="color: #475569; font-size: 15px; line-height: 1.6;">{message}</p>
            {action_button_html}
            <hr style="border: none; border-top: 1px solid #f1f5f9; margin: 24px 0;" />
            <p style="color: #94a3b8; font-size: 12px; text-align: center; margin-bottom: 0;">&copy; 2026 CityNest Real Estate Platform. All rights reserved.</p>
        </div>
        """
        try:
            msg = EmailMultiAlternatives(subject, message, from_email, [recipient_email])
            msg.attach_alternative(html_content, "text/html")
            msg.send(fail_silently=False)
            logger.info("Delivered notification email to %s: %s", recipient_email, subject)
            return True
        except Exception as exc:
            logger.exception("Failed to deliver notification email to %s: %s", recipient_email, exc)
            return False

    if async_send:
        threading.Thread(target=_deliver, daemon=False).start()
        return True
    return _deliver()


def _payload_as_fcm_data(payload: dict) -> dict:
    flat = {}
    for k, v in payload.items():
        if isinstance(v, dict):
            for sub_k, sub_v in v.items():
                flat[f"{k}_{sub_k}"] = str(sub_v) if sub_v is not None else ""
        else:
            flat[k] = str(v) if v is not None else ""
    return flat


def dispatch_notifications(user_pk: int, notification_types: list) -> None:
    from LoginAccess.models import Admin

    try:
        user = Admin.objects.get(pk=user_pk)
    except Admin.DoesNotExist:
        logger.error("Cannot dispatch notifications — Admin with pk=%s not found.", user_pk)
        return

    for ntype in notification_types:
        builder = _PAYLOAD_BUILDERS.get(ntype)
        if builder is None:
            logger.warning("Unknown notification type: %s — skipping.", ntype)
            continue

        try:
            payload = builder(user)
        except Exception as exc:
            logger.exception("Payload build failed for type=%s user_pk=%s: %s", ntype, user_pk, exc)
            continue

        title_body_fn = _FCM_TITLE_BODY.get(ntype)
        title = ""
        body = ""
        if title_body_fn:
            try:
                title, body = title_body_fn(user)
                send_fcm_notification(user.fcm_token, title, body, _payload_as_fcm_data(payload))
            except Exception as exc:
                logger.exception("FCM failed for type=%s user_pk=%s: %s", ntype, user_pk, exc)

        try:
            post_webhook(payload)
        except Exception as exc:
            logger.exception("Webhook failed for type=%s user_pk=%s: %s", ntype, user_pk, exc)

        # In-App Notification persistence
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            if not title:
                title = payload.get("title", ntype.replace("_", " ").title())
                body = payload.get("message", "")

            if ntype in ("user_welcome", "account_status_updated", "subscription_confirmation", "subscription_expiry_alert"):
                InAppNotification.send_notification(
                    recipient=user,
                    title=title,
                    message=body,
                    notification_type=NotificationType.SYSTEM,
                )
            elif ntype == "admin_new_user":
                InAppNotification.broadcast_to_admins(
                    title=title,
                    message=body,
                    notification_type=NotificationType.LEAD,
                )
            elif ntype == "kyc_verification_result":
                action_url = payload.get("action_url") or "/dashboard"
                InAppNotification.send_notification(
                    recipient=user,
                    title=title,
                    message=body,
                    notification_type=NotificationType.APPROVAL,
                    action_url=action_url,
                )
                role_str = getattr(user, "role", "USER").replace("_", " ").title()
                # Broadcast alert to administrators on verified, rejected, or pending verification
                if getattr(user, "is_verified", False) or getattr(user, "verification_status", "") == "VERIFIED":
                    masked_a = getattr(user, "aadhar_number", "N/A")
                    pan_num = getattr(user, "pan_number", "N/A")
                    InAppNotification.broadcast_to_admins(
                        title=f"KYC Verified: {user.name} ({role_str})",
                        message=(
                            f"{user.name} ({role_str}, ID: {user.user_id}) was verified. "
                            f"PAN: {pan_num} | Aadhaar: {masked_a}."
                        ),
                        notification_type=NotificationType.APPROVAL,
                        action_url=f"/admin/users/{user.user_id}",
                    )
                elif getattr(user, "verification_status", "") == "REJECTED":
                    doc_fb = getattr(user, "document_feedback", {}) or {}
                    rej_docs = [
                        k.replace('_', ' ').title() for k, v in doc_fb.items()
                        if isinstance(v, dict) and str(v.get("status", "")).upper() == "REJECTED"
                    ]
                    rej_detail = f"Documents rejected: {', '.join(rej_docs)}" if rej_docs else (getattr(user, "rejection_reason", None) or "Verification criteria not met")
                    InAppNotification.broadcast_to_admins(
                        title=f"KYC Rejected: {user.name} ({role_str})",
                        message=(
                            f"KYC verification for {user.name} ({role_str}, ID: {user.user_id}) was rejected. "
                            f"Reason: {rej_detail}."
                        ),
                        notification_type=NotificationType.APPROVAL,
                        action_url=f"/admin/users/{user.user_id}",
                    )
                elif getattr(user, "verification_status", "") == "PENDING":
                    InAppNotification.broadcast_to_admins(
                        title=f"KYC Verification Pending: {user.name} ({role_str})",
                        message=(
                            f"{user.name} ({role_str}, ID: {user.user_id}) submitted KYC documents for review."
                        ),
                        notification_type=NotificationType.APPROVAL,
                        action_url=f"/admin/users/{user.user_id}",
                    )
            elif ntype == "payment_link_generated":
                InAppNotification.send_notification(
                    recipient=user,
                    title=title,
                    message=body,
                    notification_type=NotificationType.PAYMENT,
                    action_url=getattr(user, "payment_link", "") or "",
                )
        except Exception as exc:
            logger.exception("InAppNotification failed for type=%s user_pk=%s: %s", ntype, user_pk, exc)

        # Email Notification delivery
        try:
            from django.conf import settings
            target_email = getattr(user, "email", None)
            if ntype == "admin_new_user":
                target_email = getattr(settings, "ADMIN_NOTIFICATION_EMAIL", None) or getattr(settings, "EMAIL_HOST_USER", None)

            if target_email and title and body:
                action_url = payload.get("action_url") or getattr(user, "payment_link", "") or ""
                send_notification_email(
                    recipient_email=target_email,
                    subject=f"CityNest: {title}",
                    title=title,
                    message=body,
                    action_url=action_url,
                    action_text="Complete Payment" if ntype == "payment_link_generated" else "View in CityNest",
                )
        except Exception as exc:
            logger.exception("Email notification failed for type=%s user_pk=%s: %s", ntype, user_pk, exc)



def dispatch_agent_deletion_notifications(log_entry_pk: int) -> None:
    from LoginAccess.models import AgentDeletionLog

    try:
        log_entry = AgentDeletionLog.objects.get(pk=log_entry_pk)
    except AgentDeletionLog.DoesNotExist:
        logger.error("Cannot dispatch deletion notification — AgentDeletionLog with pk=%s not found.", log_entry_pk)
        return

    try:
        from .payloads import build_agent_deletion_payload
        payload = build_agent_deletion_payload(log_entry)
        post_webhook(payload)
        logger.info("Dispatched deletion webhook for agent %s (%s)", log_entry.name, log_entry.user_id)
    except Exception as exc:
        logger.exception("Failed to dispatch agent deletion webhook: %s", exc)

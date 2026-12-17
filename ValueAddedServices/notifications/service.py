import logging
from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from .payloads import (
    build_new_vas_request_payload,
    build_new_rent_agreement_payload,
    build_rent_agreement_updated_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(user, title: str, body: str, payload: dict):
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.exception("FCM failed for user_pk=%s: %s", user.pk, exc)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed: %s", exc)

    # In-App Notification (Navbar Bell Dropdown)
    try:
        from LoginAccess.models import InAppNotification, NotificationType
        if payload.get("agreement_id"):
            if payload.get("notification_type") == "new_rent_agreement_admin":
                action_url = f"/admin/rent-agreements/{payload['agreement_id']}"
            else:
                action_url = f"/rent-agreements/{payload['agreement_id']}"
        elif payload.get("request_id"):
            action_url = f"/services/requests/{payload['request_id']}"
        else:
            action_url = "/admin/services"
        InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=body,
            notification_type=NotificationType.SERVICE,
            action_url=action_url,
        )
    except Exception as exc:
        logger.warning("InAppNotification failed in ValueAddedServices service for user_pk=%s: %s", getattr(user, "pk", None), exc)


def dispatch_vas_notifications(entity_type: str, entity_pk: int, event: str) -> None:
    from ValueAddedServices.models import ServiceRequest, RentAgreementRequest

    if entity_type == "request":
        req = ServiceRequest.objects.filter(pk=entity_pk).first()
        if not req:
            return
        payload = build_new_vas_request_payload(req)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(admin_user, f"New {req.get_service_type_display()}", payload["message"], payload)

    elif entity_type == "agreement":
        agreement = RentAgreementRequest.objects.filter(pk=entity_pk).first()
        if not agreement:
            return
        if event == "created":
            payload = build_new_rent_agreement_payload(agreement)
            admins = Admin.objects.filter(role="ADMIN", is_active=True)
            for admin_user in admins.iterator():
                _send_to_user(admin_user, "New Rent Agreement Request", payload["message"], payload)
        else:
            payload = build_rent_agreement_updated_payload(agreement)
            if agreement.user:
                _send_to_user(agreement.user, "Rent Agreement Status", payload["message"], payload)

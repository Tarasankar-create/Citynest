import logging
from celery import shared_task

logger = logging.getLogger(__name__)

_REGISTRATION_NOTIFICATION_TYPES = [
    "user_welcome",
    "admin_new_user",
    "subscription_confirmation",
    "subscription_expiry_alert",
]


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_registration_notifications(self, user_pk: int):
    from LoginAccess.models import Admin, UserRoles
    from LoginAccess.notifications.service import dispatch_notifications

    try:
        user = Admin.objects.filter(pk=user_pk).first()
        if user and user.role == UserRoles.CITY_NEST_AGENT:
            types = ["user_welcome", "admin_new_user"]
        else:
            types = _REGISTRATION_NOTIFICATION_TYPES
        dispatch_notifications(user_pk, types)
    except Exception as exc:
        logger.exception(
            "Registration notification dispatch failed for user_pk=%s: %s", user_pk, exc
        )
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_expiry_alert_notifications(self, user_pk: int):
    from LoginAccess.notifications.service import dispatch_notifications
    try:
        dispatch_notifications(user_pk, ["subscription_expiry_alert"])
    except Exception as exc:
        logger.exception(
            "Expiry alert notification failed for user_pk=%s: %s", user_pk, exc
        )
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_agent_deletion_notifications(self, log_pk: int):
    from LoginAccess.notifications.service import dispatch_agent_deletion_notifications
    try:
        dispatch_agent_deletion_notifications(log_pk)
    except Exception as exc:
        logger.exception(
            "Agent deletion notification dispatch failed for log_pk=%s: %s", log_pk, exc
        )
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_verification_status_notifications(self, user_pk: int, notification_type: str = "kyc_verification_result"):
    from LoginAccess.notifications.service import dispatch_notifications
    try:
        dispatch_notifications(user_pk, [notification_type])
    except Exception as exc:
        logger.exception(
            "Verification notification dispatch failed for user_pk=%s: %s", user_pk, exc
        )
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_email_otp_task(self, email: str, otp: str, purpose: str = "Verification"):
    from LoginAccess.services import send_email_otp
    try:
        success = send_email_otp(email, otp, purpose=purpose, async_send=False)
        if not success:
            logger.warning("send_email_otp returned False for %s (%s)", email, purpose)
    except Exception as exc:
        logger.exception("OTP email dispatch task failed for email=%s: %s", email, exc)
        raise self.retry(exc=exc)

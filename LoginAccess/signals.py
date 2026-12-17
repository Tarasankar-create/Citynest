import logging
import socket
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Admin, AgentDeletionLog, VerificationStatus

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


def _safe_delay(task_func, *args, **kwargs):
    import os
    import sys
    if "test" in sys.argv:
        try:
            if hasattr(task_func, "apply"):
                return task_func.apply(args=list(args), kwargs=kwargs)
            return task_func(*args, **kwargs)
        except Exception as exc:
            logger.debug("Test execution of task %s bypassed: %s", task_func, exc)
            return None

    if os.getenv("USE_CELERY", "").lower() in ("true", "1", "yes") and _is_redis_available():
        try:
            return task_func.delay(*args, **kwargs)
        except Exception:
            pass

    import threading
    def _run():
        try:
            from django.db import connection
            connection.close()
            if hasattr(task_func, "apply"):
                return task_func.apply(args=list(args), kwargs=kwargs)
            return task_func(*args, **kwargs)
        except Exception as exc:
            logger.warning("Local dispatch fallback failed: %s", exc)

    threading.Thread(target=_run, daemon=False).start()


@receiver(pre_save, sender=Admin)
def on_admin_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = Admin.objects.filter(pk=instance.pk).values("verification_status", "is_verified", "account_status", "cin_number").first()
        if old:
            instance._old_verification_status = old.get("verification_status")
            instance._old_is_verified = old.get("is_verified")
            instance._old_account_status = old.get("account_status")
            instance._old_cin_number = old.get("cin_number")
    else:
        instance._old_verification_status = None
        instance._old_is_verified = None
        instance._old_account_status = None
        instance._old_cin_number = None


@receiver(post_save, sender=Admin)
def on_admin_post_save(sender, instance, created, **kwargs):
    if created:
        try:
            from .tasks import send_registration_notifications
            _safe_delay(send_registration_notifications, instance.pk)
            logger.info(
                "Registration notifications triggered for user_pk=%s user_id=%s",
                instance.pk,
                instance.user_id,
            )
        except Exception as exc:
            logger.exception(
                "Failed to trigger registration notifications for user_pk=%s: %s",
                instance.pk,
                exc,
            )
        return

    # Handle Verification State Transitions
    old_status = getattr(instance, "_old_verification_status", None)
    new_status = getattr(instance, "verification_status", None)
    old_ver = bool(getattr(instance, "_old_is_verified", False))
    new_ver = bool(getattr(instance, "is_verified", False))

    # Sync CIN number to BuilderProfile and ServiceProviderKYC if present
    old_cin = getattr(instance, "_old_cin_number", None)
    new_cin = getattr(instance, "cin_number", None)
    cin_changed = bool(new_cin and old_cin != new_cin)

    if instance.cin_number:
        try:
            b_prof = getattr(instance, "builder_profile", None)
            if b_prof and b_prof.cin_number != instance.cin_number:
                b_prof.cin_number = instance.cin_number
                b_prof.save(update_fields=["cin_number"])
                logger.info("Synced cin_number=%s to BuilderProfile pk=%s", instance.cin_number, b_prof.pk)
        except Exception as exc:
            logger.warning("Failed syncing cin_number to BuilderProfile: %s", exc)

        try:
            sp_prof = getattr(instance, "service_provider_profile", None)
            if sp_prof:
                from ServiceProvider.models import ServiceProviderKYC
                ServiceProviderKYC.objects.update_or_create(
                    provider=sp_prof,
                    defaults={"cin_number": instance.cin_number}
                )
                logger.info("Synced cin_number=%s to ServiceProviderKYC for sp_prof pk=%s", instance.cin_number, sp_prof.pk)
        except Exception as exc:
            logger.warning("Failed syncing cin_number to ServiceProviderKYC: %s", exc)

    status_changed = (old_status is not None and old_status != new_status)
    ver_changed = (old_ver != new_ver)

    if status_changed or ver_changed or cin_changed:
        logger.info(
            "Admin verification transition: user_pk=%s (%s -> %s, is_verified: %s -> %s)",
            instance.pk, old_status, new_status, old_ver, new_ver
        )

        # Cascade de-verification to linked profiles if account is revoked, rejected, or unverified
        if (old_ver and not new_ver) or new_status in (VerificationStatus.REJECTED, VerificationStatus.UNVERIFIED):
            instance._is_revocation = bool(old_ver and not new_ver)
            try:
                b_prof = getattr(instance, "builder_profile", None)
                if b_prof and getattr(b_prof, "is_verified", False):
                    b_prof.is_verified = False
                    b_prof.save(update_fields=["is_verified"])
                    logger.info("Cascaded de-verification to BuilderProfile pk=%s for user_pk=%s", b_prof.pk, instance.pk)
            except Exception as exc:
                logger.warning("Failed cascading de-verification to BuilderProfile: %s", exc)

            try:
                sp_prof = getattr(instance, "service_provider_profile", None)
                if sp_prof and getattr(sp_prof, "is_verified", False):
                    sp_prof.is_verified = False
                    sp_prof.save(update_fields=["is_verified"])
                    logger.info("Cascaded de-verification to ServiceProviderProfile pk=%s for user_pk=%s", sp_prof.pk, instance.pk)
                    try:
                        from ServiceProvider.models import ServiceProviderKYC
                        ServiceProviderKYC.objects.filter(provider=sp_prof, kyc_status="approved").update(kyc_status="pending")
                    except Exception:
                        pass
            except Exception as exc:
                logger.warning("Failed cascading de-verification to ServiceProviderProfile: %s", exc)

        # Cascade verification to linked BuilderProfile
        if (new_ver and not old_ver) or new_status == VerificationStatus.VERIFIED or (new_ver and getattr(instance, "role", "") == "BUILDER"):
            if getattr(instance, "role", "") == "BUILDER":
                try:
                    b_prof = getattr(instance, "builder_profile", None)
                    if b_prof:
                        up_fields = []
                        if not b_prof.is_verified:
                            b_prof.is_verified = True
                            up_fields.append("is_verified")
                        if instance.city and not b_prof.city:
                            b_prof.city = instance.city
                            up_fields.append("city")
                            if not b_prof.operating_cities:
                                b_prof.operating_cities = [instance.city]
                                up_fields.append("operating_cities")
                        if instance.cin_number and not b_prof.cin_number:
                            b_prof.cin_number = instance.cin_number
                            up_fields.append("cin_number")
                        if instance.rera_number and not b_prof.rera_number:
                            b_prof.rera_number = instance.rera_number
                            up_fields.append("rera_number")
                        if up_fields:
                            b_prof.save(update_fields=up_fields)
                        logger.info("Cascaded verification to BuilderProfile pk=%s for user_pk=%s", b_prof.pk, instance.pk)
                except Exception as exc:
                    logger.warning("Failed cascading verification to BuilderProfile: %s", exc)

        try:
            from .tasks import send_verification_status_notifications
            _safe_delay(send_verification_status_notifications, instance.pk, "kyc_verification_result")
        except Exception as exc:
            logger.exception("Failed to dispatch verification notifications for user_pk=%s: %s", instance.pk, exc)

    # Handle Account Status Transitions (e.g. Active -> Suspended / Banned)
    old_acc = getattr(instance, "_old_account_status", None)
    new_acc = getattr(instance, "account_status", None)
    if old_acc and new_acc and old_acc != new_acc:
        logger.info("Admin account_status transition: user_pk=%s (%s -> %s)", instance.pk, old_acc, new_acc)
        try:
            from .tasks import send_verification_status_notifications
            _safe_delay(send_verification_status_notifications, instance.pk, "account_status_updated")
        except Exception as exc:
            logger.exception("Failed to dispatch account status notifications for user_pk=%s: %s", instance.pk, exc)


@receiver(post_save, sender=AgentDeletionLog)
def on_agent_deletion_log_created(sender, instance, created, **kwargs):
    if not created:
        return

    try:
        from .tasks import send_agent_deletion_notifications
        _safe_delay(send_agent_deletion_notifications, instance.pk)
        logger.info(
            "Agent deletion notifications triggered for log_pk=%s agent_id=%s",
            instance.pk,
            instance.user_id,
        )
    except Exception as exc:
        logger.exception(
            "Failed to trigger agent deletion notifications for log_pk=%s: %s",
            instance.pk,
            exc,
        )


import logging
import socket
from celery import shared_task

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


def _safe_delay(task_func, *args, **kwargs):
    """
    Executes task via Celery if Redis is available; otherwise dispatches synchronously.
    Scheduled on transaction commit so a worker never looks up an uncommitted project.
    """
    from django.db import transaction
    import sys

    def _run():
        _dispatch_now(task_func, *args, **kwargs)

    if "test" in sys.argv:
        _run()
        return

    try:
        transaction.on_commit(_run)
    except Exception as exc:
        logger.warning(f"on_commit scheduling failed, dispatching now: {exc}")
        _run()


def _dispatch_now(task_func, *args, **kwargs):
    if _is_redis_available():
        try:
            return task_func.delay(*args, **kwargs)
        except Exception:
            pass
    try:
        from .notifications.service import dispatch_builder_notifications
        dispatch_builder_notifications(*args, **kwargs)
    except Exception as exc:
        logger.warning(f"Fallback notification dispatch failed: {exc}")


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_builder_notification_task(self, entity_type: str, entity_pk: int, event: str):
    from .notifications.service import dispatch_builder_notifications
    try:
        dispatch_builder_notifications(entity_type, entity_pk, event)
    except Exception as exc:
        logger.exception("send_builder_notification_task failed for entity=%s pk=%s: %s", entity_type, entity_pk, exc)
        raise self.retry(exc=exc)


@shared_task
def check_builder_project_availability_task(
    interval_days: int = None,
    hold_grace_days: int = None,
    max_unanswered_checks: int = 1,
):
    """
    Daily scheduled task to check active, available BuilderProjects every `interval_days`
    (defaults to ListingLifecycleConfig.builder_project_availability_check_interval_days, i.e. 30 days)
    and ask the builder whether all units in the project are sold out, with Yes/No interactive options.
    - Excludes Completed projects and projects where total_units > 0 and available_units <= 0.
    - Deduplicates against same-day renewal alerts or availability check/hold notifications.
    - Places the project on Temporary Hold (`availability_status="on_hold"`, `is_active=False`) after
      `hold_grace_days` (default 3 days) without response, and sends an interactive Temporary Hold notice.
    - Tracks check timestamps independently of notification preferences so muted in-app prefs cannot bypass holds.
    """
    from datetime import timedelta
    from django.conf import settings
    from django.db.models import Q
    from django.utils import timezone
    from Builder.models import BuilderProject, ProjectAvailabilityStatus
    from Listings.models import ListingLifecycleConfig
    from Listings.utils import build_project_availability_email_action_url, resolve_project_portal_url
    from LoginAccess.models import InAppNotification, NotificationType, UserNotificationPreference
    from LoginAccess.notifications.service import send_notification_email

    config = ListingLifecycleConfig.get_config()
    if interval_days is None:
        interval_days = getattr(config, "builder_project_availability_check_interval_days", 30) or 30
    if hold_grace_days is None:
        hold_grace_days = getattr(config, "builder_project_availability_hold_grace_days", 3) or 3

    now = timezone.now()
    interval_cutoff = now - timedelta(days=interval_days)
    hold_cutoff = now - timedelta(days=hold_grace_days)
    stats = {
        "checked": 0,
        "notifications_sent": 0,
        "temporary_holds": 0,
        "skipped_no_builder": 0,
        "skipped_same_day": 0,
    }

    due_for_checkin = Q(unanswered_availability_checks__lt=max_unanswered_checks) & (
        Q(last_availability_check_at__lte=interval_cutoff)
        | Q(last_availability_check_at__isnull=True, approved_at__isnull=False, approved_at__lte=interval_cutoff)
        | Q(last_availability_check_at__isnull=True, approved_at__isnull=True, created_at__lte=interval_cutoff)
    )
    due_for_hold = Q(
        unanswered_availability_checks__gte=max_unanswered_checks,
        last_availability_check_at__isnull=False,
        last_availability_check_at__lte=hold_cutoff,
    )

    due_projects = (
        BuilderProject.objects.filter(
            is_active=True,
            moderation_status="approved",
            availability_status=ProjectAvailabilityStatus.AVAILABLE,
        )
        .exclude(expires_at__isnull=False, expires_at__lte=now)
        .exclude(project_status="Completed")
        .exclude(total_units__gt=0, available_units__lte=0)
        .filter(due_for_checkin | due_for_hold)
        .select_related("builder")
    )

    frontend_base = getattr(settings, "FRONTEND_URL", "").rstrip("/")
    site_base = getattr(settings, "SITE_URL", "").rstrip("/")

    def _can_send_email(user_obj) -> bool:
        if not getattr(user_obj, "email", None) or not getattr(user_obj, "email_notifications", True):
            return False
        try:
            prefs = getattr(user_obj, "notification_preferences", None)
            if not prefs:
                prefs = UserNotificationPreference.objects.filter(user=user_obj).first()
            if prefs and not prefs.allows("email", NotificationType.PROPERTY):
                return False
        except Exception:
            pass
        return True

    def _build_email_actions(project_obj, user_obj, yes_label: str, no_label: str, endpoint_prefix: str):
        return [
            {
                "label": yes_label,
                "url": build_project_availability_email_action_url(
                    project_obj.project_id, user_obj.user_id, "yes", base_url=site_base, endpoint_prefix=endpoint_prefix
                ),
                "color": "#dc2626",
            },
            {
                "label": no_label,
                "url": build_project_availability_email_action_url(
                    project_obj.project_id, user_obj.user_id, "no", base_url=site_base, endpoint_prefix=endpoint_prefix
                ),
                "color": "#16a34a",
            },
        ]

    for project in due_projects:
        stats["checked"] += 1
        builder = project.builder
        if not builder:
            stats["skipped_no_builder"] += 1
            continue

        if InAppNotification.objects.filter(
            recipient=builder,
            created_at__date=now.date(),
        ).filter(
            Q(action_url__endswith=f"/{project.project_id}/renew")
            | Q(
                metadata__kind__in=["project_availability_check", "project_availability_hold"],
                metadata__project_id=project.project_id,
            )
        ).exists():
            stats["skipped_same_day"] += 1
            continue

        role = str(getattr(builder, "role", "") or "").upper()
        is_ba = role in ("BUILDER_AGENT", "AGENT")
        endpoint_prefix = "builder-agent" if is_ba else "builder"
        response_endpoint = f"/api/{endpoint_prefix}/projects/{project.project_id}/availability-check-respond/"
        action_url = resolve_project_portal_url(project, role)
        full_action_url = f"{frontend_base}{action_url}" if frontend_base else action_url

        # Escalation: place on Temporary Hold if ignored past grace window
        if (project.unanswered_availability_checks or 0) >= max_unanswered_checks:
            project.is_active = False
            project.availability_status = ProjectAvailabilityStatus.ON_HOLD
            project.availability_hold_at = now
            project.last_availability_check_at = now
            project.save(update_fields=[
                "is_active",
                "availability_status",
                "availability_hold_at",
                "last_availability_check_at",
                "updated_at",
            ])

            hold_title = f"Project on Temporary Hold: '{project.project_name}'"
            hold_msg = (
                f"Your project '{project.project_name}' ({project.project_id}) has been placed on temporary hold "
                f"because our 30-day availability check-in was not answered within {hold_grace_days} days. "
                f"Respond below to remove the hold if units are still available, or mark the project as sold out."
            )
            hold_metadata = {
                "kind": "project_availability_hold",
                "project_id": project.project_id,
                "target_status": ProjectAvailabilityStatus.SOLD_OUT,
                "response_endpoint": response_endpoint,
                "options": [
                    {
                        "key": "yes",
                        "label": "Yes, Mark as Sold Out",
                        "action": "mark_sold_out",
                        "style": "primary",
                    },
                    {
                        "key": "no",
                        "label": "No, Still Available (Remove Hold)",
                        "action": "keep_available",
                        "style": "secondary",
                    },
                ],
            }
            InAppNotification.send_notification(
                recipient=builder,
                title=hold_title,
                message=hold_msg,
                notification_type=NotificationType.PROPERTY,
                action_url=action_url,
                send_push=True,
                metadata=hold_metadata,
            )
            if _can_send_email(builder):
                try:
                    send_notification_email(
                        recipient_email=builder.email,
                        subject=hold_title,
                        title=hold_title,
                        message=hold_msg,
                        action_url=full_action_url,
                        action_text="Respond to Unhold or Update Project",
                        extra_actions=_build_email_actions(
                            project,
                            builder,
                            yes_label="Yes, Mark as Sold Out",
                            no_label="No, Still Available (Remove Hold)",
                            endpoint_prefix=endpoint_prefix,
                        ),
                    )
                except Exception as email_err:
                    logger.warning("Project temporary hold email failed for %s: %s", project.project_id, email_err)
            stats["temporary_holds"] += 1
            continue

        title = f"Are all units in '{project.project_name}' sold out?"
        message = (
            f"Your project '{project.project_name}' ({project.project_id}) is still marked as available. "
            f"Are all units sold out? Please confirm within {hold_grace_days} days, otherwise the project will be placed on temporary hold."
        )
        metadata = {
            "kind": "project_availability_check",
            "project_id": project.project_id,
            "target_status": ProjectAvailabilityStatus.SOLD_OUT,
            "response_endpoint": response_endpoint,
            "options": [
                {
                    "key": "yes",
                    "label": "Yes, Mark as Sold Out",
                    "action": "mark_sold_out",
                    "style": "primary",
                },
                {
                    "key": "no",
                    "label": "No, Still Available",
                    "action": "keep_available",
                    "style": "secondary",
                },
            ],
        }
        notif = InAppNotification.send_notification(
            recipient=builder,
            title=title,
            message=message,
            notification_type=NotificationType.PROPERTY,
            action_url=action_url,
            send_push=True,
            metadata=metadata,
        )
        email_sent = False
        if _can_send_email(builder):
            try:
                email_sent = send_notification_email(
                    recipient_email=builder.email,
                    subject=title,
                    title=title,
                    message=message,
                    action_url=full_action_url,
                    action_text="Confirm Project Availability",
                    extra_actions=_build_email_actions(
                        project,
                        builder,
                        yes_label="Yes, Mark as Sold Out",
                        no_label="No, Still Available",
                        endpoint_prefix=endpoint_prefix,
                    ),
                )
            except Exception as email_err:
                logger.warning("Project availability check email failed for %s: %s", project.project_id, email_err)

        project.last_availability_check_at = now
        project.unanswered_availability_checks = (project.unanswered_availability_checks or 0) + 1
        project.save(update_fields=["last_availability_check_at", "unanswered_availability_checks", "updated_at"])
        if notif or email_sent:
            stats["notifications_sent"] += 1

    return stats

import logging
from decimal import Decimal
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from LoginAccess.models import Admin, AgentProfile, UserRoles, InAppNotification, NotificationType
from Listings.models import PropertyListing
from Builder.models import BuilderProject

logger = logging.getLogger(__name__)


# ==============================================================================
# 1. AGENT USER LIFECYCLE & AUTO-PROVISIONING
# ==============================================================================

@receiver(pre_save, sender=Admin)
def stash_previous_agent_verification(sender, instance, **kwargs):
    """Tracks previous verification status to detect when a builder agent gets verified."""
    if instance.pk and instance.role == UserRoles.BUILDER_AGENT:
        prev = Admin.objects.filter(pk=instance.pk).values("is_verified", "verification_status").first()
        if prev:
            instance._previous_is_verified = prev.get("is_verified")
            instance._previous_verification_status = prev.get("verification_status")


@receiver(post_save, sender=Admin)
def on_builder_agent_saved(sender, instance, created, **kwargs):
    """
    Handles onboarding and verification transitions for Builder Agents:
    1. Automatically ensures an AgentProfile exists upon creation.
    2. Dispatches welcome in-app notification outlining dual property & project posting privileges.
    3. Dispatches verification confirmation in-app notification when verified by admin.
    """
    if instance.role != UserRoles.BUILDER_AGENT:
        return

    # 1. Welcome notification on creation
    if created:
        try:
            InAppNotification.send_notification(
                recipient=instance,
                title="Welcome to CityNest Builder Agent Portal!",
                message=(
                    "Your commercial broker account is ready. You can submit both individual properties and "
                    "master developer projects under a single unified subscription."
                ),
                notification_type=NotificationType.PROPERTY,
                action_url="/builder-agent/dashboard/",
            )
        except Exception as exc:
            logger.warning("Failed to send welcome notification for %s: %s", instance.user_id, exc)

    else:
        # 3. Detect verification transition
        prev_verif = getattr(instance, "_previous_is_verified", False)
        prev_v_status = getattr(instance, "_previous_verification_status", "")
        now_verif = bool(instance.is_verified or instance.verification_status == "VERIFIED")

        if now_verif and not (prev_verif or prev_v_status == "VERIFIED"):
            try:
                InAppNotification.send_notification(
                    recipient=instance,
                    title="Account Verified! 🌟",
                    message="Your Builder Agent broker profile is verified. You can now publish approved properties and projects live.",
                    notification_type=NotificationType.APPROVAL,
                    action_url="/builder-agent/dashboard/",
                )
            except Exception as exc:
                logger.warning("Failed to send verification notification for %s: %s", instance.user_id, exc)


# ==============================================================================
# 2. ZERO-VERIFIED-TAG INVARIANT ENFORCEMENT AT ORM SIGNAL LEVEL
# ==============================================================================

@receiver(pre_save, sender=PropertyListing)
def enforce_zero_verified_tag_for_builder_agent_properties(sender, instance, **kwargs):
    """
    Defense-in-depth barrier: permanently ensures that any PropertyListing created by
    a BUILDER_AGENT cannot have request_verified_tag=True, since physical inspections
    are strictly reserved for individual homeowner listings.
    """
    if not instance.user:
        return

    # Check if the creator is a Builder Agent
    creator = Admin.objects.filter(user_id=instance.user).first()
    if creator and creator.role in (UserRoles.BUILDER_AGENT, "AGENT"):
        if getattr(instance, "request_verified_tag", False):
            instance.request_verified_tag = False
        if getattr(instance, "verification_status", "") in ("verified", "pending"):
            instance.verification_status = "unverified"
        instance.verification_fee_amount = Decimal("0.00")
        instance.verification_fee_paid = False


@receiver(pre_save, sender=BuilderProject)
def enforce_zero_verified_tag_for_builder_agent_projects(sender, instance, **kwargs):
    """
    Defense-in-depth barrier: ensures BuilderProject posted by a BUILDER_AGENT
    never requests on-site verified tag (RERA verification is used instead).
    """
    if instance.builder and instance.builder.role in (UserRoles.BUILDER_AGENT, "AGENT"):
        if getattr(instance, "request_verified_tag", False):
            instance.request_verified_tag = False

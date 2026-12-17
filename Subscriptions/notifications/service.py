import logging

from LoginAccess.models import Admin, InAppNotification, NotificationType
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

from .payloads import (
    PLAN_TYPE_LABEL_MAP,
    _get_plan_type_info,
    build_subscription_activated_payload,
    build_admin_subscription_alert_payload,
    build_subscription_expiry_alert_payload,
    build_subscription_cancelled_payload,
    build_subscription_expired_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(
    user,
    title: str,
    body: str,
    payload: dict,
    action_url: str = "/dashboard/subscriptions",
    action_text: str = "View Details",
):
    # 1. FCM Push Notification (if token available)
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.exception("FCM failed for user_pk=%s: %s", user.pk, exc)

    # 2. Webhook Dispatch
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed for user_pk=%s: %s", user.pk, exc)

    # 3. In-App Notification (Navbar Bell Icon Dropdown)
    try:
        InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=body,
            notification_type=NotificationType.SUBSCRIPTION,
            action_url=action_url,
        )
    except Exception as exc:
        logger.warning("InAppNotification failed for user_pk=%s: %s", getattr(user, "pk", None), exc)

    # 4. Branded HTML Email Dispatch (to registered user email)
    try:
        from LoginAccess.notifications.service import send_notification_email
        target_email = getattr(user, "email", None)
        if target_email and title and body:
            send_notification_email(
                recipient_email=target_email,
                subject=f"CityNest: {title}",
                title=title,
                message=body,
                action_url=action_url,
                action_text=action_text,
            )
    except Exception as exc:
        logger.exception("Subscription email delivery failed for user_pk=%s: %s", getattr(user, "pk", None), exc)


def dispatch_subscription_notifications(subscription_pk: int, notification_types: list) -> None:
    from Subscriptions.models import UserSubscription, PlanType

    try:
        subscription = UserSubscription.objects.select_related("user", "plan").get(pk=subscription_pk)
    except UserSubscription.DoesNotExist:
        logger.error("dispatch_subscription_notifications: Subscription pk=%s not found", subscription_pk)
        return

    user = subscription.user
    plan = subscription.plan
    plan_t = getattr(plan, "plan_type", PlanType.SUBSCRIPTION) or PlanType.SUBSCRIPTION
    plan_label = PLAN_TYPE_LABEL_MAP.get(plan_t, str(plan_t).replace("_", " ").title())

    # Determine role-specific renewal dashboard URL
    user_role = str(getattr(user, "role", "") or "").upper()
    if user_role in ("BUILDER_AGENT", "AGENT"):
        role_action_url = "/agent/subscription"
    elif user_role == "BUILDER":
        role_action_url = "/builder/subscription"
    elif user_role == "SERVICE_PROVIDER":
        role_action_url = "/service-provider/subscription"
    else:
        role_action_url = "/profile?tab=subscriptions"

    # 1. Notify the User (Plan Activated)
    if "subscription_activated" in notification_types:
        user_payload = build_subscription_activated_payload(subscription)
        if plan_t == PlanType.POST_PLAN:
            act_title = "Ad Post Plan Active!"
            act_body = f"Your '{plan.name}' ad post package is now active. You have {subscription.effective_max_listings} listings available."
        elif plan_t == PlanType.VERIFIED_TAG:
            act_title = "Verified Tag Package Active!"
            act_body = f"Your '{plan.name}' verified tag package is now active."
        elif plan_t == PlanType.SHOW_ON_TOP:
            act_title = "Show On Top Placement Active!"
            act_body = f"Your '{plan.name}' top placement boost is now active."
        else:
            act_title = "Subscription Active!"
            act_body = f"Your '{plan.name}' subscription is now active."

        _send_to_user(
            user,
            act_title,
            act_body,
            user_payload,
            action_url=role_action_url,
            action_text="View Subscription",
        )

    # 2. Notify Admins (for new purchases)
    if "admin_new_subscription" in notification_types:
        admin_payload = build_admin_subscription_alert_payload(subscription)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        admin_title = f"New {plan_label} Purchased"
        admin_body = f"{user.name} ({user.user_id}) subscribed to {plan_label} '{plan.name}' (₹{plan.price})"

        for admin_user in admins.iterator():
            _send_to_user(
                admin_user,
                admin_title,
                admin_body,
                admin_payload,
                action_url=f"/admin/users/{user.user_id}",
                action_text="View Subscriber",
            )

        try:
            InAppNotification.broadcast_to_admins(
                title=admin_title,
                message=admin_body,
                notification_type=NotificationType.SUBSCRIPTION,
                action_url=f"/admin/users/{user.user_id}",
            )
        except Exception as exc:
            logger.warning("Admin in-app broadcast failed: %s", exc)

    # 3. Expiry Warning (Multi-Stage: 7d Advisory, 3d Urgent, 1d Final)
    if "subscription_expiring" in notification_types:
        expiry_payload = build_subscription_expiry_alert_payload(subscription)
        days = subscription.days_remaining

        if days <= 1:
            warn_title = f"Final Notice: {plan_label} Expiring Tomorrow!"
            warn_body = f"Your {plan_label.lower()} '{plan.name}' expires tomorrow. Renew now to avoid listing deactivation."
        elif days <= 3:
            warn_title = f"Urgent: {plan_label} Expiring Soon"
            warn_body = f"Your {plan_label.lower()} '{plan.name}' expires in {days} days. Please renew soon to maintain your quota and benefits."
        else:
            warn_title = f"{plan_label} Renewal Advisory"
            warn_body = f"Your {plan_label.lower()} '{plan.name}' expires in {days} days. Renew early to maintain uninterrupted listings and benefits."

        _send_to_user(
            user,
            warn_title,
            warn_body,
            expiry_payload,
            action_url=role_action_url,
            action_text="Renew Subscription",
        )

    # 4. Subscription Cancelled
    if "subscription_cancelled" in notification_types:
        cancelled_payload = build_subscription_cancelled_payload(subscription)
        _send_to_user(
            user,
            f"{plan_label} Cancelled",
            f"Your {plan_label.lower()} '{plan.name}' has been cancelled.",
            cancelled_payload,
            action_url=role_action_url,
            action_text="View Plans",
        )

    # 5. Subscription Expired
    if "subscription_expired" in notification_types:
        expired_payload = build_subscription_expired_payload(subscription)
        _send_to_user(
            user,
            f"{plan_label} Expired",
            f"Your {plan_label.lower()} '{plan.name}' has expired. Please renew to continue posting listings and enjoying plan benefits.",
            expired_payload,
            action_url=role_action_url,
            action_text="Renew Now",
        )

    # 6. Subscription Payment Pending (Admin assigned plan or User selected plan)
    if "subscription_payment_pending" in notification_types:
        payment_link = getattr(subscription, "payment_link", "") or ""
        pending_payload = {
            "notification_type": "subscription_payment_pending",
            "subscription_id": subscription.id,
            "user_id": user.user_id,
            "user_name": user.name,
            "plan_name": plan.name,
            "plan_type": plan_t,
            "plan_type_label": plan_label,
            "role_type": plan.role_type,
            "plan_price": str(plan.price),
            "payment_link": payment_link,
            "message": f"Your payment link for {plan_label.lower()} '{plan.name}' (₹{plan.price}) is ready.",
        }
        _send_to_user(
            user,
            "Payment Link Ready",
            f"A payment link for {plan_label.lower()} '{plan.name}' (₹{plan.price}) has been generated. Please complete payment.",
            pending_payload,
            action_url=payment_link or role_action_url,
            action_text="Complete Payment",
        )


def dispatch_plan_catalog_notifications(plan_pk: int, event_type: str = "plan_updated") -> None:
    from Subscriptions.models import SubscriptionPlan
    from .payloads import build_plan_catalog_payload

    try:
        plan = SubscriptionPlan.objects.get(pk=plan_pk)
    except SubscriptionPlan.DoesNotExist:
        logger.error("dispatch_plan_catalog_notifications: Plan pk=%s not found", plan_pk)
        return

    payload = build_plan_catalog_payload(plan, event_type)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed for plan_pk=%s: %s", plan_pk, exc)


def dispatch_personalized_plan_offer_notification(plan) -> None:
    """Dispatches multi-channel notification (In-App, Email, FCM, Webhook) to target user when custom plan is created."""
    target_user = getattr(plan, "target_user", None)
    if not target_user or not getattr(plan, "is_active", False):
        return

    plan_t, plan_label = _get_plan_type_info(plan)
    diff_msg = f" at ₹{plan.price:,.2f}"
    if plan.original_price and plan.original_price > plan.price:
        diff_msg = f" at a special discounted price of ₹{plan.price:,.2f} (originally ₹{plan.original_price:,.2f})"
    tag_str = f" [{plan.discount_label}]" if plan.discount_label else ""
    title = f"Special Offer: {plan.name}{tag_str}"
    body = f"Admin has created an exclusive {plan_label.lower()} '{plan.name}' tailored just for you{diff_msg}! Tap to view and activate."

    payload = {
        "notification_type": "personalized_plan_offer",
        "plan_id": plan.id,
        "plan_name": plan.name,
        "plan_type": plan_t,
        "plan_category": plan_t,
        "plan_type_label": plan_label,
        "price": str(plan.price),
        "original_price": str(plan.original_price) if getattr(plan, "original_price", None) else None,
        "discount_label": plan.discount_label or "",
        "single_use": getattr(plan, "single_use", True),
        "max_redemptions": getattr(plan, "max_redemptions", 1),
        "offer_expires_at": plan.offer_expires_at.isoformat() if getattr(plan, "offer_expires_at", None) else None,
        "message": body,
    }

    _send_to_user(
        user=target_user,
        title=title,
        body=body,
        payload=payload,
        action_url="/api/subscriptions/plans/available/",
        action_text="View & Subscribe",
    )

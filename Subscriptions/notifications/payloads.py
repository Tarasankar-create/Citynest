PLAN_TYPE_LABEL_MAP = {
    "SUBSCRIPTION": "Subscription Plan",
    "POST_PLAN": "Post Plan",
    "VERIFIED_TAG": "Verified Tag",
    "SHOW_ON_TOP": "Show on Top",
}


def _get_plan_type_info(plan):
    plan_t = getattr(plan, "plan_type", "SUBSCRIPTION") or "SUBSCRIPTION"
    label = PLAN_TYPE_LABEL_MAP.get(plan_t, str(plan_t).replace("_", " ").title())
    return plan_t, label


def build_subscription_activated_payload(subscription) -> dict:
    user = subscription.user
    plan = subscription.plan
    plan_t, plan_label = _get_plan_type_info(plan)
    prov_str = f" ({plan.service_provider_type})" if plan.service_provider_type else ""
    expiry_iso = subscription.expires_at.isoformat() if subscription.expires_at else None
    expiry_display = (
        f"until {subscription.expires_at.strftime('%d %b %Y')}"
        if subscription.expires_at
        else "with lifetime validity"
    )
    return {
        "notification_type": "subscription_activated",
        "subscription_id": subscription.id,
        "user_id": user.user_id,
        "user_name": user.name,
        "plan_name": plan.name,
        "plan_type": plan_t,
        "plan_category": plan_t,
        "plan_type_label": plan_label,
        "role_type": plan.role_type,
        "service_provider_type": plan.service_provider_type,
        "plan_price": str(plan.price),
        "expires_at": expiry_iso,
        "max_listings": subscription.effective_max_listings,
        "max_contact_reveals": subscription.effective_max_contact_reveals,
        "is_custom": getattr(plan, "is_custom", False),
        "original_price": str(plan.original_price) if getattr(plan, "original_price", None) else None,
        "discount_label": getattr(plan, "discount_label", "") or "",
        "message": (
            f"Your {plan_label.lower()} '{plan.name}'{prov_str} is now active {expiry_display}."
        ),
    }


def build_admin_subscription_alert_payload(subscription) -> dict:
    user = subscription.user
    plan = subscription.plan
    plan_t, plan_label = _get_plan_type_info(plan)
    prov_str = f" ({plan.service_provider_type})" if plan.service_provider_type else ""
    return {
        "notification_type": "admin_new_subscription",
        "subscription_id": subscription.id,
        "user_id": user.user_id,
        "user_name": user.name,
        "plan_name": plan.name,
        "plan_type": plan_t,
        "plan_category": plan_t,
        "plan_type_label": plan_label,
        "role_type": plan.role_type,
        "service_provider_type": plan.service_provider_type,
        "plan_price": str(plan.price),
        "is_custom": getattr(plan, "is_custom", False),
        "target_user_id": getattr(plan.target_user, "user_id", None) if getattr(plan, "target_user", None) else None,
        "original_price": str(plan.original_price) if getattr(plan, "original_price", None) else None,
        "discount_label": getattr(plan, "discount_label", "") or "",
        "message": f"User {user.name} ({user.user_id}) subscribed to {plan_label} '{plan.name}'{prov_str} (₹{plan.price}).",
    }


def build_subscription_expiry_alert_payload(subscription) -> dict:
    user = subscription.user
    plan = subscription.plan
    plan_t, plan_label = _get_plan_type_info(plan)
    prov_str = f" ({plan.service_provider_type})" if plan.service_provider_type else ""
    expiry_iso = subscription.expires_at.isoformat() if subscription.expires_at else None
    return {
        "notification_type": "subscription_expiring",
        "subscription_id": subscription.id,
        "user_id": user.user_id,
        "user_name": user.name,
        "plan_name": plan.name,
        "plan_type": plan_t,
        "plan_category": plan_t,
        "plan_type_label": plan_label,
        "role_type": plan.role_type,
        "service_provider_type": plan.service_provider_type,
        "expires_at": expiry_iso,
        "days_left": subscription.days_remaining,
        "message": f"Your {plan_label.lower()} '{plan.name}'{prov_str} will expire in {subscription.days_remaining} days. Renew to maintain your quota and benefits.",
    }


def build_subscription_cancelled_payload(subscription) -> dict:
    user = subscription.user
    plan = subscription.plan
    plan_t, plan_label = _get_plan_type_info(plan)
    prov_str = f" ({plan.service_provider_type})" if plan.service_provider_type else ""
    return {
        "notification_type": "subscription_cancelled",
        "subscription_id": subscription.id,
        "user_id": user.user_id,
        "user_name": user.name,
        "plan_name": plan.name,
        "plan_type": plan_t,
        "plan_category": plan_t,
        "plan_type_label": plan_label,
        "role_type": plan.role_type,
        "service_provider_type": plan.service_provider_type,
        "status": subscription.status,
        "message": f"Your {plan_label.lower()} '{plan.name}'{prov_str} has been cancelled.",
    }


def build_subscription_expired_payload(subscription) -> dict:
    user = subscription.user
    plan = subscription.plan
    plan_t, plan_label = _get_plan_type_info(plan)
    prov_str = f" ({plan.service_provider_type})" if plan.service_provider_type else ""
    return {
        "notification_type": "subscription_expired",
        "subscription_id": subscription.id,
        "user_id": user.user_id,
        "user_name": user.name,
        "plan_name": plan.name,
        "plan_type": plan_t,
        "plan_category": plan_t,
        "plan_type_label": plan_label,
        "role_type": plan.role_type,
        "service_provider_type": plan.service_provider_type,
        "status": subscription.status,
        "message": f"Your {plan_label.lower()} '{plan.name}'{prov_str} has expired. Please renew to continue posting listings and enjoying plan benefits.",
    }


def build_plan_catalog_payload(plan, event_type: str = "plan_updated") -> dict:
    plan_t, plan_label = _get_plan_type_info(plan)
    prov_str = f" ({plan.service_provider_type})" if plan.service_provider_type else ""
    action = "activated" if plan.is_active else "deactivated"
    if event_type == "plan_created":
        msg = f"New {plan.role_type} {plan_label.lower()} '{plan.name}'{prov_str} created at ₹{plan.price}/{plan.billing_cycle}."
    elif event_type == "plan_status_changed":
        msg = f"{plan_label} '{plan.name}'{prov_str} has been {action}."
    else:
        msg = f"{plan_label} '{plan.name}'{prov_str} details were updated."

    return {
        "notification_type": event_type,
        "plan_id": plan.id,
        "plan_name": plan.name,
        "plan_type": plan_t,
        "plan_category": plan_t,
        "plan_type_label": plan_label,
        "role_type": plan.role_type,
        "service_provider_type": plan.service_provider_type,
        "price": str(plan.price),
        "billing_cycle": plan.billing_cycle,
        "max_listings": plan.max_listings,
        "contact_reveals": plan.max_contact_reveals,
        "listing_duration_days": plan.listing_duration_days,
        "display_order": plan.display_order,
        "is_popular": plan.is_popular,
        "is_active": plan.is_active,
        "is_custom": getattr(plan, "is_custom", False),
        "target_user_id": getattr(plan.target_user, "user_id", None) if getattr(plan, "target_user", None) else None,
        "original_price": str(plan.original_price) if getattr(plan, "original_price", None) else None,
        "discount_label": getattr(plan, "discount_label", "") or "",
        "single_use": getattr(plan, "single_use", True),
        "max_redemptions": getattr(plan, "max_redemptions", 1),
        "redemption_count": getattr(plan, "redemption_count", 0),
        "offer_expires_at": plan.offer_expires_at.isoformat() if getattr(plan, "offer_expires_at", None) else None,
        "is_offer_valid": getattr(plan, "is_offer_valid", True),
        "message": msg,
    }

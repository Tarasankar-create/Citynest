import logging
from datetime import timedelta
from django.utils import timezone

logger = logging.getLogger(__name__)


def get_role_plan_filter(role_str: str) -> str:
    """Normalizes user role string to PlanRole choice."""
    role_norm = (role_str or "").strip().upper()
    if role_norm in ("BUILDER_AGENT", "AGENT", "BUILDER AGENT"):
        return "AGENT"
    if role_norm in ("SERVICE PROVIDER", "SERVICE_PROVIDER"):
        return "SERVICE_PROVIDER"
    return role_norm


def get_buyer_contact_reveal_policy(user=None) -> dict:
    """
    Authoritative policy resolver for Buyer Contact Reveals.
    Determines whether contact reveal is in:
      1. UNRESTRICTED MODE (Free & Unlimited):
         - Active when the Admin has NOT created/activated any SubscriptionPlan for the BUYER role
           (or if the buyer is an ADMIN, or has an active subscription with 999 reveals).
         - In this mode, reveals are completely free & unlimited:
           credits_total = 999, credits_remaining = 999, is_unlimited = True, is_plan_enforced = False.
      2. PLAN ENFORCEMENT MODE:
         - Active when the Admin has configured and activated one or more SubscriptionPlans for BUYER.
         - Follows the user's active subscription allowance or the active Free Buyer Plan allowance.
         - If exhausted, contact reveals are capped and require plan purchase/upgrade.
    """
    from .models import SubscriptionPlan, PlanRole, UserSubscription, SubscriptionStatus
    from Enquiry.models import ContactRevealCredit
    from django.db.models import Q

    # Admin users always have unlimited access
    if user and (getattr(user, "role", "") == "ADMIN" or getattr(user, "is_admin", False) or getattr(user, "is_superuser", False)):
        used = 0
        try:
            if hasattr(user, "contact_credits"):
                used = getattr(user.contact_credits, "credits_used", 0)
        except Exception:
            pass
        return {
            "is_plan_enforced": False,
            "is_unlimited": True,
            "credits_total": 999,
            "credits_used": used,
            "credits_remaining": 999,
            "credits_remaining_display": "Unlimited",
            "plan_name": "Admin Access (Unlimited)",
            "active_plan": None,
            "active_subscription": None,
        }

    # Check if Admin has configured any active subscription plans for BUYER
    active_buyer_plans = SubscriptionPlan.objects.filter(
        role_type=PlanRole.BUYER,
        is_active=True,
    )
    has_active_buyer_plans = active_buyer_plans.exists()

    # If no active buyer plans exist in the platform, everything is Free & Unlimited!
    if not has_active_buyer_plans:
        used = 0
        if user:
            try:
                credit = ContactRevealCredit.objects.filter(buyer=user).first()
                if credit:
                    used = credit.credits_used
            except Exception:
                pass
        return {
            "is_plan_enforced": False,
            "is_unlimited": True,
            "credits_total": 999,
            "credits_used": used,
            "credits_remaining": 999,
            "credits_remaining_display": "Unlimited",
            "plan_name": "Free Plan (Unlimited)",
            "active_plan": None,
            "active_subscription": None,
        }

    # PLAN ENFORCEMENT MODE: Admin has configured buyer plans
    if not user:
        return {
            "is_plan_enforced": True,
            "is_unlimited": False,
            "credits_total": 0,
            "credits_used": 0,
            "credits_remaining": 0,
            "credits_remaining_display": 0,
            "plan_name": None,
            "active_plan": None,
            "active_subscription": None,
        }

    active_sub = get_or_assign_user_subscription(user)
    credit, _ = ContactRevealCredit.objects.get_or_create(buyer=user)

    if active_sub:
        plan_reveals = active_sub.effective_max_contact_reveals
        # 999 indicates unlimited in plan configuration
        if plan_reveals == 999 or plan_reveals is None:
            return {
                "is_plan_enforced": True,
                "is_unlimited": True,
                "credits_total": 999,
                "credits_used": credit.credits_used,
                "credits_remaining": 999,
                "credits_remaining_display": "Unlimited",
                "plan_name": active_sub.plan.name if active_sub.plan else "Buyer Plan",
                "active_plan": active_sub.plan,
                "active_subscription": active_sub,
            }

        # Enforce quota from plan
        total = plan_reveals
        remaining = max(0, total - credit.credits_used)
        return {
            "is_plan_enforced": True,
            "is_unlimited": False,
            "credits_total": total,
            "credits_used": credit.credits_used,
            "credits_remaining": remaining,
            "credits_remaining_display": remaining,
            "plan_name": active_sub.plan.name if active_sub.plan else "Buyer Plan",
            "active_plan": active_sub.plan,
            "active_subscription": active_sub,
        }

    # Buyer has no active subscription, but active buyer plans exist in system
    # Check if there is an active Free plan that can be applied
    free_plan = active_buyer_plans.filter(price=0).order_by("display_order", "id").first()
    if free_plan:
        total = free_plan.max_contact_reveals if free_plan.max_contact_reveals is not None else 999
        if total == 999:
            return {
                "is_plan_enforced": True,
                "is_unlimited": True,
                "credits_total": 999,
                "credits_used": credit.credits_used,
                "credits_remaining": 999,
                "credits_remaining_display": "Unlimited",
                "plan_name": free_plan.name,
                "active_plan": free_plan,
                "active_subscription": None,
            }
        remaining = max(0, total - credit.credits_used)
        return {
            "is_plan_enforced": True,
            "is_unlimited": False,
            "credits_total": total,
            "credits_used": credit.credits_used,
            "credits_remaining": remaining,
            "credits_remaining_display": remaining,
            "plan_name": free_plan.name,
            "active_plan": free_plan,
            "active_subscription": None,
        }

    # All active buyer plans are paid and user has not subscribed
    return {
        "is_plan_enforced": True,
        "is_unlimited": False,
        "credits_total": 0,
        "credits_used": credit.credits_used,
        "credits_remaining": 0,
        "credits_remaining_display": 0,
        "plan_name": "No Active Subscription",
        "active_plan": None,
        "active_subscription": None,
    }


def get_or_assign_user_subscription(user):
    """
    Returns the user's active UserSubscription.
    If the user does not have an active subscription:
      Checks if the Admin has configured an active Free plan (price = 0, is_active = True)
      for this user's role in the Admin Subscription Configuration.
      If configured:
        Automatically activates that Admin-configured Free plan for the user,
        allocating:
          - max_listings (as configured by Admin)
          - max_contact_reveals (as configured by Admin)
          - listing_duration_days (as configured by Admin)
          - duration_days & trial_days (as configured by Admin)
      If no active Free plan is configured:
        Returns None (indicating manual subscription plan selection is required).
    """
    from .models import UserSubscription, SubscriptionPlan, SubscriptionStatus, PlanType
    from Enquiry.models import ContactRevealCredit
    from LoginAccess.models import PlanTypes, PaymentStatus
    from django.db.models import Q

    now = timezone.now()

    # 0. Automatically transition any past-due active subscriptions to EXPIRED (triggering post_save signals)
    past_due_subs = UserSubscription.objects.filter(
        user=user,
        status=SubscriptionStatus.ACTIVE,
        expires_at__isnull=False,
        expires_at__lte=now,
    )
    for psub in past_due_subs:
        psub.status = SubscriptionStatus.EXPIRED
        psub.save(update_fields=["status", "updated_at"])

    # Auto-sync with Razorpay if user has a pending payment link
    try:
        from LoginAccess.services import sync_user_payment_status
        if getattr(user, "payment_status", None) == PaymentStatus.PENDING and (getattr(user, "payment_link_id", None) or getattr(user, "payment_link", None)):
            if sync_user_payment_status(user=user):
                user.refresh_from_db()
    except Exception:
        pass

    # 1. Check existing active subscription (including lifetime subscriptions where expires_at is null)
    active_sub = UserSubscription.objects.select_related("plan").filter(
        user=user,
        status=SubscriptionStatus.ACTIVE,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).first()

    if active_sub:
        return active_sub

    # If user has a pending payment subscription or pending payment link, do not overwrite with free plan
    has_pending = UserSubscription.objects.filter(
        user=user,
        status=SubscriptionStatus.PENDING_PAYMENT,
    ).exists() or bool(getattr(user, "payment_link", None) and getattr(user, "payment_status", None) == PaymentStatus.PENDING)
    if has_pending:
        return None

    # 2. Check for Admin-configured active Free plan for user's role
    user_role = getattr(user, "role", "")
    role_filter = get_role_plan_filter(user_role)

    # Check for Admin-configured active Free plan for user's role (General role-level, not category-wise)
    free_plan = SubscriptionPlan.objects.filter(
        role_type=role_filter,
        price=0,
        is_active=True,
    ).order_by("display_order", "id").first()

    if not free_plan:
        return None

    # Check dynamic free trial enforcement from ListingLifecycleConfig
    try:
        from Listings.models import ListingLifecycleConfig
        lifecycle_cfg = ListingLifecycleConfig.get_config()
        if lifecycle_cfg.enforce_one_time_free_trial:
            claims = UserSubscription.objects.filter(user=user, plan__price=0).count()
            if claims >= lifecycle_cfg.max_free_trial_claims_per_user:
                return None
    except Exception as cfg_err:
        logger.warning("Failed to evaluate ListingLifecycleConfig: %s", cfg_err)

    # 3. Activate Admin-configured Free plan
    from .models import BillingCycle
    duration = free_plan.duration_days or 30
    trial = free_plan.trial_days or 0
    if free_plan.billing_cycle == BillingCycle.LIFETIME:
        sub_expires = None
    else:
        sub_expires = now + timedelta(days=duration + trial)

    for asub in UserSubscription.objects.filter(
        user=user,
        status=SubscriptionStatus.ACTIVE,
        plan__plan_type__in=[PlanType.SUBSCRIPTION, "", None],
    ):
        asub.status = SubscriptionStatus.CANCELLED
        asub.save(update_fields=["status", "updated_at"])

    sub = UserSubscription.objects.create(
        user=user,
        plan=free_plan,
        started_at=now,
        expires_at=sub_expires,
        status=SubscriptionStatus.ACTIVE,
    )

    # 4. Sync User model fields based on plan configuration
    try:
        user.plan_type = PlanTypes.FREE
        user.payment_status = PaymentStatus.NOT_REQUIRED
        user.plan_started_at = now
        if trial > 0:
            user.trial_ends_at = now + timedelta(days=trial)
        user.subscription_ends_at = sub_expires
        if free_plan.listing_duration_days:
            user.listings_deactivate_at = now + timedelta(days=free_plan.listing_duration_days)
        user.save(update_fields=[
            "plan_type",
            "payment_status",
            "plan_started_at",
            "trial_ends_at",
            "subscription_ends_at",
            "listings_deactivate_at",
        ])
    except Exception as exc:
        logger.warning("Error syncing user plan dates: %s", exc)

    # 5. Sync Contact Reveal Credits based on Admin plan configuration
    if free_plan.max_contact_reveals is not None:
        try:
            credit, _ = ContactRevealCredit.objects.get_or_create(buyer=user)
            credit.credits_total = free_plan.max_contact_reveals
            credit.credits_used = 0
            credit.save(update_fields=["credits_total", "credits_used", "updated_at"])
        except Exception as exc:
            logger.warning("Error syncing contact reveal credits: %s", exc)

    return sub


def get_user_pending_payment_info(user):
    """
    Checks if an Admin has generated a pending payment link for this user
    (or if the user has a pending subscription/payment request).
    Returns a dictionary containing:
      - has_pending_payment: bool
      - payment_link: str or None
      - payment_link_id: str or None
      - plan: SubscriptionPlan instance or None
      - plan_data: dict or None
      - amount: float
      - plan_name: str
      - detail: str
      - code: "PAYMENT_PENDING" or None
    """
    empty_result = {
        "has_pending_payment": False,
        "payment_link": None,
        "payment_link_id": None,
        "plan": None,
        "plan_data": None,
        "amount": 0.0,
        "plan_name": None,
        "detail": None,
        "code": None,
    }

    if not user or not getattr(user, "is_authenticated", True):
        return empty_result

    from .models import UserSubscription, SubscriptionPlan, SubscriptionStatus
    from .serializers import SubscriptionPlanSerializer
    from LoginAccess.models import PaymentStatus

    # Auto-sync with Razorpay if user or pending subscription has a payment link
    try:
        from LoginAccess.services import sync_user_payment_status
        link_to_check = getattr(user, "payment_link_id", "") or getattr(user, "payment_link", "")
        if not link_to_check:
            ps = UserSubscription.objects.filter(user=user, status=SubscriptionStatus.PENDING_PAYMENT).first()
            if ps and getattr(ps, "payment_link_id", None):
                link_to_check = ps.payment_link_id
        if link_to_check:
            if sync_user_payment_status(user=user, payment_link_id=link_to_check if str(link_to_check).startswith("plink_") else None):
                user.refresh_from_db()
    except Exception:
        pass

    user_payment_status = str(getattr(user, "payment_status", "") or "").upper()
    if user_payment_status in ("PAID", "COMPLETED", "SUCCESS"):
        return empty_result

    user_payment_link = getattr(user, "payment_link", "") or ""
    user_payment_link_id = getattr(user, "payment_link_id", "") or ""

    # 1. Check pending UserSubscription
    pending_sub = UserSubscription.objects.select_related("plan").filter(
        user=user,
        status=SubscriptionStatus.PENDING_PAYMENT,
    ).order_by("-id").first()

    plan = None
    if pending_sub and pending_sub.plan:
        plan = pending_sub.plan
        if not user_payment_link and getattr(pending_sub, "payment_link", None):
            user_payment_link = pending_sub.payment_link
            user_payment_link_id = getattr(pending_sub, "payment_link_id", "") or ""

    # 2. Check pending PaymentTransaction ledger
    pending_txn = None
    try:
        from Payments.models import PaymentTransaction, PaymentStatus as TxnPaymentStatus, PaymentPurpose
        pending_txn = PaymentTransaction.objects.filter(
            user=user,
            status=TxnPaymentStatus.PENDING,
        ).order_by("-created_at").first()
    except Exception:
        pass

    if pending_txn:
        if not user_payment_link:
            user_payment_link = (
                getattr(pending_txn, "gateway_payment_link", "")
                or getattr(pending_txn, "payment_link", "")
                or ""
            )
        if not user_payment_link_id:
            user_payment_link_id = getattr(pending_txn, "gateway_order_id", "") or getattr(pending_txn, "transaction_id", "") or ""
        if not plan and pending_txn.reference_id and str(pending_txn.reference_id).isdigit():
            plan = SubscriptionPlan.objects.filter(pk=int(pending_txn.reference_id)).first()

    has_pending = bool(
        user_payment_link
        or (pending_sub is not None)
        or (pending_txn is not None)
        or (user_payment_status in ("PENDING", "PENDING_PAYMENT"))
    )

    if not has_pending:
        return empty_result

    if not plan and getattr(user, "_role_plan", None):
        plan = user._role_plan

    if not plan:
        user_role = getattr(user, "role", "")
        role_filter = get_role_plan_filter(user_role)
        plan = SubscriptionPlan.objects.filter(role_type=role_filter, is_active=True).order_by("price").first()

    plan_name = plan.name if plan else "Subscription Plan"
    amount = 0.0
    if plan and getattr(plan, "price", None) is not None:
        amount = float(plan.price)
    elif pending_txn and getattr(pending_txn, "total_amount", None):
        amount = float(pending_txn.total_amount)

    plan_data = SubscriptionPlanSerializer(plan).data if plan else None

    if user_payment_link:
        detail = (
            f"A payment link has already been generated by admin for your subscription plan '{plan_name}' "
            f"(₹{amount:,.2f}). Please complete your payment using the payment link to proceed."
        )
    else:
        detail = (
            f"A subscription payment request is currently pending for plan '{plan_name}' "
            f"(₹{amount:,.2f}). Please complete your payment to proceed."
        )

    return {
        "has_pending_payment": True,
        "payment_link": user_payment_link or None,
        "payment_link_id": user_payment_link_id or None,
        "plan": plan,
        "plan_data": plan_data,
        "amount": amount,
        "plan_name": plan_name,
        "detail": detail,
        "code": "PAYMENT_PENDING",
    }


def get_user_taken_and_available_plans(user):
    """
    Returns complete subscription and plan overview for a user:
    1. Taken Plans: All plans the user has taken (active, pending payment, expired, etc.)
       with plan type (SUBSCRIPTION, POST_PLAN, VERIFIED_TAG, SHOW_ON_TOP), quotas, validity.
    2. Available Plans: All active plans configured by Admin for this user's role/category,
       annotated with whether already taken (is_taken, taken_status, days_remaining, etc.).
    3. Categorized breakdowns by plan type (subscription_plans, post_plans, verified_tag_plans, show_on_top_plans).
    4. Combined quota allowances (max listings, remaining listings, can post).
    """
    from .models import (
        UserSubscription,
        SubscriptionPlan,
        SubscriptionStatus,
        PlanType,
        BillingCycle,
    )
    from .serializers import SubscriptionPlanSerializer, PLAN_TYPE_LABEL_MAP
    from django.db.models import Q

    empty_result = {
        "user_id": None,
        "user_role": None,
        "taken_plans": [],
        "available_plans": [],
        "active_subscriptions": [],
        "pending_subscriptions": [],
        "taken_plans_by_type": {
            "subscription_plans": [],
            "post_plans": [],
            "verified_tag_plans": [],
            "show_on_top_plans": [],
        },
        "available_plans_by_type": {
            "subscription_plans": [],
            "post_plans": [],
            "verified_tag_plans": [],
            "show_on_top_plans": [],
        },
        "current_subscription_plan": None,
        "current_post_plan": None,
        "current_verified_tag_plan": None,
        "current_show_on_top_plan": None,
        "has_active_subscription": False,
        "has_active_post_plan": False,
        "has_active_verified_tag": False,
        "has_active_show_on_top": False,
        "has_active_plan": False,
        "total_allowed_listings": 0,
        "total_active_listings": 0,
        "remaining_listings": 0,
        "can_post_listing": False,
        "is_listing": False,
    }

    if not user:
        return empty_result

    # Resolve user if ID was passed
    if isinstance(user, (str, int)):
        from LoginAccess.models import Admin
        resolved = (
            Admin.objects.filter(pk=int(user)).first()
            if str(user).isdigit()
            else Admin.objects.filter(user_id=str(user)).first()
        )
        user = resolved
    if not user:
        return empty_result

    now = timezone.now()

    # 1. Real-time transition of past-due active subscriptions to EXPIRED
    past_due_subs = UserSubscription.objects.filter(
        user=user,
        status=SubscriptionStatus.ACTIVE,
        expires_at__isnull=False,
        expires_at__lte=now,
    )
    for psub in past_due_subs:
        psub.status = SubscriptionStatus.EXPIRED
        psub.save(update_fields=["status", "updated_at"])

    # 2. Auto-sync pending payment link with Razorpay if applicable
    try:
        from LoginAccess.services import sync_user_payment_status
        if getattr(user, "payment_status", None) == "PENDING" and (
            getattr(user, "payment_link_id", None) or getattr(user, "payment_link", None)
        ):
            if sync_user_payment_status(user=user):
                user.refresh_from_db()
    except Exception:
        pass

    # 3. Ensure role-based Free plan is assigned if user has no subscription and no pending payment
    get_or_assign_user_subscription(user)

    user_payment_link = getattr(user, "payment_link", "") or ""
    user_payment_link_id = getattr(user, "payment_link_id", "") or ""

    # 4. Fetch all taken UserSubscription records for this user
    all_subs = UserSubscription.objects.select_related("plan").filter(user=user).order_by("-created_at")

    taken_plans = []
    active_subscriptions = []
    pending_subscriptions = []
    taken_plans_by_type = {
        "subscription_plans": [],
        "post_plans": [],
        "verified_tag_plans": [],
        "show_on_top_plans": [],
    }

    current_subscription_plan = None
    current_post_plan = None
    current_verified_tag_plan = None
    current_show_on_top_plan = None

    for sub in all_subs:
        plan = sub.plan
        plan_t = getattr(plan, "plan_type", PlanType.SUBSCRIPTION) if plan else PlanType.SUBSCRIPTION
        plan_label = PLAN_TYPE_LABEL_MAP.get(plan_t, str(plan_t).replace("_", " ").title())
        is_active = (sub.status == SubscriptionStatus.ACTIVE and sub.is_valid)

        sub_pay_link = sub.payment_link or (user_payment_link if sub.status == SubscriptionStatus.PENDING_PAYMENT else "")
        sub_pay_link_id = sub.payment_link_id or (user_payment_link_id if sub.status == SubscriptionStatus.PENDING_PAYMENT else "")

        taken_item = {
            "id": sub.id,
            "subscription_id": sub.id,
            "plan_id": plan.id if plan else None,
            "name": plan.name if plan else "Unknown Plan",
            "plan_name": plan.name if plan else "Unknown Plan",
            "plan_type": plan_t,
            "plan_category": plan_t,
            "plan_type_label": plan_label,
            "role_type": plan.role_type if plan else getattr(user, "role", ""),
            "service_provider_type": getattr(plan, "service_provider_type", None) if plan else None,
            "price": float(plan.price) if (plan and plan.price is not None) else 0.0,
            "currency": getattr(plan, "currency", "INR") if plan else "INR",
            "billing_cycle": getattr(plan, "billing_cycle", BillingCycle.MONTHLY) if plan else BillingCycle.MONTHLY,
            "duration_days": getattr(plan, "duration_days", 30) if plan else 30,
            "status": sub.status,
            "is_active": is_active,
            "is_valid": sub.is_valid,
            "days_remaining": sub.days_remaining,
            "max_listings": sub.effective_max_listings,
            "max_contact_reveals": sub.effective_max_contact_reveals,
            "listing_duration_days": sub.effective_listing_duration_days,
            "features": getattr(plan, "features", []) if plan else [],
            "started_at": sub.started_at,
            "expires_at": sub.expires_at,
            "auto_renew": sub.auto_renew,
            "payment_link": sub_pay_link,
            "payment_link_id": sub_pay_link_id,
            "has_pending_payment_link": bool(sub_pay_link and sub.status == SubscriptionStatus.PENDING_PAYMENT),
            "created_at": sub.created_at,
            "updated_at": sub.updated_at,
            "plan": SubscriptionPlanSerializer(plan).data if plan else None,
        }

        taken_plans.append(taken_item)

        # Categorize by plan_type
        if plan_t == PlanType.POST_PLAN:
            taken_plans_by_type["post_plans"].append(taken_item)
        elif plan_t == PlanType.VERIFIED_TAG:
            taken_plans_by_type["verified_tag_plans"].append(taken_item)
        elif plan_t == PlanType.SHOW_ON_TOP:
            taken_plans_by_type["show_on_top_plans"].append(taken_item)
        else:
            taken_plans_by_type["subscription_plans"].append(taken_item)

        if is_active:
            active_subscriptions.append(taken_item)
            if plan_t == PlanType.POST_PLAN and not current_post_plan:
                current_post_plan = taken_item
            elif plan_t == PlanType.VERIFIED_TAG and not current_verified_tag_plan:
                current_verified_tag_plan = taken_item
            elif plan_t == PlanType.SHOW_ON_TOP and not current_show_on_top_plan:
                current_show_on_top_plan = taken_item
            elif (plan_t == PlanType.SUBSCRIPTION or not plan_t) and not current_subscription_plan:
                current_subscription_plan = taken_item

        elif sub.status == SubscriptionStatus.PENDING_PAYMENT:
            pending_subscriptions.append(taken_item)

    # 5. Fetch all available plans for user's role and category
    user_role = getattr(user, "role", "BUYER") or "BUYER"
    role_norm = get_role_plan_filter(user_role)

    sp_category = None
    try:
        from ServiceProvider.models import ServiceProviderProfile
        sp_profile = ServiceProviderProfile.objects.filter(user=user).first()
        if sp_profile and sp_profile.category:
            sp_category = sp_profile.category
    except Exception:
        pass

    from django.db.models import F
    plans_qs = SubscriptionPlan.objects.filter(is_active=True).filter(
        (
            (Q(role_type=role_norm) | Q(role_type__iexact=user_role))
            & (Q(target_user__isnull=True) & Q(is_custom=False))
        )
        | Q(target_user=user)
    ).filter(
        Q(offer_expires_at__isnull=True) | Q(offer_expires_at__gt=now)
    ).exclude(
        is_custom=True, single_use=True, redemption_count__gte=F("max_redemptions")
    )

    if sp_category and role_norm != "SERVICE_PROVIDER":
        cat_qs = plans_qs.filter(
            Q(service_provider_type__icontains=sp_category)
            | Q(name__icontains=sp_category)
        )
        if cat_qs.exists():
            other_qs = plans_qs.exclude(id__in=cat_qs.values_list("id", flat=True))
            all_available_plans = list(cat_qs.order_by("display_order", "price")) + list(other_qs.order_by("display_order", "price"))
        else:
            all_available_plans = list(plans_qs.order_by("display_order", "price"))
    else:
        all_available_plans = list(plans_qs.order_by("display_order", "price"))

    # Prioritize personalized/custom plans for this user at the top
    all_available_plans.sort(
        key=lambda p: (
            0 if getattr(p, "target_user_id", None) == user.id else 1,
            p.display_order if p.display_order is not None else 1,
            p.price or 0,
        )
    )

    available_plans = []
    available_plans_by_type = {
        "subscription_plans": [],
        "post_plans": [],
        "verified_tag_plans": [],
        "show_on_top_plans": [],
    }

    # Map plan IDs to taken active/pending records
    active_plan_map = {s["plan_id"]: s for s in active_subscriptions if s.get("plan_id")}
    pending_plan_map = {s["plan_id"]: s for s in pending_subscriptions if s.get("plan_id")}
    any_taken_map = {s["plan_id"]: s for s in taken_plans if s.get("plan_id")}

    for p in all_available_plans:
        matching_active = active_plan_map.get(p.id)
        matching_pending = pending_plan_map.get(p.id)
        matching_taken = matching_active or matching_pending or any_taken_map.get(p.id)

        is_taken = bool(matching_taken)
        taken_status = matching_taken["status"] if matching_taken else None
        is_cur_active = bool(matching_active)
        is_pend_pay = bool(matching_pending)
        is_sel = is_cur_active or is_pend_pay

        sub_id = matching_taken["id"] if matching_taken else None
        days_rem = matching_taken["days_remaining"] if matching_taken else 0
        exp_dt = matching_taken["expires_at"] if matching_taken else None

        has_link = bool(is_pend_pay and (user_payment_link or (matching_pending and matching_pending.get("payment_link"))))
        p_link = user_payment_link if has_link else (matching_pending.get("payment_link") if matching_pending else None)

        p_type = getattr(p, "plan_type", PlanType.SUBSCRIPTION)
        p_label = PLAN_TYPE_LABEL_MAP.get(p_type, str(p_type).replace("_", " ").title())

        avail_item = {
            "id": p.id,
            "plan_id": p.id,
            "name": p.name,
            "plan_name": p.name,
            "code": p.code,
            "plan_type": p_type,
            "plan_category": p_type,
            "plan_type_label": p_label,
            "role_type": p.role_type,
            "service_provider_type": p.service_provider_type,
            "price": float(p.price) if p.price is not None else 0.0,
            "currency": p.currency,
            "billing_cycle": p.billing_cycle,
            "duration_days": p.duration_days,
            "trial_days": p.trial_days,
            "max_listings": p.max_listings,
            "max_contact_reveals": p.max_contact_reveals,
            "listing_duration_days": p.listing_duration_days,
            "features": p.features or [],
            "display_order": p.display_order,
            "is_popular": p.is_popular,
            "is_active": p.is_active,
            # Contextual user flags
            "is_taken": is_taken,
            "taken_status": taken_status,
            "is_current_active": is_cur_active,
            "is_pending_payment": is_pend_pay,
            "is_selected": is_sel,
            "user_subscription_id": sub_id,
            "days_remaining": days_rem,
            "expires_at": exp_dt,
            "has_pending_payment_link": has_link,
            "payment_link": p_link,
        }

        # Targeted / Custom Discount Details
        orig_p = float(p.original_price) if p.original_price is not None else None
        curr_p = float(p.price) if p.price is not None else 0.0
        has_disc = bool(orig_p and orig_p > curr_p and orig_p > 0)
        disc_pct = round(((orig_p - curr_p) / orig_p) * 100) if has_disc else 0

        avail_item["is_custom"] = bool(p.is_custom or p.target_user_id)
        avail_item["isCustom"] = avail_item["is_custom"]
        avail_item["target_user_id"] = p.target_user.user_id if p.target_user and getattr(p.target_user, "user_id", None) else None
        avail_item["targetUserId"] = avail_item["target_user_id"]
        avail_item["original_price"] = orig_p
        avail_item["originalPrice"] = orig_p
        avail_item["discount_label"] = p.discount_label or ("Special Discount" if has_disc else "")
        avail_item["discountLabel"] = avail_item["discount_label"]
        avail_item["discount_percentage"] = disc_pct
        avail_item["discountPercentage"] = disc_pct
        avail_item["has_discount"] = has_disc
        avail_item["hasDiscount"] = has_disc

        available_plans.append(avail_item)

        if p_type == PlanType.POST_PLAN:
            available_plans_by_type["post_plans"].append(avail_item)
        elif p_type == PlanType.VERIFIED_TAG:
            available_plans_by_type["verified_tag_plans"].append(avail_item)
        elif p_type == PlanType.SHOW_ON_TOP:
            available_plans_by_type["show_on_top_plans"].append(avail_item)
        else:
            available_plans_by_type["subscription_plans"].append(avail_item)

    # 6. Quota calculations (combines quotas of active SUBSCRIPTION and POST_PLAN packages)
    total_allowed_listings = 0
    is_unlimited_listings = False

    for asub in active_subscriptions:
        sub_quota = asub.get("max_listings")
        if sub_quota == 999:
            is_unlimited_listings = True
            break
        elif sub_quota and sub_quota > 0:
            total_allowed_listings += sub_quota

    if is_unlimited_listings:
        total_allowed_listings = 999

    total_active_listings = 0
    try:
        if role_norm == "SERVICE_PROVIDER":
            from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
            from Listings.models import PropertyRequest
            from ContentManagement.models import BannerQueueStatus
            ProviderServiceListing.objects.filter(
                status=ServiceListingStatus.ACTIVE,
                expires_at__isnull=False,
                expires_at__lte=now,
            ).update(status=ServiceListingStatus.EXPIRED, is_active=False)
            active_count = ProviderServiceListing.objects.filter(
                user=user,
                status=ServiceListingStatus.ACTIVE,
            ).count()
            today_date = timezone.localdate() if hasattr(timezone, "localdate") else now.date()
            used_ads = PropertyRequest.objects.filter(
                user=user,
                is_covered_by_subscription=True,
                status__in=["approved", "pending"],
            ).exclude(
                Q(banner_campaign__queue_status=BannerQueueStatus.EXPIRED)
                | Q(banner_campaign__end_date__lt=today_date)
            ).count()
            total_active_listings = active_count + used_ads
        elif user_role == "BUILDER_AGENT" or getattr(user, "role", "") == "BUILDER_AGENT":
            from Listings.models import PropertyListing
            from Builder.models import BuilderProject
            PropertyListing.objects.filter(
                is_active=True,
                expires_at__isnull=False,
                expires_at__lte=now,
            ).update(is_active=False)
            BuilderProject.objects.filter(
                is_active=True,
                expires_at__isnull=False,
                expires_at__lte=now,
            ).update(is_active=False)
            active_sub = get_or_assign_user_subscription(user)
            if active_sub:
                props_count = PropertyListing.objects.filter(
                    Q(user_subscription=active_sub)
                    | Q(user=user.user_id, created_at__gte=active_sub.started_at)
                    | Q(user=user.user_id, is_active=True)
                ).exclude(
                    moderation_status="rejected", is_active=False
                ).exclude(
                    builder_approval_status__in=["rejected", "expired"], is_active=False
                ).distinct().count()
                projs_count = BuilderProject.objects.filter(
                    Q(user_subscription=active_sub)
                    | Q(builder=user, is_active=True)
                ).distinct().count()
            else:
                props_count = PropertyListing.objects.filter(
                    user=user.user_id, is_active=True
                ).exclude(
                    moderation_status="rejected", is_active=False
                ).exclude(
                    builder_approval_status__in=["rejected", "expired"], is_active=False
                ).count()
                projs_count = BuilderProject.objects.filter(builder=user, is_active=True).count()
            total_active_listings = props_count + projs_count
        elif role_norm == "BUILDER":
            from Builder.models import BuilderProject
            total_active_listings = BuilderProject.objects.filter(builder=user, is_active=True).count()
        else:
            from Listings.models import PropertyListing
            PropertyListing.objects.filter(
                is_active=True,
                expires_at__isnull=False,
                expires_at__lte=now,
            ).update(is_active=False)
            
            # Quota consumption: count all listings posted under the active subscription
            # Lifetime posts per subscription: once posted, marking it sold/rented does not refund the quota
            active_sub = get_or_assign_user_subscription(user)
            if active_sub:
                consumed = PropertyListing.objects.filter(
                    Q(user_subscription=active_sub)
                    | Q(user=user.user_id, created_at__gte=active_sub.started_at)
                    | Q(user=user.user_id, is_active=True)
                ).exclude(
                    moderation_status="rejected", is_active=False
                ).exclude(
                    builder_approval_status__in=["rejected", "expired"], is_active=False
                ).distinct().count()
            else:
                consumed = PropertyListing.objects.filter(
                    user=user.user_id, is_active=True
                ).exclude(
                    moderation_status="rejected", is_active=False
                ).exclude(
                    builder_approval_status__in=["rejected", "expired"], is_active=False
                ).count()
            total_active_listings = consumed
    except Exception:
        pass

    if total_allowed_listings == 999:
        remaining_listings = 999
        can_post = True
    else:
        remaining_listings = max(0, total_allowed_listings - total_active_listings)
        can_post = (total_active_listings < total_allowed_listings)

    has_active_subscription = bool(current_subscription_plan)
    has_active_post_plan = bool(current_post_plan)
    has_active_verified_tag = bool(current_verified_tag_plan)
    has_active_show_on_top = bool(current_show_on_top_plan)
    has_active_plan = bool(active_subscriptions)

    return {
        "user_id": user.user_id,
        "user_role": user_role,
        "taken_plans": taken_plans,
        "available_plans": available_plans,
        "active_subscriptions": active_subscriptions,
        "pending_subscriptions": pending_subscriptions,
        "taken_plans_by_type": taken_plans_by_type,
        "available_plans_by_type": available_plans_by_type,
        "current_subscription_plan": current_subscription_plan,
        "current_post_plan": current_post_plan,
        "current_verified_tag_plan": current_verified_tag_plan,
        "current_show_on_top_plan": current_show_on_top_plan,
        "has_active_subscription": has_active_subscription,
        "has_active_post_plan": has_active_post_plan,
        "has_active_verified_tag": has_active_verified_tag,
        "has_active_show_on_top": has_active_show_on_top,
        "has_active_plan": has_active_plan,
        "total_allowed_listings": total_allowed_listings,
        "total_active_listings": total_active_listings,
        "remaining_listings": remaining_listings,
        "can_post_listing": can_post,
        "is_listing": can_post,
    }


def get_user_free_trial_claims_count(user) -> int:
    """Returns the total number of times this user has claimed price=0 free trial plans."""
    if not user or not user.is_authenticated:
        return 0
    from .models import UserSubscription
    return UserSubscription.objects.filter(user=user, plan__price=0).count()


def has_user_claimed_free_trial(user) -> bool:
    """Returns True if the user has reached or exceeded max allowed free trial claims based on dynamic config."""
    if not user or not user.is_authenticated:
        return False
    from Listings.models import ListingLifecycleConfig
    config = ListingLifecycleConfig.get_config()
    if not config.enforce_one_time_free_trial:
        return False
    count = get_user_free_trial_claims_count(user)
    return count >= config.max_free_trial_claims_per_user


def get_user_remaining_listing_slots(user) -> dict:
    """
    Returns available posting slots under the user's active paid subscriptions.
    Under Approach 2, an active subscription defines an entitlement posting window.
    """
    if not user or not user.is_authenticated:
        return {"has_quota": False, "slots_remaining": 0, "active_subscription": None}

    from .models import UserSubscription, SubscriptionStatus
    from django.db.models import Q
    now = timezone.now()
    active_sub = UserSubscription.objects.select_related("plan").filter(
        user=user,
        status=SubscriptionStatus.ACTIVE,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).first()

    if not active_sub or not active_sub.is_valid:
        return {"has_quota": False, "slots_remaining": 0, "active_subscription": None}

    max_allowed = active_sub.effective_max_listings
    if max_allowed == 999:
        return {"has_quota": True, "slots_remaining": 999, "active_subscription": active_sub}

    from Listings.models import PropertyListing
    project_weight = get_project_quota_weight(active_sub.plan if active_sub else None)
    used_listings = PropertyListing.objects.filter(
        user=user.user_id,
        user_subscription=active_sub,
        builder_project__isnull=True,
    ).exclude(
        moderation_status="rejected", is_active=False
    ).exclude(
        builder_approval_status__in=["rejected", "expired"], is_active=False
    ).count()

    used_projects = 0
    if getattr(user, "role", "") in ("BUILDER_AGENT", "AGENT"):
        from Builder.models import BuilderProject
        used_projects = BuilderProject.objects.filter(
            builder=user,
            user_subscription=active_sub,
            is_active=True,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).count()

    used_renewals = getattr(active_sub, "used_renewal_slots", 0) or 0

    from Listings.models import PropertyRequest
    from ContentManagement.models import BannerQueueStatus
    today_date = timezone.localdate() if hasattr(timezone, "localdate") else now.date()
    used_ads = PropertyRequest.objects.filter(
        user=user,
        is_covered_by_subscription=True,
        status__in=["approved", "pending"],
    ).exclude(
        Q(banner_campaign__queue_status=BannerQueueStatus.EXPIRED)
        | Q(banner_campaign__end_date__lt=today_date)
    ).count()

    total_used = used_listings + (used_projects * project_weight) + used_renewals + used_ads

    remaining = max(0, max_allowed - total_used)
    return {
        "has_quota": remaining > 0,
        "slots_remaining": remaining,
        "project_quota_weight": project_weight,
        "active_subscription": active_sub,
    }


def get_builder_remaining_project_slots(user) -> dict:
    """
    Returns available project slots for a Builder user under their active subscription.
    Counts active projects linked to the active subscription.
    For Builder Agents, pools both master projects and individual properties against the subscription quota,
    applying dynamic project quota weighting.
    """
    if not user or not user.is_authenticated:
        return {"has_quota": False, "slots_remaining": 0, "active_subscription": None}

    from .models import UserSubscription, SubscriptionStatus
    from django.db.models import Q
    now = timezone.now()
    active_sub = UserSubscription.objects.select_related("plan").filter(
        user=user,
        status=SubscriptionStatus.ACTIVE,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).first()

    if not active_sub or not active_sub.is_valid:
        return {"has_quota": False, "slots_remaining": 0, "active_subscription": None}

    max_allowed = active_sub.effective_max_listings
    if max_allowed == 999:
        return {"has_quota": True, "slots_remaining": 999, "active_subscription": active_sub}

    project_weight = get_project_quota_weight(active_sub.plan if active_sub else None)

    from Builder.models import BuilderProject
    from Listings.models import PropertyRequest
    from ContentManagement.models import BannerQueueStatus
    today_date = timezone.localdate() if hasattr(timezone, "localdate") else now.date()
    used_ads = PropertyRequest.objects.filter(
        user=user,
        is_covered_by_subscription=True,
        status__in=["approved", "pending"],
    ).exclude(
        Q(banner_campaign__queue_status=BannerQueueStatus.EXPIRED)
        | Q(banner_campaign__end_date__lt=today_date)
    ).count()

    if getattr(user, "role", "") in ("BUILDER_AGENT", "AGENT"):
        used_projects = BuilderProject.objects.filter(
            builder=user,
            user_subscription=active_sub,
            is_active=True,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).count()
        from Listings.models import PropertyListing
        used_listings = PropertyListing.objects.filter(
            user=user.user_id,
            user_subscription=active_sub,
            builder_project__isnull=True,
        ).exclude(
            moderation_status="rejected", is_active=False
        ).exclude(
            builder_approval_status__in=["rejected", "expired"], is_active=False
        ).count()
        used_renewals = getattr(active_sub, "used_renewal_slots", 0) or 0
        total_used = (used_projects * project_weight) + used_listings + used_renewals + used_ads
        raw_remaining = max(0, max_allowed - total_used)
        project_slots = raw_remaining // project_weight if project_weight > 0 else raw_remaining
    else:
        used_projects = BuilderProject.objects.filter(
            builder=user,
            user_subscription=active_sub,
            is_active=True,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).count()
        used_listings = 0
        used_renewals = getattr(active_sub, "used_renewal_slots", 0) or 0
        total_used = (used_projects * project_weight) + used_renewals + used_ads
        raw_remaining = max(0, max_allowed - total_used)
        project_slots = raw_remaining // project_weight if project_weight > 0 else raw_remaining

    return {
        "has_quota": project_slots > 0,
        "slots_remaining": project_slots,
        "raw_slots_remaining": raw_remaining,
        "project_quota_weight": project_weight,
        "active_subscription": active_sub,
    }


def get_service_provider_remaining_slots(user, exclude_listing_id=None) -> dict:
    """
    Returns available service listing & promotional ad quota for a Service Provider under their active subscription.
    Counts active/pending service listings and active/pending promotional ads (PropertyRequest) covered by subscription.
    Optionally excludes exclude_listing_id (used during in-place renewals of active listings).
    """
    empty_result = {
        "has_quota": False,
        "slots_remaining": 0,
        "raw_slots_remaining": 0,
        "active_subscription": None,
        "max_allowed": 0,
        "total_used": 0,
        "used_listings": 0,
        "used_ads": 0,
    }
    if not user or not user.is_authenticated:
        return empty_result

    from .models import UserSubscription, SubscriptionStatus
    from django.db.models import Q
    now = timezone.now()
    active_subs = list(UserSubscription.objects.select_related("plan").filter(
        user=user,
        status=SubscriptionStatus.ACTIVE,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).order_by("-id"))

    valid_active_subs = [s for s in active_subs if s.is_valid]
    if not valid_active_subs:
        return empty_result

    active_sub = valid_active_subs[0]
    is_unlimited = any(s.effective_max_listings == 999 for s in valid_active_subs)
    if is_unlimited:
        max_allowed = 999
    else:
        max_allowed = sum(s.effective_max_listings for s in valid_active_subs if s.effective_max_listings)

    from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
    from Listings.models import PropertyRequest
    from ContentManagement.models import BannerQueueStatus
    today_date = timezone.localdate() if hasattr(timezone, "localdate") else now.date()

    ProviderServiceListing.objects.filter(
        user=user,
        status__in=[ServiceListingStatus.ACTIVE, ServiceListingStatus.INACTIVE],
        expires_at__isnull=False,
        expires_at__lte=now,
    ).update(status=ServiceListingStatus.EXPIRED, is_active=False)

    # Only active or temporarily paused unexpired listings consume subscription quota
    used_listings_qs = ProviderServiceListing.objects.filter(
        user=user,
    ).filter(
        (Q(status=ServiceListingStatus.ACTIVE) & (Q(expires_at__isnull=True) | Q(expires_at__gt=now)))
        | (Q(status=ServiceListingStatus.INACTIVE) & Q(expires_at__gt=now))
    )
    if exclude_listing_id:
        used_listings_qs = used_listings_qs.exclude(
            Q(id=exclude_listing_id if str(exclude_listing_id).isdigit() else None)
            | Q(listing_id__iexact=str(exclude_listing_id))
        )
    used_listings = used_listings_qs.count()

    used_ads = PropertyRequest.objects.filter(
        user=user,
        is_covered_by_subscription=True,
        status__in=["approved", "pending"],
    ).exclude(
        Q(banner_campaign__queue_status=BannerQueueStatus.EXPIRED)
        | Q(banner_campaign__end_date__lt=today_date)
    ).count()

    total_used = used_listings + used_ads
    slots_remaining = max(0, max_allowed - total_used)

    return {
        "has_quota": slots_remaining > 0,
        "slots_remaining": slots_remaining,
        "raw_slots_remaining": slots_remaining,
        "active_subscription": active_sub,
        "max_allowed": max_allowed,
        "total_used": total_used,
        "used_listings": used_listings,
        "used_ads": used_ads,
    }


def get_project_quota_weight(plan=None) -> int:
    """
    Returns the dynamic quota weight for master projects in pooled subscription quotas.
    Priority order:
      1. Plan-level override: features dictionary or custom plan attribute.
      2. ListingLifecycleConfig singleton (project_quota_weight).
      3. Default fallback: 1.
    """
    if plan:
        features = getattr(plan, "features", None)
        if isinstance(features, dict):
            w = features.get("project_quota_weight") or features.get("project_weight")
            if w and str(w).isdigit() and int(w) > 0:
                return int(w)
        elif isinstance(features, (list, tuple)):
            for f in features:
                if isinstance(f, dict):
                    w = f.get("project_quota_weight") or f.get("project_weight")
                    if w and str(w).isdigit() and int(w) > 0:
                        return int(w)
        w_attr = getattr(plan, "project_quota_weight", None)
        if w_attr and str(w_attr).isdigit() and int(w_attr) > 0:
            return int(w_attr)

    try:
        from Listings.models import ListingLifecycleConfig
        cfg = ListingLifecycleConfig.get_config()
        return max(1, getattr(cfg, "project_quota_weight", 1) or 1)
    except Exception:
        return 1


def resolve_dynamic_single_renewal_pricing(user, target_object, requested_plan_id=None, role_type=None) -> dict:
    """
    Dynamically resolves plan, renewal pricing, and duration for renewing an individual
    property listing, master project, or service listing.

    Prevents pack-price fallback overcharging:
      - If user supplies an explicit requested_plan_id, validates role, non-custom/ownership, non-addon, and selects that plan.
      - If no plan specified and target_object.selected_plan is a multi-listing pack (max_listings > 1):
          1. Dynamically queries the catalog for an active single-item standard plan (max_listings=1) for the target role.
          2. If no single-item plan exists and 1 < max_listings < 999, calculates the dynamic per-listing
             unit rate: (pack_price / max_listings).
          3. If max_listings == 999 (unlimited) and no single plan is found, prompts for explicit plan selection.
      - If target_object.selected_plan is already a single-item plan (max_listings <= 1), retains it.
      - If no plan attached to target_object, dynamically checks for a single plan or requires plan selection.
    """
    from decimal import Decimal
    from Subscriptions.models import SubscriptionPlan, PlanType
    from Listings.models import ListingLifecycleConfig

    lifecycle_cfg = ListingLifecycleConfig.get_config()
    default_days = lifecycle_cfg.default_renewal_days or 30

    target_owner = getattr(target_object, "user", None) or getattr(target_object, "builder", None) or user
    role_str = role_type or getattr(target_owner, "role", "OWNER") or "OWNER"
    role_norm = get_role_plan_filter(role_str)

    # 1. Explicit plan requested by user
    if requested_plan_id:
        plan = SubscriptionPlan.objects.filter(pk=requested_plan_id, is_active=True).first()
        if not plan:
            return {
                "success": False,
                "error": "Selected subscription plan not found or inactive.",
                "requires_plan_selection": False,
            }
        if plan.role_type != role_norm:
            return {
                "success": False,
                "error": f"Selected plan belongs to '{plan.role_type}', which is not valid for '{role_norm}' renewal.",
                "requires_plan_selection": False,
            }
        if getattr(plan, "plan_type", "") in (PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG):
            return {
                "success": False,
                "error": "Boost or Verification add-on plans cannot be used for listing renewal.",
                "requires_plan_selection": False,
            }
        if getattr(plan, "is_custom", False) or getattr(plan, "target_user_id", None):
            from Subscriptions.serializers import SubscriptionPlanSerializer
            avail = SubscriptionPlan.objects.filter(
                role_type=role_norm, is_active=True, is_custom=False, target_user__isnull=True
            ).exclude(plan_type__in=[PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG]).order_by("price")
            return {
                "success": False,
                "error": "Custom override plans cannot be renewed. Please select a standard subscription plan to renew.",
                "detail": "Custom override plans cannot be renewed. Please select a standard subscription plan to renew.",
                "requires_plan_selection": True,
                "available_plans": SubscriptionPlanSerializer(avail, many=True).data,
            }
        if not plan.is_offer_valid:
            return {
                "success": False,
                "error": "Selected subscription plan has expired or reached its maximum redemptions.",
                "requires_plan_selection": False,
            }
        r_days = plan.listing_duration_days or plan.duration_days or default_days
        r_price = Decimal(str(plan.price or 0))
        return {
            "success": True,
            "plan": plan,
            "renewal_price": r_price,
            "renewal_days": r_days,
            "is_dynamic_rate": False,
            "resolved_from_pack": False,
            "requires_plan_selection": False,
        }

    # 2. Inspect target_object's attached plan (override plans cannot be renewed)
    base_plan = getattr(target_object, "selected_plan", None)
    if base_plan and (getattr(base_plan, "is_custom", False) or getattr(base_plan, "target_user_id", None) or not getattr(base_plan, "is_active", True)):
        base_plan = None

    if base_plan:
        max_listings = getattr(base_plan, "max_listings", None)
        is_multi_pack = bool(max_listings and max_listings > 1)

        if not is_multi_pack:
            r_days = base_plan.listing_duration_days or base_plan.duration_days or default_days
            r_price = Decimal(str(base_plan.price or 0))
            return {
                "success": True,
                "plan": base_plan,
                "renewal_price": r_price,
                "renewal_days": r_days,
                "is_dynamic_rate": False,
                "resolved_from_pack": False,
                "requires_plan_selection": False,
            }

        # Multi-item pack detected! Prevent overcharging bundle price for 1 renewal.
        # Step A: Dynamic catalog lookup for single-item standard plan (max_listings=1)
        single_plan = SubscriptionPlan.objects.filter(
            role_type=role_norm,
            is_active=True,
            is_custom=False,
            target_user__isnull=True,
            max_listings=1,
        ).exclude(plan_type__in=[PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG]).order_by("price").first()

        if single_plan:
            r_days = single_plan.listing_duration_days or single_plan.duration_days or default_days
            return {
                "success": True,
                "plan": single_plan,
                "renewal_price": Decimal(str(single_plan.price or 0)),
                "renewal_days": r_days,
                "is_dynamic_rate": False,
                "resolved_from_pack": True,
                "original_pack_name": base_plan.name,
                "original_pack_price": Decimal(str(base_plan.price or 0)),
                "requires_plan_selection": False,
            }

        # Step B: Dynamic unit rate calculation (if enabled via config, plan features, or dynamic flag)
        plan_features = getattr(base_plan, "features", {}) or {}
        allow_unit_proration = False
        if isinstance(plan_features, dict):
            allow_unit_proration = bool(plan_features.get("dynamic_unit_pricing") or plan_features.get("allow_unit_renewal"))
        elif isinstance(plan_features, (list, tuple)):
            for f in plan_features:
                if isinstance(f, dict) and (f.get("dynamic_unit_pricing") or f.get("allow_unit_renewal")):
                    allow_unit_proration = True
                    break

        if getattr(lifecycle_cfg, "enable_dynamic_unit_renewal", False):
            allow_unit_proration = True

        if allow_unit_proration and 1 < max_listings < 999 and base_plan.price > 0:
            dynamic_unit_price = (Decimal(str(base_plan.price)) / Decimal(max_listings)).quantize(Decimal("0.01"))
            r_days = base_plan.listing_duration_days or base_plan.duration_days or default_days
            return {
                "success": True,
                "plan": base_plan,
                "renewal_price": dynamic_unit_price,
                "renewal_days": r_days,
                "is_dynamic_rate": True,
                "resolved_from_pack": True,
                "original_pack_name": base_plan.name,
                "original_pack_price": Decimal(str(base_plan.price or 0)),
                "requires_plan_selection": False,
            }

        # Step C: Fallback to base plan (unless unlimited pack where plan selection is required)
        if max_listings == 999:
            available_plans = SubscriptionPlan.objects.filter(
                role_type=role_norm, is_active=True, is_custom=False, target_user__isnull=True
            ).exclude(plan_type__in=[PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG]).values(
                "id", "name", "price", "duration_days", "listing_duration_days", "max_listings"
            )
            return {
                "success": False,
                "requires_plan_selection": True,
                "available_plans": list(available_plans),
                "detail": f"This listing was originally published under '{base_plan.name}'. Please choose a single renewal plan or upgrade package to proceed.",
            }

        r_days = base_plan.listing_duration_days or base_plan.duration_days or default_days
        r_price = Decimal(str(base_plan.price or 0))
        return {
            "success": True,
            "plan": base_plan,
            "renewal_price": r_price,
            "renewal_days": r_days,
            "is_dynamic_rate": False,
            "resolved_from_pack": False,
            "requires_plan_selection": False,
        }

    # 3. No plan attached to target_object -> Prompt user to select an available standard plan
    available_plans = SubscriptionPlan.objects.filter(
        role_type=role_norm, is_active=True, is_custom=False, target_user__isnull=True
    ).exclude(plan_type__in=[PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG]).values(
        "id", "name", "price", "duration_days", "listing_duration_days", "max_listings"
    )
    return {
        "success": False,
        "requires_plan_selection": True,
        "available_plans": list(available_plans),
        "detail": "No active subscription plan linked to this item. Please select a plan to renew.",
    }



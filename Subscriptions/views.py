import hmac
import hashlib
import logging
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

from LoginAccess.models import PaymentStatus, PlanTypes
from Listings.models import PropertyListing
from Enquiry.models import ContactRevealCredit
from .models import (
    BillingCycle,
    PlanRole,
    PlanType,
    ServiceProviderType,
    SubscriptionPlan,
    SubscriptionStatus,
    UserSubscription,
    calculate_gst_breakdown,
)
from .serializers import (
    SubscriptionPlanSerializer,
    SubscriptionPlanCreateUpdateSerializer,
    UserSubscriptionSerializer,
    InitiateSubscribeSerializer,
    VerifyPaymentSubscribeSerializer,
)


def _is_admin(user):
    """Helper to check if user has admin privileges across multiple role indicators."""
    if not user or not user.is_authenticated:
        return False
    return (
        getattr(user, "role", None) == "ADMIN"
        or getattr(user, "is_admin", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
    )


class SubscriptionPlanListCreateView(APIView):
    """
    GET /api/subscriptions/plans/
    Query parameters:
      - ?role=Owner / ?roleType=Owner
      - ?plan_type=POST_PLAN / ?plan_type=SUBSCRIPTION / ?planCategory=Post Plan
      - ?service_provider_type=Interior Designer
      - ?billing_cycle=MONTHLY
      - ?search=Pro
      - ?is_active=true
      - ?all=true (Admin: include inactive plans)
    """

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        qs = SubscriptionPlan.objects.all()

        role = request.query_params.get("role") or request.query_params.get("roleType")
        if not role:
            pt = request.query_params.get("planType")
            if pt and str(pt).strip().upper() in ("OWNER", "AGENT", "BUILDER", "SERVICE_PROVIDER", "SERVICE PROVIDER", "BUYER"):
                role = pt
        if role:
            role_norm = str(role).strip().upper()
            if role_norm == "SERVICE PROVIDER":
                role_norm = "SERVICE_PROVIDER"
            qs = qs.filter(role_type=role_norm)

        # Plan Type filter: SUBSCRIPTION vs POST_PLAN vs SHOW_ON_TOP vs VERIFIED_TAG
        plan_type_query = (
            request.query_params.get("plan_type")
            or request.query_params.get("planCategory")
            or request.query_params.get("category")
        )
        if not plan_type_query:
            pt = request.query_params.get("planType")
            if pt and any(k in str(pt).upper() for k in ["POST", "SUB", "TOP", "SHOW", "BOOST", "VERIF", "TAG"]):
                plan_type_query = pt

        if plan_type_query:
            pt_clean = str(plan_type_query).strip().upper().replace(" ", "_").replace("-", "_")
            if "TOP" in pt_clean or "SHOW" in pt_clean or "BOOST" in pt_clean:
                qs = qs.filter(plan_type=PlanType.SHOW_ON_TOP)
            elif "VERIF" in pt_clean or "TAG" in pt_clean:
                qs = qs.filter(plan_type=PlanType.VERIFIED_TAG)
            elif "POST" in pt_clean:
                qs = qs.filter(plan_type=PlanType.POST_PLAN)
            elif "SUB" in pt_clean:
                qs = qs.filter(plan_type=PlanType.SUBSCRIPTION)

        prov_type = request.query_params.get("service_provider_type") or request.query_params.get("serviceProviderType")
        if prov_type and str(prov_type).strip().lower() not in ("all", "any", "none", "*"):
            qs = qs.filter(service_provider_type__iexact=str(prov_type).strip())

        cycle = request.query_params.get("billing_cycle") or request.query_params.get("billingCycle")
        if cycle:
            qs = qs.filter(billing_cycle=cycle.upper())

        search = request.query_params.get("search") or request.query_params.get("q")
        if search:
            from django.db.models import Q
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(role_type__icontains=search)
                | Q(service_provider_type__icontains=search)
            )

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")
        else:
            show_all = request.query_params.get("all", "").lower() == "true"
            is_admin = _is_admin(request.user)
            if not is_admin and not show_all:
                qs = qs.filter(is_active=True)

        is_admin = _is_admin(request.user)

        # Custom/Discounted plan isolation:
        # Non-admin users can ONLY see public plans (target_user is null, is_custom is False)
        # or custom plans explicitly created for themselves!
        from django.db.models import Q, F
        now_ts = timezone.now()
        if not is_admin:
            if request.user and request.user.is_authenticated:
                qs = qs.filter(
                    (Q(target_user__isnull=True) & Q(is_custom=False))
                    | Q(target_user=request.user)
                ).filter(
                    Q(offer_expires_at__isnull=True) | Q(offer_expires_at__gt=now_ts)
                ).exclude(
                    is_custom=True, single_use=True, redemption_count__gte=F("max_redemptions")
                )
            else:
                qs = qs.filter(
                    target_user__isnull=True, is_custom=False
                ).filter(
                    Q(offer_expires_at__isnull=True) | Q(offer_expires_at__gt=now_ts)
                )
        else:
            # Admin can filter by target_user, is_custom, or tab (standard vs custom/vip)
            tab = request.query_params.get("tab") or request.query_params.get("type")
            if tab and str(tab).lower() in ("standard", "public", "general"):
                qs = qs.filter(is_custom=False, target_user__isnull=True)
            elif tab and str(tab).lower() in ("custom", "vip", "personalized", "private"):
                qs = qs.filter(is_custom=True)

            target_u = request.query_params.get("target_user") or request.query_params.get("targetUserId") or request.query_params.get("user_id")
            if target_u:
                if str(target_u).isdigit():
                    qs = qs.filter(Q(target_user__id=int(target_u)) | Q(target_user__user_id=str(target_u).strip()))
                else:
                    qs = qs.filter(target_user__user_id=str(target_u).strip())

            is_cust = request.query_params.get("is_custom") or request.query_params.get("isCustom")
            if is_cust is not None:
                qs = qs.filter(is_custom=str(is_cust).strip().lower() in ("true", "1", "yes"))

        qs = qs.order_by("display_order", "price")
        return Response(SubscriptionPlanSerializer(qs, many=True).data)

    def post(self, request):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = SubscriptionPlanCreateUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        plan = serializer.save()
        return Response(SubscriptionPlanSerializer(plan).data, status=status.HTTP_201_CREATED)


PlanListCreateView = SubscriptionPlanListCreateView


class PlanDetailView(APIView):
    """
    GET: Public — get plan details.
    PATCH/PUT/DELETE: Admin only — update or delete plan.
    """

    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT", "DELETE"):
            return [IsAuthenticated()]
        return [AllowAny()]

    def _get_plan(self, pk):
        return SubscriptionPlan.objects.filter(pk=pk).first()

    def get(self, request, pk):
        plan = self._get_plan(pk)
        if not plan:
            return Response({"detail": "Plan not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(SubscriptionPlanSerializer(plan).data)

    def patch(self, request, pk):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        plan = self._get_plan(pk)
        if not plan:
            return Response({"detail": "Plan not found."}, status=status.HTTP_404_NOT_FOUND)

        old_reveals = plan.max_contact_reveals or 0
        serializer = SubscriptionPlanCreateUpdateSerializer(plan, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        updated_plan = serializer.save()

        # Problem 3 Fix: If contact reveals increased, top up active subscribers' credits
        new_reveals = updated_plan.max_contact_reveals or 0
        diff = new_reveals - old_reveals
        if diff > 0:
            from django.db.models import Q
            now = timezone.now()
            active_subs = UserSubscription.objects.filter(
                plan=updated_plan,
                status=SubscriptionStatus.ACTIVE,
            ).filter(
                Q(expires_at__isnull=True) | Q(expires_at__gt=now)
            )
            for sub in active_subs:
                sub.max_contact_reveals = new_reveals
                sub.save(update_fields=["max_contact_reveals"])
                credit, _ = ContactRevealCredit.objects.get_or_create(buyer=sub.user)
                credit.credits_total += diff
                credit.save(update_fields=["credits_total", "updated_at"])

        return Response(SubscriptionPlanSerializer(updated_plan).data)

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        plan = self._get_plan(pk)
        if not plan:
            return Response({"detail": "Plan not found."}, status=status.HTTP_404_NOT_FOUND)
        plan_name = plan.name

        # Problem 2 Fix: If plan has existing subscribers, gracefully auto-deactivate it
        has_subscribers = UserSubscription.objects.filter(plan=plan).exists()
        if has_subscribers:
            plan.is_active = False
            plan.save(update_fields=["is_active", "updated_at"])
            return Response(
                {
                    "message": f'Plan "{plan_name}" has active subscribers and cannot be permanently deleted. It has been automatically deactivated so new users cannot purchase it.',
                    "detail": "Plan deactivated successfully.",
                    "action": "deactivated",
                    "status": False,
                    "is_active": False,
                    "plan": SubscriptionPlanSerializer(plan).data,
                },
                status=status.HTTP_200_OK,
            )

        from django.db.models import ProtectedError
        try:
            plan.delete()
        except ProtectedError:
            plan.is_active = False
            plan.save(update_fields=["is_active", "updated_at"])
            return Response(
                {
                    "message": f'Plan "{plan_name}" has subscribers and was deactivated instead.',
                    "action": "deactivated",
                    "is_active": False,
                },
                status=status.HTTP_200_OK,
            )
        return Response({
            "message": f'Plan "{plan_name}" deleted successfully!',
            "detail": "Plan deleted successfully."
        }, status=status.HTTP_200_OK)


class PlanToggleStatusView(APIView):
    """
    POST/PATCH: Admin only — toggles active status (status/is_active) of a plan.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        plan = SubscriptionPlan.objects.filter(pk=pk).first()
        if not plan:
            return Response({"detail": "Plan not found."}, status=status.HTTP_404_NOT_FOUND)

        plan.is_active = not plan.is_active
        plan.save(update_fields=["is_active", "updated_at"])
        action_verb = "activated" if plan.is_active else "deactivated"
        return Response({
            "message": f'Plan "{plan.name}" {action_verb} successfully!',
            "status": plan.is_active,
            "is_active": plan.is_active,
            "plan": SubscriptionPlanSerializer(plan).data,
        }, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        return self.post(request, pk)


class MySubscriptionView(APIView):
    """
    GET: Authenticated — returns current user's active subscription, days remaining, and quota usage
    strictly following Admin Subscription Configuration settings.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .services import get_or_assign_user_subscription, get_user_taken_and_available_plans

        user = request.user
        summary = get_user_taken_and_available_plans(user)
        active_sub = get_or_assign_user_subscription(user)
        if not active_sub and summary.get("active_subscriptions"):
            first_act_id = summary["active_subscriptions"][0].get("id")
            if first_act_id:
                active_sub = UserSubscription.objects.select_related("plan").filter(pk=first_act_id).first()

        # Real-time deactivation of past-due property listings
        PropertyListing.objects.filter(
            is_active=True,
            expires_at__isnull=False,
            expires_at__lte=timezone.now(),
        ).update(is_active=False)

        # Quota stats
        active_listings_count = PropertyListing.objects.filter(user=user.user_id, is_active=True).count()
        credit, _ = ContactRevealCredit.objects.get_or_create(buyer=user)

        has_pending_link = bool(getattr(user, "payment_link", None) and getattr(user, "payment_status", None) == PaymentStatus.PENDING)
        payment_link = getattr(user, "payment_link", "") or ""
        payment_link_id = getattr(user, "payment_link_id", "") or ""

        pending_sub = UserSubscription.objects.select_related("plan").filter(
            user=user,
            status=SubscriptionStatus.PENDING_PAYMENT,
        ).order_by("-id").first()
        pending_plan_data = None
        pending_plan_name = ""
        pending_amount = 0.0
        pending_base_amount = 0.0
        pending_gst_amount = 0.0
        has_pending_plan = False
        if pending_sub and pending_sub.plan:
            pending_plan_data = SubscriptionPlanSerializer(pending_sub.plan).data
            pending_plan_name = pending_sub.plan.name
            p_base, _, p_gst, p_total = calculate_gst_breakdown(
                pending_sub.plan.price, getattr(pending_sub.plan, "gst_percentage", 0)
            )
            pending_base_amount = float(p_base)
            pending_gst_amount = float(p_gst)
            pending_amount = float(p_total)
            has_pending_plan = True
            if not payment_link and pending_sub.payment_link:
                payment_link = pending_sub.payment_link
                payment_link_id = pending_sub.payment_link_id
                has_pending_link = True

        max_allowed = summary.get("total_allowed_listings", 0)
        remaining = summary.get("remaining_listings", 0)
        can_post = summary.get("can_post_listing", False)
        listing_duration = active_sub.effective_listing_duration_days if (active_sub and active_sub.plan) else 30

        display_plan_name = None
        if active_sub and active_sub.plan:
            display_plan_name = active_sub.plan.name
        elif has_pending_link and pending_plan_name:
            display_plan_name = pending_plan_name

        has_active_sub = bool(active_sub and active_sub.plan) or bool(summary.get("has_active_subscription"))
        has_any_active_plan = bool(summary.get("has_active_plan"))

        return Response({
            "has_active_subscription": has_active_sub,
            "has_active_plan": has_any_active_plan,
            "can_post_listing": can_post,
            "subscription": UserSubscriptionSerializer(active_sub).data if active_sub else None,
            "current_plan": display_plan_name,
            "plan_name": display_plan_name or "",
            "active_plan": active_sub.plan.name if (active_sub and active_sub.plan) else "",
            "active_plan_name": active_sub.plan.name if (active_sub and active_sub.plan) else "",
            "days_remaining": active_sub.days_remaining if active_sub else 0,
            "has_pending_payment_link": has_pending_link,
            "has_pending_plan": has_pending_plan,
            "payment_link": payment_link,
            "payment_link_id": payment_link_id,
            "pending_plan": pending_plan_data,
            "pending_plan_name": pending_plan_name,
            "pending_payment_amount": pending_amount,
            "pending_base_amount": pending_base_amount,
            "pending_gst_amount": pending_gst_amount,
            "assigned_plan": pending_plan_data or (SubscriptionPlanSerializer(active_sub.plan).data if (active_sub and active_sub.plan) else None),
            "pending_subscription": UserSubscriptionSerializer(pending_sub).data if pending_sub else None,
            # Complete Taken Plans list & by-type breakdown
            "taken_plans": summary.get("taken_plans", []),
            "taken_plans_by_type": summary.get("taken_plans_by_type", {}),
            # Complete Available Plans list & by-type breakdown
            "available_plans": summary.get("available_plans", []),
            "available_plans_by_type": summary.get("available_plans_by_type", {}),
            # Active subscriptions list & categorized active plans
            "active_subscriptions": summary.get("active_subscriptions", []),
            "pending_subscriptions": summary.get("pending_subscriptions", []),
            "current_subscription_plan": summary.get("current_subscription_plan"),
            "current_post_plan": summary.get("current_post_plan"),
            "current_verified_tag_plan": summary.get("current_verified_tag_plan"),
            "current_show_on_top_plan": summary.get("current_show_on_top_plan"),
            "has_active_post_plan": summary.get("has_active_post_plan", False),
            "has_active_verified_tag": summary.get("has_active_verified_tag", False),
            "has_active_show_on_top": summary.get("has_active_show_on_top", False),
            "quota_usage": {
                "active_listings": active_listings_count,
                "max_listings_allowed": max_allowed,
                "remaining_listings": remaining,
                "listing_duration_days": listing_duration,
                "contact_reveal_credits_remaining": credit.credits_remaining,
            },
        })


class AvailableSubscriptionPlansView(APIView):
    """
    GET /api/subscriptions/plans/available/ (alias: /api/auth/profile/subscription-plans/)
    Returns the active subscription plans configured by Admin for the authenticated user's role
    (e.g., Service Provider category like Plumbing, Painting, Electrical, etc.).
    Marks `is_selected: True` for the plan currently chosen/pending by the user.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            user = None

        # Allow resolving specific user via ?user_id= or ?userId=
        user_id_param = request.query_params.get("user_id") or request.query_params.get("userId")
        if user_id_param:
            from LoginAccess.models import Admin
            resolved_user = (
                Admin.objects.filter(Q(user_id=user_id_param) | Q(id=user_id_param)).first()
                if str(user_id_param).isdigit()
                else Admin.objects.filter(user_id=user_id_param).first()
            )
            if resolved_user:
                user = resolved_user

        role_param = request.query_params.get("role") or request.query_params.get("role_type") or request.query_params.get("roleType")
        if role_param:
            role = str(role_param).strip().upper()
        elif user and getattr(user, "role", None):
            role = user.role
        else:
            role = "BUYER"

        role_norm = str(role).strip().upper().replace(" ", "_").replace("-", "_")
        if role_norm in ("BUILDER_AGENT", "AGENT", "BUILDERAGENT"):
            role_norm = "AGENT"
        elif role_norm in ("SERVICEPROVIDER", "SERVICE_PROVIDER"):
            role_norm = "SERVICE_PROVIDER"
        elif role_norm in ("BUYER", "OWNER", "BUILDER"):
            role_norm = role_norm

        # Check Service Provider category
        sp_category = None
        if user:
            try:
                from ServiceProvider.models import ServiceProviderProfile
                sp_profile = ServiceProviderProfile.objects.filter(user=user).first()
                if sp_profile and sp_profile.category:
                    sp_category = sp_profile.category
            except Exception:
                pass

        from django.db.models import Q, F
        now_ts = timezone.now()
        if user:
            qs = SubscriptionPlan.objects.filter(is_active=True).filter(
                (
                    (Q(role_type=role_norm) | Q(role_type__iexact=role))
                    & (Q(target_user__isnull=True) & Q(is_custom=False))
                )
                | Q(target_user=user)
            ).filter(
                Q(offer_expires_at__isnull=True) | Q(offer_expires_at__gt=now_ts)
            ).exclude(
                is_custom=True, single_use=True, redemption_count__gte=F("max_redemptions")
            )
        else:
            qs = SubscriptionPlan.objects.filter(is_active=True).filter(
                (Q(role_type=role_norm) | Q(role_type__iexact=role))
                & Q(target_user__isnull=True)
                & Q(is_custom=False)
            ).filter(
                Q(offer_expires_at__isnull=True) | Q(offer_expires_at__gt=now_ts)
            )

        # Filter by plan_type if requested (Subscription Plan vs Post Plan vs Show on Top vs Verified Tag)
        plan_type_query = (
            request.query_params.get("plan_type")
            or request.query_params.get("planCategory")
            or request.query_params.get("category")
        )
        if not plan_type_query:
            pt = request.query_params.get("planType")
            if pt and any(k in str(pt).upper() for k in ["POST", "SUB", "TOP", "SHOW", "BOOST", "VERIF", "TAG"]):
                plan_type_query = pt

        if plan_type_query:
            pt_clean = str(plan_type_query).strip().upper().replace(" ", "_").replace("-", "_")
            if "TOP" in pt_clean or "SHOW" in pt_clean or "BOOST" in pt_clean:
                qs = qs.filter(plan_type=PlanType.SHOW_ON_TOP)
            elif "VERIF" in pt_clean or "TAG" in pt_clean:
                qs = qs.filter(plan_type=PlanType.VERIFIED_TAG)
            elif "POST" in pt_clean:
                qs = qs.filter(plan_type=PlanType.POST_PLAN)
            elif "SUB" in pt_clean:
                qs = qs.filter(plan_type=PlanType.SUBSCRIPTION)

        # Support pricing filter (FREE vs PAID)
        pricing_tier = (
            request.query_params.get("pricing_type")
            or request.query_params.get("tier")
            or request.query_params.get("payment_type")
        )
        if not pricing_tier and plan_type_query and str(plan_type_query).strip().upper() in ("FREE", "PAID"):
            pricing_tier = str(plan_type_query).strip().upper()

        if pricing_tier:
            tier_clean = str(pricing_tier).strip().upper()
            if tier_clean == "FREE":
                qs = qs.filter(price=0)
            elif tier_clean == "PAID":
                qs = qs.filter(price__gt=0)

        if sp_category and role_norm != "SERVICE_PROVIDER":
            cat_qs = qs.filter(
                Q(service_provider_type__icontains=sp_category)
                | Q(name__icontains=sp_category)
            )
            if cat_qs.exists():
                other_qs = qs.exclude(id__in=cat_qs.values_list("id", flat=True))
                plans = list(cat_qs.order_by("display_order", "price")) + list(other_qs.order_by("display_order", "price"))
            else:
                plans = list(qs.order_by("display_order", "price"))
        else:
            plans = list(qs.order_by("display_order", "price"))

        if user:
            plans.sort(
                key=lambda p: (
                    0 if getattr(p, "target_user_id", None) == user.id else 1,
                    p.display_order if p.display_order is not None else 1,
                    p.price or 0,
                )
            )

        from .services import get_user_taken_and_available_plans

        summary = get_user_taken_and_available_plans(user) if user else {}
        active_plan_ids = {s.get("plan_id") for s in summary.get("active_subscriptions", []) if s.get("plan_id")}
        pending_plan_ids = {s.get("plan_id") for s in summary.get("pending_subscriptions", []) if s.get("plan_id")}
        any_taken_map = {s.get("plan_id"): s for s in summary.get("taken_plans", []) if s.get("plan_id")}

        user_payment_link = getattr(user, "payment_link", "") or ""
        user_payment_status = getattr(user, "payment_status", "")
        user_has_pending = bool(user_payment_link and str(user_payment_status).upper() in ("PENDING", "PENDING_PAYMENT", ""))

        result = []
        for p in plans:
            p_data = SubscriptionPlanSerializer(p).data
            matching_taken = any_taken_map.get(p.id)
            is_cur_active = p.id in active_plan_ids
            is_pend = p.id in pending_plan_ids
            is_taken = bool(matching_taken) or is_cur_active or is_pend
            taken_st = matching_taken.get("status") if matching_taken else ("ACTIVE" if is_cur_active else ("PENDING_PAYMENT" if is_pend else None))
            sub_id = matching_taken.get("id") if matching_taken else None
            d_rem = matching_taken.get("days_remaining", 0) if matching_taken else 0
            exp_dt = matching_taken.get("expires_at") if matching_taken else None

            is_sel = is_cur_active or is_pend
            p_data["is_taken"] = is_taken
            p_data["isTaken"] = is_taken
            p_data["taken_status"] = taken_st
            p_data["takenStatus"] = taken_st
            p_data["is_selected"] = is_sel
            p_data["isSelected"] = is_sel
            p_data["is_current_active"] = is_cur_active
            p_data["isCurrentActive"] = is_cur_active
            p_data["is_pending_payment"] = is_pend
            p_data["isPendingPayment"] = is_pend
            p_data["user_subscription_id"] = sub_id
            p_data["userSubscriptionId"] = sub_id
            p_data["days_remaining"] = d_rem
            p_data["daysRemaining"] = d_rem
            p_data["expires_at"] = exp_dt
            p_data["expiresAt"] = exp_dt

            if is_pend and (user_payment_link or (matching_taken and matching_taken.get("payment_link"))):
                plink = user_payment_link or matching_taken.get("payment_link")
                p_data["has_pending_payment_link"] = True
                p_data["hasPendingPaymentLink"] = True
                p_data["payment_link"] = plink
                p_data["paymentLink"] = plink
            else:
                p_data["has_pending_payment_link"] = False
                p_data["hasPendingPaymentLink"] = False
                p_data["payment_link"] = None
                p_data["paymentLink"] = None

            # Dynamic Free Trial Eligibility check
            is_free = (p.price == 0)
            has_exhausted_trial = False
            eligibility_msg = ""
            if is_free and user:
                from .services import has_user_claimed_free_trial, get_service_provider_remaining_slots, get_user_remaining_listing_slots
                if has_user_claimed_free_trial(user):
                    if getattr(p, "role_type", "") == PlanRole.SERVICE_PROVIDER:
                        slot_info = get_service_provider_remaining_slots(user)
                    else:
                        slot_info = get_user_remaining_listing_slots(user)
                    active_sub = slot_info.get("active_subscription")
                    if slot_info.get("has_quota") and active_sub and active_sub.plan_id == p.id:
                        has_exhausted_trial = False
                        rem_slots = slot_info.get("slots_remaining", 0)
                        eligibility_msg = f"Active plan: {rem_slots} listing slot(s) remaining."
                    else:
                        has_exhausted_trial = True
                        eligibility_msg = "Complimentary free trial already claimed."

            p_data["is_eligible"] = not has_exhausted_trial
            p_data["isEligible"] = not has_exhausted_trial
            p_data["eligibility_message"] = eligibility_msg
            p_data["eligibilityMessage"] = eligibility_msg

            result.append(p_data)

        # Check if caller requested envelope / detailed format
        wrap_format = (
            request.query_params.get("wrap", "").lower() in ("true", "1")
            or request.query_params.get("envelope", "").lower() in ("true", "1")
            or request.query_params.get("include_taken", "").lower() in ("true", "1")
            or request.query_params.get("format", "").lower() in ("details", "detail", "full", "envelope")
        )

        if wrap_format:
            return Response({
                "available_plans": result,
                "available_plans_by_type": summary.get("available_plans_by_type", {}),
                "taken_plans": summary.get("taken_plans", []),
                "taken_plans_by_type": summary.get("taken_plans_by_type", {}),
                "active_subscriptions": summary.get("active_subscriptions", []),
                "pending_subscriptions": summary.get("pending_subscriptions", []),
                "current_subscription_plan": summary.get("current_subscription_plan"),
                "current_post_plan": summary.get("current_post_plan"),
                "current_verified_tag_plan": summary.get("current_verified_tag_plan"),
                "current_show_on_top_plan": summary.get("current_show_on_top_plan"),
                "has_active_subscription": summary.get("has_active_subscription", False),
                "has_active_post_plan": summary.get("has_active_post_plan", False),
                "has_active_verified_tag": summary.get("has_active_verified_tag", False),
                "has_active_show_on_top": summary.get("has_active_show_on_top", False),
            }, status=status.HTTP_200_OK)

        return Response(result, status=status.HTTP_200_OK)


class UserSelectPlanView(APIView):
    """
    POST /api/subscriptions/select-plan/ (alias: /api/auth/profile/select-plan/)
    User clicks/selects a subscription plan in their Profile Settings / Subscription section.
    1. Sets/updates UserSubscription with status="PENDING_PAYMENT".
    2. Updates user.plan_type="PAID" and user.payment_status="PENDING".
    3. Dispatches In-App Notification to Admin: Client selected plan, ready for payment generation.
    4. Auto-fills all data when Admin opens "Generate Payment" in Manage Clients.
    """
    permission_classes = [AllowAny]

    def _resolve_user(self, request):
        if getattr(request, "user", None) and request.user.is_authenticated:
            return request.user
        user_id = request.data.get("user_id") or request.data.get("userId")
        if user_id:
            from LoginAccess.models import Admin
            u = Admin.objects.filter(user_id=user_id).first()
            if not u and str(user_id).isdigit():
                u = Admin.objects.filter(pk=int(user_id)).first()
            if u:
                return u
        from LoginAccess.views import _resolve_profile_user
        return _resolve_profile_user(request)

    def post(self, request):
        user = self._resolve_user(request)
        if not user:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        plan_id = request.data.get("plan_id") or request.data.get("planId")
        if not plan_id:
            return Response({"detail": "plan_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        plan = SubscriptionPlan.objects.filter(pk=plan_id, is_active=True).first()
        if not plan:
            return Response({"detail": "Specified subscription plan not found or inactive."}, status=status.HTTP_404_NOT_FOUND)

        if plan.target_user and plan.target_user != user:
            return Response({"detail": "This personalized plan is not available for your account."}, status=status.HTTP_403_FORBIDDEN)

        if not plan.is_offer_valid:
            return Response(
                {"detail": "This personalized plan has expired or reached its maximum redemptions."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 1. If Free Plan (₹0) — activate directly
        if plan.price == 0:
            old_qs = UserSubscription.objects.filter(user=user, status=SubscriptionStatus.ACTIVE)
            if plan.plan_type == PlanType.SUBSCRIPTION or not plan.plan_type:
                old_qs = old_qs.filter(plan__plan_type__in=[PlanType.SUBSCRIPTION, "", None])
            else:
                old_qs = old_qs.filter(plan__plan_type=plan.plan_type)

            for old in old_qs:
                old.status = SubscriptionStatus.CANCELLED
                old.save(update_fields=["status", "updated_at"])

            sub = UserSubscription.objects.create(
                user=user,
                plan=plan,
                started_at=timezone.now(),
                expires_at=timezone.now() + timedelta(days=plan.duration_days or 30),
                status=SubscriptionStatus.ACTIVE,
            )
            if plan.is_custom:
                plan.redemption_count = (plan.redemption_count or 0) + 1
                if plan.single_use and plan.redemption_count >= (plan.max_redemptions or 1):
                    plan.is_active = False
                plan.save(update_fields=["redemption_count", "is_active", "updated_at"])

            user.plan_type = PlanTypes.FREE
            user.payment_status = PaymentStatus.NOT_REQUIRED
            user.is_active = True
            user.save(update_fields=["plan_type", "payment_status", "is_active"])

            return Response({
                "message": f"Successfully activated {plan.name}!",
                "status": "ACTIVE",
                "is_paid": False,
                "plan": SubscriptionPlanSerializer(plan).data,
                "subscription": UserSubscriptionSerializer(sub).data,
            }, status=status.HTTP_200_OK)

        # 2. Paid Plan — Direct Razorpay Order Generation
        razorpay_key = getattr(settings, "RAZORPAY_KEY_ID", "")
        razorpay_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        from Payments.invoice_utils import resolve_effective_gst_percentage
        base_p, gst_pct, gst_amt, total_p = calculate_gst_breakdown(
            plan.price, resolve_effective_gst_percentage(plan=plan)
        )
        amount_paise = int(total_p * 100)
        currency = plan.currency or "INR"

        order_id = None
        is_mock_key = not razorpay_key or str(razorpay_key).startswith("mock") or str(razorpay_key).startswith("rzp_test_CityNestMock")
        if not is_mock_key:
            try:
                from LoginAccess.services import RazorpayClient
                client = RazorpayClient(key_id=razorpay_key, key_secret=razorpay_secret)
                receipt = f"sub_{user.user_id}_{plan.id}"[:40]
                rp_order = client.create_order(
                    amount=amount_paise,
                    currency=currency,
                    receipt=receipt,
                    notes={"user_id": str(user.user_id), "plan_id": str(plan.id)},
                )
                order_id = rp_order["id"]
            except Exception as e:
                logger.error(f"Razorpay subscription order creation failed for user {user.user_id}: {e}")
                return Response(
                    {"detail": f"Failed to create Razorpay payment order: {str(e)}", "code": "GATEWAY_ERROR"},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
        else:
            order_id = f"order_mock_{user.user_id}_{plan.id}_{int(timezone.now().timestamp())}"

        # Match pending subscription with the SAME plan_type
        sub = UserSubscription.objects.filter(
            user=user,
            status=SubscriptionStatus.PENDING_PAYMENT,
            plan__plan_type=plan.plan_type,
        ).first()
        if sub:
            sub.plan = plan
            sub.razorpay_order_id = order_id
            sub.save(update_fields=["plan", "razorpay_order_id", "updated_at"])
        else:
            sub = UserSubscription.objects.create(
                user=user,
                plan=plan,
                started_at=timezone.now(),
                status=SubscriptionStatus.PENDING_PAYMENT,
                razorpay_order_id=order_id,
            )

        user.plan_type = PlanTypes.PAID
        user.payment_status = PaymentStatus.PENDING
        user._role_plan = plan
        user.save(update_fields=["plan_type", "payment_status"])

        return Response({
            "message": f'Order generated for "{plan.name}". Please proceed with payment.',
            "status": "PENDING_PAYMENT",
            "is_paid": False,
            "requires_payment": True,
            "order_id": order_id,
            "razorpay_order_id": order_id,
            "amount": float(total_p),
            "amount_paise": amount_paise,
            "price": float(base_p),
            "base_price": float(base_p),
            "gst_percentage": float(gst_pct),
            "gst_amount": float(gst_amt),
            "total_price": float(total_p),
            "currency": currency,
            "razorpay_key_id": razorpay_key,
            "duration_days": plan.duration_days,
            "plan_id": plan.id,
            "plan_name": plan.name,
            "plan": SubscriptionPlanSerializer(plan).data,
            "subscription": UserSubscriptionSerializer(sub).data,
        }, status=status.HTTP_200_OK)


class InitiateSubscribeView(APIView):
    """
    POST: Authenticated — subscribe to a plan.
    - Free plan (₹0): Activates immediately.
    - Paid plan: Generates Razorpay Order ID for frontend checkout.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = InitiateSubscribeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        plan_id = serializer.validated_data.get("plan_id")
        if not plan_id:
            from .services import get_role_plan_filter
            user_role = get_role_plan_filter(getattr(request.user, "role", None))
            plan = SubscriptionPlan.objects.filter(role_type=user_role, is_active=True).first()
            if not plan:
                plan = SubscriptionPlan.objects.filter(is_active=True).first()
        else:
            plan = SubscriptionPlan.objects.filter(pk=plan_id, is_active=True).first()

        if not plan:
            return Response({"detail": "Plan not found or inactive."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if plan.target_user and plan.target_user != user:
            return Response({"detail": "This personalized plan is not available for your account."}, status=status.HTTP_403_FORBIDDEN)

        if not plan.is_offer_valid:
            return Response(
                {"detail": "This personalized plan has expired or reached its maximum redemptions."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 1. FREE PLAN (₹0) — Activate directly
        if plan.price == 0:
            from django.db.models import Q
            existing_sub = UserSubscription.objects.filter(
                user=user,
                status=SubscriptionStatus.ACTIVE,
                plan=plan,
            ).filter(
                Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
            ).first()
            days = plan.duration_days or 30
            if existing_sub and existing_sub.expires_at:
                sub_expires = existing_sub.expires_at + timedelta(days=days)
            elif plan.billing_cycle == "LIFETIME":
                sub_expires = None
            else:
                sub_expires = timezone.now() + timedelta(days=days)

            for old_sub in UserSubscription.objects.filter(user=user, status=SubscriptionStatus.ACTIVE):
                old_sub.status = SubscriptionStatus.CANCELLED
                old_sub.save(update_fields=["status", "updated_at"])
            sub = UserSubscription.objects.create(
                user=user,
                plan=plan,
                started_at=timezone.now(),
                expires_at=sub_expires,
                status=SubscriptionStatus.ACTIVE,
            )
            if plan.is_custom:
                plan.redemption_count = (plan.redemption_count or 0) + 1
                if plan.single_use and plan.redemption_count >= (plan.max_redemptions or 1):
                    plan.is_active = False
                plan.save(update_fields=["redemption_count", "is_active", "updated_at"])

            # Sync user model status and expiry dates
            user.plan_type = PlanTypes.FREE
            user.payment_status = PaymentStatus.NOT_REQUIRED
            user.plan_started_at = sub.started_at
            trial_days = getattr(plan, "trial_days", 0) or 0
            if trial_days > 0:
                user.trial_ends_at = sub.started_at + timedelta(days=trial_days)
            user.subscription_ends_at = sub.expires_at
            user.save(
                update_fields=[
                    "plan_type",
                    "payment_status",
                    "plan_started_at",
                    "trial_ends_at",
                    "subscription_ends_at",
                ]
            )

            # Add free contact credits for buyer
            reveals = plan.max_contact_reveals or 0
            if reveals > 0:
                credit, created = ContactRevealCredit.objects.get_or_create(
                    buyer=user,
                    defaults={"credits_total": reveals, "credits_used": 0},
                )
                if not created:
                    credit.credits_total += reveals
                    credit.save(update_fields=["credits_total", "updated_at"])

            return Response(
                {
                    "message": f"Successfully activated {plan.name}!",
                    "is_paid": False,
                    "subscription": UserSubscriptionSerializer(sub).data,
                },
                status=status.HTTP_201_CREATED,
            )

        # 2. PAID PLAN — Create Razorpay Order
        razorpay_key = getattr(settings, "RAZORPAY_KEY_ID", "")
        razorpay_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        from Payments.invoice_utils import resolve_effective_gst_percentage
        base_p, gst_pct, gst_amt, total_p = calculate_gst_breakdown(
            plan.price, resolve_effective_gst_percentage(plan=plan)
        )
        amount_paise = int(total_p * 100)
        currency = plan.currency or "INR"

        order_id = None
        is_mock_key = not razorpay_key or str(razorpay_key).startswith("mock") or str(razorpay_key).startswith("rzp_test_CityNestMock")
        if not is_mock_key:
            try:
                from LoginAccess.services import RazorpayClient
                client = RazorpayClient(key_id=razorpay_key, key_secret=razorpay_secret)
                receipt = f"sub_{user.user_id}_{plan.id}"[:40]
                rp_order = client.create_order(
                    amount=amount_paise,
                    currency=currency,
                    receipt=receipt,
                    notes={"user_id": str(user.user_id), "plan_id": str(plan.id)},
                )
                order_id = rp_order["id"]
            except Exception as e:
                logger.error(f"Razorpay initiate subscribe order creation failed for user {user.user_id}: {e}")
                return Response(
                    {"detail": f"Failed to create Razorpay payment order: {str(e)}", "code": "GATEWAY_ERROR"},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
        else:
            order_id = f"order_mock_{user.user_id}_{int(timezone.now().timestamp())}"

        return Response(
            {
                "is_paid": True,
                "order_id": order_id,
                "amount": float(total_p),
                "amount_paise": amount_paise,
                "base_price": float(base_p),
                "gst_percentage": float(gst_pct),
                "gst_amount": float(gst_amt),
                "total_price": float(total_p),
                "currency": plan.currency,
                "razorpay_key_id": razorpay_key,
                "plan": SubscriptionPlanSerializer(plan).data,
            },
            status=status.HTTP_200_OK,
        )


class VerifyPaymentSubscribeView(APIView):
    """
    POST: Authenticated — verifies Razorpay payment and activates subscription.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = VerifyPaymentSubscribeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        plan_id = data.get("plan_id")
        if not plan_id:
            from .services import get_role_plan_filter
            user_role = get_role_plan_filter(getattr(request.user, "role", None))
            plan = SubscriptionPlan.objects.filter(role_type=user_role, is_active=True).first()
            if not plan:
                plan = SubscriptionPlan.objects.filter(is_active=True).first()
        else:
            plan = SubscriptionPlan.objects.filter(pk=plan_id).first()

        if not plan:
            return Response({"detail": "Plan not found."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if plan.target_user and plan.target_user != user:
            return Response({"detail": "This personalized plan is not available for your account."}, status=status.HTTP_403_FORBIDDEN)

        if not plan.is_offer_valid:
            return Response(
                {"detail": "This personalized plan has expired or reached its maximum redemptions."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        import uuid
        order_id = data.get("razorpay_order_id") or f"order_mock_{user.user_id}_{uuid.uuid4().hex[:8]}"
        payment_id = data.get("razorpay_payment_id") or f"pay_mock_{user.user_id}_{uuid.uuid4().hex[:8]}"
        signature = data.get("razorpay_signature") or ""
        razorpay_key = getattr(settings, "RAZORPAY_KEY_ID", "")
        razorpay_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        is_live_key = razorpay_key and razorpay_secret and not str(razorpay_key).startswith("rzp_test_CityNestMock")

        # Verify signature if secret configured and signature provided
        if is_live_key:
            if not signature:
                return Response({"detail": "Payment verification failed: Missing Razorpay signature."}, status=status.HTTP_400_BAD_REQUEST)
            msg = f"{order_id}|{payment_id}".encode("utf-8")
            expected_sig = hmac.new(razorpay_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, signature):
                return Response({"detail": "Invalid Razorpay payment signature."}, status=status.HTTP_400_BAD_REQUEST)
        elif razorpay_secret and signature:
            msg = f"{order_id}|{payment_id}".encode("utf-8")
            expected_sig = hmac.new(razorpay_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, signature):
                return Response({"detail": "Invalid Razorpay payment signature."}, status=status.HTTP_400_BAD_REQUEST)

        # Check if extending an active subscription to the same plan (including lifetime)
        from django.db.models import Q
        existing_sub = UserSubscription.objects.filter(
            user=user,
            status=SubscriptionStatus.ACTIVE,
            plan=plan,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        ).first()
        days = plan.duration_days or 30
        if existing_sub and existing_sub.expires_at:
            sub_expires = existing_sub.expires_at + timedelta(days=days)
        elif plan.billing_cycle == "LIFETIME":
            sub_expires = None
        else:
            sub_expires = timezone.now() + timedelta(days=days)

        # Cancel previous active subscriptions of the SAME plan_type (saving each instance to fire post_save signals)
        old_subs_qs = UserSubscription.objects.filter(user=user, status=SubscriptionStatus.ACTIVE)
        if plan.plan_type == PlanType.SUBSCRIPTION or not plan.plan_type:
            old_subs_qs = old_subs_qs.filter(plan__plan_type__in=[PlanType.SUBSCRIPTION, "", None])
        elif plan.plan_type == PlanType.VERIFIED_TAG:
            old_subs_qs = old_subs_qs.filter(plan=plan)
        elif plan.plan_type == PlanType.SHOW_ON_TOP:
            old_subs_qs = old_subs_qs.filter(plan__plan_type=PlanType.SHOW_ON_TOP)
        elif plan.plan_type == PlanType.POST_PLAN:
            # Post booster packs stack additively and should NOT cancel existing active post plans
            old_subs_qs = old_subs_qs.none()

        for old_sub in old_subs_qs:
            old_sub.status = SubscriptionStatus.CANCELLED
            old_sub.save(update_fields=["status", "updated_at"])

        # Create new active subscription
        sub = UserSubscription.objects.create(
            user=user,
            plan=plan,
            started_at=timezone.now(),
            expires_at=sub_expires,
            status=SubscriptionStatus.ACTIVE,
            razorpay_order_id=order_id,
            razorpay_payment_id=payment_id,
        )

        # Record PaymentTransaction in ledger for invoice/GST tracking
        if plan.price and plan.price > 0:
            try:
                from Payments.models import (
                    PaymentTransaction,
                    PaymentPurpose,
                    PaymentStatus as TxnPaymentStatus,
                    PaymentMethod,
                )
                from Payments.invoice_utils import resolve_effective_gst_percentage
                base_p, gst_pct_q, gst_amt, total_p = calculate_gst_breakdown(
                    plan.price, resolve_effective_gst_percentage(plan=plan)
                )
                PaymentTransaction.objects.update_or_create(
                    gateway_order_id=order_id or f"sub_{sub.id}",
                    defaults={
                        "user": user,
                        "purpose": PaymentPurpose.SUBSCRIPTION,
                        "plan_type": getattr(plan, "plan_type", PlanType.SUBSCRIPTION) or PlanType.SUBSCRIPTION,
                        "subscription": sub,
                        "reference_id": f"SUB_{sub.id}_{plan.id}",
                        "description": f"Subscription Plan: {plan.name}",
                        "amount": base_p,
                        "gst_percentage": gst_pct_q,
                        "gst_amount": gst_amt,
                        "total_amount": total_p,
                        "currency": plan.currency or "INR",
                        "status": TxnPaymentStatus.SUCCESS,
                        "payment_method": PaymentMethod.RAZORPAY,
                        "gateway_payment_id": payment_id or "",
                        "gateway_signature": signature or "",
                        "is_fulfilled": True,
                    },
                )
            except Exception as txn_err:
                logger.warning("Failed to record PaymentTransaction for subscription %s: %s", sub.id, txn_err)

        # Increment redemption count and deactivate if single_use reached
        if plan.is_custom:
            plan.redemption_count = (plan.redemption_count or 0) + 1
            if plan.single_use and plan.redemption_count >= (plan.max_redemptions or 1):
                plan.is_active = False
            plan.save(update_fields=["redemption_count", "is_active", "updated_at"])

        # Clean up any pending subscription for this plan
        UserSubscription.objects.filter(
            user=user,
            status=SubscriptionStatus.PENDING_PAYMENT,
            plan=plan,
        ).delete()

        # Update user plan type, payment status, and subscription dates on Admin model
        user.plan_type = PlanTypes.PAID
        user.payment_status = PaymentStatus.PAID
        user.razorpay_order_id = order_id
        user.razorpay_payment_id = payment_id
        fields_to_update = ["plan_type", "payment_status", "razorpay_order_id", "razorpay_payment_id"]
        if plan.plan_type in [PlanType.SUBSCRIPTION, "", None] or not user.subscription_ends_at:
            user.plan_started_at = sub.started_at
            user.subscription_ends_at = sub.expires_at
            fields_to_update.extend(["plan_started_at", "subscription_ends_at"])
        user.save(update_fields=fields_to_update)

        # Auto-activate & link pending property listings for this user under the new subscription
        try:
            from Listings.models import PropertyListing
            from Listings.utils import calculate_end_of_day_expiry
            now_ts = timezone.now()
            listing_dur = plan.listing_duration_days or plan.duration_days or 30
            pending_listings = PropertyListing.objects.filter(
                user=user.user_id,
            ).filter(
                Q(payment_status="pending")
                | Q(requires_payment=True)
                | Q(user_subscription__isnull=True)
            )
            for pl in pending_listings:
                pl.user_subscription = sub
                if not pl.selected_plan:
                    pl.selected_plan = plan
                    pl.selected_plan_name = plan.name
                    pl.selected_plan_price = plan.price
                pl.payment_status = "paid" if plan.price > 0 else "not_required"
                pl.requires_payment = False
                flds = ["user_subscription", "selected_plan", "selected_plan_name", "selected_plan_price", "payment_status", "requires_payment", "updated_at"]
                if pl.moderation_status == "approved":
                    pl.is_active = True
                    if not pl.expires_at or pl.expires_at <= now_ts:
                        pl.expires_at = calculate_end_of_day_expiry(now_ts, listing_dur)
                    flds.extend(["is_active", "expires_at"])
                pl.save(update_fields=flds)
        except Exception as pl_err:
            logger.warning("Failed to link pending listings on subscription payment: %s", pl_err)

        # Add contact reveal credits for buyers
        reveals = plan.max_contact_reveals or 0
        if reveals > 0:
            credit, created = ContactRevealCredit.objects.get_or_create(
                buyer=user,
                defaults={"credits_total": reveals, "credits_used": 0},
            )
            if not created:
                credit.credits_total += reveals
                credit.save(update_fields=["credits_total", "updated_at"])

        return Response(
            {
                "message": f"Payment verified! {plan.name} is now active.",
                "subscription": UserSubscriptionSerializer(sub).data,
            },
            status=status.HTTP_200_OK,
        )


class SubscriptionHistoryView(APIView):
    """
    GET: Authenticated — returns user's past subscription history.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        subs = UserSubscription.objects.select_related("plan").filter(user=request.user)
        return Response(UserSubscriptionSerializer(subs, many=True).data)


class AdminSubscriberListView(APIView):
    """
    GET: Admin only — list all subscriptions across the platform with filters.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        # Real-time sync of past-due active subscriptions to EXPIRED
        now = timezone.now()
        past_due = UserSubscription.objects.filter(
            status=SubscriptionStatus.ACTIVE,
            expires_at__isnull=False,
            expires_at__lte=now,
        )
        for sub in past_due:
            sub.status = SubscriptionStatus.EXPIRED
            sub.save(update_fields=["status", "updated_at"])

        qs = UserSubscription.objects.select_related("user", "plan").all()

        sub_status = request.query_params.get("status")
        if sub_status:
            qs = qs.filter(status=sub_status.upper())

        role = request.query_params.get("role")
        if role:
            qs = qs.filter(plan__role_type=role.upper())

        search = request.query_params.get("search") or request.query_params.get("q")
        if search:
            s = search.strip()
            from django.db.models import Q
            qs = qs.filter(
                Q(user__name__icontains=s)
                | Q(user__email__icontains=s)
                | Q(user__mobile_number__icontains=s)
                | Q(user__user_id__icontains=s)
                | Q(plan__name__icontains=s)
            )

        qs = qs.order_by("-created_at")
        return Response(UserSubscriptionSerializer(qs, many=True).data)


class CancelSubscriptionView(APIView):
    """
    POST: Authenticated — cancels current user's active subscription.
    Can be called via /api/subscriptions/cancel/ or /api/subscriptions/my/cancel/.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        active_subs = UserSubscription.objects.filter(user=user, status=SubscriptionStatus.ACTIVE)
        if not active_subs.exists():
            return Response(
                {"detail": "No active subscription found to cancel."},
                status=status.HTTP_404_NOT_FOUND,
            )
        count = 0
        now = timezone.now()
        for sub in active_subs:
            sub.status = SubscriptionStatus.CANCELLED
            sub.auto_renew = False
            sub.save(update_fields=["status", "auto_renew", "updated_at"])
            count += 1

        # Sync user model status
        try:
            user.subscription_ends_at = now
            user.save(update_fields=["subscription_ends_at"])
        except Exception:
            pass
        return Response(
            {
                "message": "Subscription successfully cancelled.",
                "status": SubscriptionStatus.CANCELLED,
                "cancelled_count": count,
            },
            status=status.HTTP_200_OK,
        )


class ToggleAutoRenewView(APIView):
    """
    POST: Authenticated — toggles auto_renew on the user's active subscription.
    Can be called via /api/subscriptions/toggle-auto-renew/ or /api/subscriptions/my/auto-renew/.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        sub = UserSubscription.objects.filter(user=user, status=SubscriptionStatus.ACTIVE).first()
        if not sub:
            return Response(
                {"detail": "No active subscription found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        explicit = request.data.get("auto_renew") or request.data.get("autoRenew")
        if explicit is not None:
            sub.auto_renew = bool(explicit)
        else:
            sub.auto_renew = not sub.auto_renew
        sub.save(update_fields=["auto_renew", "updated_at"])
        action = "enabled" if sub.auto_renew else "disabled"
        return Response(
            {
                "message": f"Auto-renewal successfully {action}.",
                "auto_renew": sub.auto_renew,
            },
            status=status.HTTP_200_OK,
        )


class PlanTypesMetadataView(APIView):
    """
    GET /api/subscriptions/plan-types/
    Returns all 4 plan types and their display labels for frontend dropdowns:
    1. Subscription Plan (SUBSCRIPTION)
    2. Post Plan (POST_PLAN)
    3. Show on Top (SHOW_ON_TOP)
    4. Verified Tag (VERIFIED_TAG)
    """
    permission_classes = [AllowAny]

    def get(self, request):
        roles = [c[0] for c in PlanRole.choices]
        billing_cycles = [c[0] for c in BillingCycle.choices]

        plans_metadata = [
            {
                "value": PlanType.SUBSCRIPTION,
                "label": "Subscription Plan",
                "description": "Recurring monthly/yearly membership for listings and contact reveals",
                "payment_type": "RECURRING",
                "is_one_time": False,
                "applicable_fields": [
                    "planName", "roleType", "price", "gstPercentage", "billingCycle",
                    "maxListings", "contactReveals", "listingDuration", "features",
                    "displayOrder", "popularBadge", "status",
                ],
                "role_options": roles,
                "billing_cycle_options": billing_cycles,
            },
            {
                "value": PlanType.POST_PLAN,
                "label": "Post Plan",
                "description": "Pay-per-post packs for individual property listings",
                "payment_type": "PER_PACK",
                "is_one_time": False,
                "applicable_fields": [
                    "planName", "roleType", "price", "gstPercentage", "billingCycle",
                    "maxListings", "contactReveals", "listingDuration", "features",
                    "displayOrder", "popularBadge", "status",
                ],
                "role_options": roles,
                "billing_cycle_options": billing_cycles,
            },
            {
                "value": PlanType.SHOW_ON_TOP,
                "label": "Show on Top",
                "description": "Top-slot boost / featured promotion packages",
                "payment_type": "BOOST",
                "is_one_time": True,
                "applicable_fields": [
                    "planName", "roleType", "price", "gstPercentage", "durationDays",
                    "features", "displayOrder", "popularBadge", "status",
                ],
                "role_options": roles,
            },
            {
                "value": PlanType.VERIFIED_TAG,
                "label": "Verified Tag",
                "description": "One-time property physical verification fee per user role (Pay Once)",
                "payment_type": "ONE_TIME",
                "is_one_time": True,
                "pay_once": True,
                "applicable_fields": [
                    "roleType", "price", "gstPercentage", "planName", "status",
                ],
                "excluded_fields": [
                    "billingCycle", "maxListings", "features", "displayOrder",
                    "popularBadge", "durationDays", "contactReveals", "listingDuration",
                ],
                "role_options": roles,
            },
        ]

        if request.query_params.get("options") or request.query_params.get("full"):
            return Response(
                {
                    "plan_types": plans_metadata,
                    "role_types": roles,
                    "billing_cycles": billing_cycles,
                },
                status=status.HTTP_200_OK,
            )

        return Response(plans_metadata, status=status.HTTP_200_OK)


class AdminAssignPlanToUserView(APIView):
    """
    POST /api/subscriptions/admin/assign-plan/
    Admin endpoint to directly assign or create a personalized/discounted plan for a specific user.
    Supports all 4 plan types: SUBSCRIPTION, POST_PLAN, SHOW_ON_TOP, VERIFIED_TAG.

    Request Body:
    {
        "user_id": "SP1709260003",       // Target user ID or integer pk (required)
        "plan_id": 5,                     // Existing plan ID (optional if creating new on the fly)
        "discounted_price": 999.00,       // Custom price / discount override (optional)
        "original_price": 2499.00,        // Original price before discount (optional)
        "discount_label": "VIP Discount", // Discount badge/label (optional)
        "duration_days": 30,              // Custom duration days override (optional)
        "action": "activate_now",         // "activate_now" (default, free/instant) or "payment_link"
        "listing_id": "PROP12345",        // Optional property listing for SHOW_ON_TOP / VERIFIED_TAG
        "notes": "Admin granted discount" // Optional audit notes
    }
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data
        raw_user_id = (
            data.get("user_id")
            or data.get("userId")
            or data.get("target_user_id")
            or data.get("targetUserId")
        )
        if not raw_user_id:
            return Response(
                {"detail": "Target user_id is required.", "field": "user_id"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from LoginAccess.models import Admin, PlanTypes, PaymentStatus
        user = None
        if str(raw_user_id).isdigit():
            user = Admin.objects.filter(pk=int(raw_user_id)).first()
        if not user:
            user = Admin.objects.filter(user_id=str(raw_user_id).strip()).first()
        if not user:
            return Response(
                {"detail": f"Target user '{raw_user_id}' does not exist."},
                status=status.HTTP_404_NOT_FOUND,
            )

        plan_id = data.get("plan_id") or data.get("planId")
        discounted_price = (
            data.get("discounted_price")
            or data.get("discountPrice")
            or data.get("custom_price")
            or data.get("customPrice")
            or data.get("custom_amount")
            or data.get("price")
        )
        original_price = data.get("original_price") or data.get("originalPrice")
        raw_gst_pct = (
            data.get("gst_percentage")
            if data.get("gst_percentage") is not None
            else (
                data.get("gstPercentage")
                if data.get("gstPercentage") is not None
                else (data.get("gst") if data.get("gst") is not None else data.get("gstRate"))
            )
        )
        discount_label = data.get("discount_label") or data.get("discountLabel") or ""
        duration_days = data.get("duration_days") or data.get("durationDays")
        action = str(data.get("action", "activate_now")).strip().lower()
        listing_id = data.get("listing_id") or data.get("listingId")
        notes = data.get("notes") or ""

        plan = None
        if plan_id:
            plan = SubscriptionPlan.objects.filter(pk=plan_id).first()
            if not plan:
                return Response(
                    {"detail": f"Subscription plan with ID {plan_id} not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        # If discounted_price or custom duration is given, or if no plan_id passed,
        # create a custom SubscriptionPlan record tailored for this specific user.
        if discounted_price is not None or not plan:
            final_price = Decimal(str(discounted_price)) if discounted_price is not None else (plan.price if plan else Decimal("0.00"))
            orig_p = Decimal(str(original_price)) if original_price is not None else (plan.price if plan else final_price)

            if plan:
                # Clone existing plan as a private custom plan for this user
                import uuid
                from Payments.invoice_utils import resolve_effective_gst_percentage
                resolved_gst_pct = resolve_effective_gst_percentage(plan=plan, explicit_gst_percentage=raw_gst_pct)
                custom_plan = SubscriptionPlan.objects.create(
                    plan_type=plan.plan_type,
                    role_type=plan.role_type,
                    service_provider_type=plan.service_provider_type,
                    name=data.get("name") or f"{plan.name} (Custom Offer)",
                    code=f"{plan.code}-{user.user_id[:6]}-{uuid.uuid4().hex[:4]}",
                    price=final_price,
                    gst_percentage=resolved_gst_pct,
                    currency=plan.currency,
                    billing_cycle=data.get("billing_cycle") or plan.billing_cycle,
                    duration_days=int(duration_days) if duration_days else plan.duration_days,
                    trial_days=plan.trial_days,
                    max_listings=data.get("max_listings") if data.get("max_listings") is not None else plan.max_listings,
                    max_contact_reveals=data.get("max_contact_reveals") if data.get("max_contact_reveals") is not None else plan.max_contact_reveals,
                    listing_duration_days=data.get("listing_duration_days") if data.get("listing_duration_days") is not None else plan.listing_duration_days,
                    features=plan.features,
                    display_order=1,
                    is_popular=True,
                    is_active=True,
                    target_user=user,
                    is_custom=True,
                    original_price=orig_p,
                    discount_label=discount_label or "Special Offer",
                )
                plan = custom_plan
            else:
                # Create brand new custom plan from scratch
                serializer = SubscriptionPlanCreateUpdateSerializer(data={
                    **data,
                    "target_user_id": user.user_id,
                    "is_custom": True,
                    "price": final_price,
                    "original_price": orig_p,
                    "discount_label": discount_label or "Special Offer",
                })
                if not serializer.is_valid():
                    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
                plan = serializer.save()

        # Action: generate payment link
        if action in ("payment_link", "paymentlink", "link", "pending"):
            from LoginAccess.services import create_razorpay_payment_link
            try:
                payment_info = create_razorpay_payment_link(
                    user,
                    plan=plan,
                    custom_amount=plan.total_price,
                    description=f"Personalized Plan: {plan.name}",
                    request=request,
                )
                return Response(
                    {
                        "message": f"Payment link generated for {user.name} ({user.user_id}).",
                        "user_id": user.user_id,
                        "client_name": user.name,
                        "plan": SubscriptionPlanSerializer(plan).data,
                        **payment_info,
                    },
                    status=status.HTTP_201_CREATED,
                )
            except Exception as pay_err:
                return Response(
                    {"detail": f"Failed to generate payment link: {pay_err}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Action: activate immediately (Direct Grant / Complimentary / Admin Override)
        now_ts = timezone.now()
        days = plan.duration_days or 30
        if plan.billing_cycle == BillingCycle.LIFETIME:
            sub_expires = None
        else:
            sub_expires = now_ts + timedelta(days=days)

        # Cancel previous active subscription of same category if applicable
        if plan.plan_type == PlanType.SUBSCRIPTION or not plan.plan_type:
            UserSubscription.objects.filter(
                user=user,
                status=SubscriptionStatus.ACTIVE,
                plan__plan_type__in=[PlanType.SUBSCRIPTION, "", None],
            ).update(status=SubscriptionStatus.CANCELLED, updated_at=now_ts)
        elif plan.plan_type == PlanType.SHOW_ON_TOP:
            UserSubscription.objects.filter(
                user=user,
                status=SubscriptionStatus.ACTIVE,
                plan__plan_type=PlanType.SHOW_ON_TOP,
            ).update(status=SubscriptionStatus.CANCELLED, updated_at=now_ts)

        # Create new active subscription record
        sub = UserSubscription.objects.create(
            user=user,
            plan=plan,
            started_at=now_ts,
            expires_at=sub_expires,
            status=SubscriptionStatus.ACTIVE,
            max_listings=plan.max_listings,
            max_contact_reveals=plan.max_contact_reveals,
            listing_duration_days=plan.listing_duration_days,
        )

        # Record PaymentTransaction in ledger for invoice/GST tracking on paid/discounted assignments
        assigned_txn = None
        if plan.price and plan.price > 0:
            try:
                from Payments.models import (
                    PaymentTransaction,
                    PaymentPurpose,
                    PaymentStatus as TxnPaymentStatus,
                    PaymentMethod,
                )
                from Payments.invoice_utils import resolve_effective_gst_percentage
                base_p, gst_pct_q, gst_amt, total_p = calculate_gst_breakdown(
                    plan.price, resolve_effective_gst_percentage(plan=plan)
                )
                raw_method = str(
                    data.get("payment_method") or data.get("paymentMethod") or PaymentMethod.OFFLINE
                ).strip().upper()
                valid_methods = {c[0] for c in PaymentMethod.choices}
                chosen_method = raw_method if raw_method in valid_methods else PaymentMethod.OFFLINE
                ref_target = f"SUB_{sub.id}_{plan.id}"
                if listing_id:
                    ref_target = f"SUB_{sub.id}_{plan.id}_{listing_id}"
                assigned_txn = PaymentTransaction.objects.create(
                    user=user,
                    purpose=PaymentPurpose.SUBSCRIPTION,
                    plan_type=getattr(plan, "plan_type", PlanType.SUBSCRIPTION) or PlanType.SUBSCRIPTION,
                    subscription=sub,
                    reference_id=ref_target[:100],
                    description=(
                        f"Admin Assigned Plan: {plan.name}"
                        + (f" [{plan.discount_label}]" if getattr(plan, "discount_label", "") else "")
                    )[:255],
                    amount=base_p,
                    gst_percentage=gst_pct_q,
                    gst_amount=gst_amt,
                    total_amount=total_p,
                    currency=plan.currency or "INR",
                    status=TxnPaymentStatus.SUCCESS,
                    payment_method=chosen_method,
                    is_fulfilled=True,
                )
            except Exception as txn_err:
                logger.warning("Failed to record PaymentTransaction for admin assigned subscription %s: %s", sub.id, txn_err)

        # Clear any pending payment subscriptions for this plan
        UserSubscription.objects.filter(
            user=user,
            status=SubscriptionStatus.PENDING_PAYMENT,
            plan=plan,
        ).delete()

        # Update user profile
        user.plan_type = PlanTypes.PAID if plan.price > 0 else PlanTypes.FREE
        user.payment_status = PaymentStatus.PAID
        fields_to_update = ["plan_type", "payment_status"]
        if plan.plan_type in [PlanType.SUBSCRIPTION, "", None] or not user.subscription_ends_at:
            user.plan_started_at = sub.started_at
            user.subscription_ends_at = sub.expires_at
            fields_to_update.extend(["plan_started_at", "subscription_ends_at"])
        user.save(update_fields=fields_to_update)

        # Handle SHOW_ON_TOP with optional property listing target
        if plan.plan_type == PlanType.SHOW_ON_TOP and listing_id:
            try:
                from Listings.models import PropertyListing
                prop = PropertyListing.objects.filter(
                    Q(listing_id=listing_id) | Q(id=int(listing_id) if str(listing_id).isdigit() else -1)
                ).first()
                if prop:
                    base_time = prop.featured_until if (prop.is_featured and prop.featured_until and prop.featured_until > now_ts) else now_ts
                    prop.is_featured = True
                    prop.featured_at = now_ts
                    prop.featured_until = base_time + timedelta(days=days)
                    prop.save(update_fields=["is_featured", "featured_at", "featured_until", "updated_at"])
            except Exception as prop_err:
                logger.warning("Failed to boost property listing %s: %s", listing_id, prop_err)

        # Handle VERIFIED_TAG with optional property listing target
        if plan.plan_type == PlanType.VERIFIED_TAG:
            user.is_verified = True
            user.verification_status = "VERIFIED"
            user.save(update_fields=["is_verified", "verification_status"])
            if listing_id:
                try:
                    from Listings.models import PropertyListing
                    prop = PropertyListing.objects.filter(
                        Q(listing_id=listing_id) | Q(id=int(listing_id) if str(listing_id).isdigit() else -1)
                    ).first()
                    if prop:
                        prop.verification_status = "verified"
                        prop.save(update_fields=["verification_status", "updated_at"])
                except Exception as prop_err:
                    logger.warning("Failed to verify property listing %s: %s", listing_id, prop_err)

        # Top up contact reveal credits if buyer role plan has contact reveals
        reveals = plan.max_contact_reveals or 0
        if reveals > 0:
            try:
                from Enquiry.models import ContactRevealCredit
                credit, _ = ContactRevealCredit.objects.get_or_create(buyer=user)
                credit.credits_total = (credit.credits_total or 0) + reveals
                credit.save(update_fields=["credits_total", "updated_at"])
            except Exception as cr_err:
                logger.warning("Failed to add contact reveal credits for %s: %s", user.user_id, cr_err)

        # Dispatch In-App Notification to User
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            price_str = f"₹{plan.price:,.2f}" if plan.price > 0 else "Free / Complimentary"
            disc_str = f" [{plan.discount_label}]" if plan.discount_label else ""
            notif_title = f"Plan Activated: {plan.name}{disc_str}"
            notif_msg = f"Admin has successfully activated the plan '{plan.name}' ({price_str}) for your account!"
            InAppNotification.send_notification(
                recipient=user,
                title=notif_title,
                message=notif_msg,
                notification_type=NotificationType.SUBSCRIPTION,
                action_url="/api/subscriptions/my/",
            )
        except Exception as notif_err:
            logger.warning("Failed to dispatch in-app notification: %s", notif_err)

        invoice_payload = None
        if assigned_txn:
            invoice_payload = {
                "transaction_id": assigned_txn.transaction_id,
                "invoice_number": assigned_txn.invoice_number,
                "plan_type": assigned_txn.plan_type,
                "base_amount": float(assigned_txn.amount),
                "gst_percentage": float(assigned_txn.gst_percentage or 0),
                "gst_amount": float(assigned_txn.gst_amount),
                "total_amount": float(assigned_txn.total_amount),
                "status": assigned_txn.status,
                "invoice_url": f"/api/payments/invoice/{assigned_txn.transaction_id}/",
                "download_url": f"/api/payments/invoice/{assigned_txn.transaction_id}/download/",
            }

        return Response(
            {
                "success": True,
                "message": f"Plan '{plan.name}' successfully assigned and activated for {user.name} ({user.user_id}).",
                "user": {
                    "user_id": user.user_id,
                    "name": user.name,
                    "role": user.role,
                    "plan_type": user.plan_type,
                    "payment_status": user.payment_status,
                },
                "plan": SubscriptionPlanSerializer(plan).data,
                "subscription": {
                    "id": sub.id,
                    "status": sub.status,
                    "started_at": sub.started_at,
                    "expires_at": sub.expires_at,
                    "max_listings": sub.max_listings,
                    "max_contact_reveals": sub.max_contact_reveals,
                },
                "invoice": invoice_payload,
                "invoice_number": invoice_payload["invoice_number"] if invoice_payload else None,
                "invoice_url": invoice_payload["invoice_url"] if invoice_payload else None,
                "invoice_download_url": invoice_payload["download_url"] if invoice_payload else None,
            },
            status=status.HTTP_201_CREATED,
        )


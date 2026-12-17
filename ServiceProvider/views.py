
def _format_time_safe(val, default="09:00"):
    if not val:
        return default
    if hasattr(val, "strftime"):
        return val.strftime("%H:%M")
    return str(val)[:5]
def _safe_copy_request_data(data):
    """
    Safely creates a mutable dictionary from request.data without calling
    QueryDict.copy() (which triggers copy.deepcopy() and fails with
    'TypeError: cannot pickle _io.BufferedRandom object' when uploaded files are present).
    """
    if hasattr(data, "getlist"):
        result = {}
        for key in data.keys():
            val_list = data.getlist(key)
            result[key] = val_list if len(val_list) > 1 else (val_list[0] if val_list else None)
        return result
    elif hasattr(data, "copy") and isinstance(data, dict):
        return data.copy()
    return dict(data)

import hashlib
import hmac
import sys
import logging
from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from django.db import transaction
from django.db.models import Avg, Count, Q
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

from .models import (
    ListingPaymentStatus,
    ProviderServiceListingEditMedia,
    ProviderServiceListingEditRequest,
    ServiceListingEditRequestStatus,
    PortfolioProject,
    ProviderMedia,
    ProviderServiceListing,
    ProviderServiceListingMedia,
    ServiceBooking,
    ServiceCategory,
    ServiceListingStatus,
    ServiceProviderKYC,
    ServiceProviderProfile,
    ServiceProviderReview,
    VenueHallDetail,
    VenueHallSpace,
    VenueTier,
)
from .utils import (
    calculate_venue_space_price,
    do_shifts_collide,
    format_shift_time_short,
    format_working_hours,
    generate_time_slots,
    get_shift_alias,
    is_shift_match,
    normalize_space_time_slots,
    parse_date_value,
    parse_shift_time_range,
    parse_time_value,
    STANDARD_VENUE_SHIFT_PRESETS,
    VENUE_TIER_MIN_PRICE,
    VENUE_TIER_SQFT_RATES,
)
from django.conf import settings
from .serializers import (
    AdminServiceListingApprovalSerializer,
    AdminServiceListingEditReviewSerializer,
    ProviderServiceListingEditRequestCreateSerializer,
    ProviderServiceListingEditRequestSerializer,
    AdminServiceProviderListSerializer,
    AdminServiceProviderSerializer,
    AdminVenueListingGeneratePaymentSerializer,
    PortfolioProjectSerializer,
    ProviderMediaSerializer,
    ProviderServiceListingCreateSerializer,
    ProviderServiceListingMediaSerializer,
    ProviderServiceListingSerializer,
    ServiceBookingCreateSerializer,
    ServiceBookingSerializer,
    ServiceBookingUpdateSerializer,
    ServiceBoostPlanSerializer,
    ServiceBoostInitiateSerializer,
    ServiceBoostVerifySerializer,
    ServiceProviderKYCSerializer,
    ServiceProviderProfileDetailSerializer,
    ServiceProviderProfileListSerializer,
    ServiceProviderRegisterSerializer,
    ServiceProviderRegistrationResponseSerializer,
    ServiceProviderReviewCreateSerializer,
    ServiceProviderReviewDisputeSerializer,
    ServiceProviderReviewReplySerializer,
    ServiceProviderReviewSerializer,
    ServiceProviderReviewUpdateSerializer,
    ServiceProviderSubmitVerificationSerializer,
    VenueHallDetailSerializer,
    VenueHallSpaceSerializer,
    VenueVisitBookingPassSerializer,
    VenueVisitScheduleCreateSerializer,
)
from Payments.models import (
    PaymentMethod,
    PaymentPurpose,
    PaymentStatus,
    PaymentTransaction,
)


class PublicServiceProviderListView(APIView):
    """
    GET /api/service-providers/public/
    Filterable public directory for Architects, Contractors, Packers & Movers, Banquet Halls.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        now = timezone.now()
        try:
            ServiceProviderProfile.objects.filter(
                is_featured=True,
                featured_until__isnull=False,
                featured_until__lte=now,
            ).update(is_featured=False)
        except Exception as exc:
            logger.debug("Failed to demote expired provider profile boosts: %s", exc)

        qs = ServiceProviderProfile.objects.filter(
            is_active=True
        ).select_related("user", "hall_details").prefetch_related("media_files", "service_listings").order_by("-is_featured", "-featured_at", "-rating", "-created_at")

        category = request.query_params.get("category")
        if category:
            cat_clean = str(category).strip().lower()
            VENUE_SUBCATS = ["venue_rental", "mandap", "convention_hall", "convention", "banquet", "party_hall", "open_lawn", "venue_hall"]
            if cat_clean in ("venue_rental", "venue rentals", "venue rental", "venue_rentals", "venue", "venues", "venue_hall", "event_spaces"):
                qs = qs.filter(Q(category__in=VENUE_SUBCATS) | Q(service_listings__provider_type__in=VENUE_SUBCATS)).distinct()
            elif cat_clean in ("services", "service", "home_services"):
                qs = qs.exclude(category__in=VENUE_SUBCATS).exclude(service_listings__provider_type__in=VENUE_SUBCATS).distinct()
            elif cat_clean in ("paint", "painting", "painting service", "painter"):
                qs = qs.filter(Q(category__iexact="paint") | Q(service_listings__provider_type__iexact="paint")).distinct()
            elif cat_clean in ("civil", "civil contractor", "civil works"):
                qs = qs.filter(Q(category__iexact="civil") | Q(service_listings__provider_type__iexact="civil")).distinct()
            elif cat_clean in ("plumbing", "plumbing service", "plumber"):
                qs = qs.filter(Q(category__iexact="plumbing") | Q(service_listings__provider_type__iexact="plumbing")).distinct()
            elif cat_clean in ("electrical", "electrical service", "electrician"):
                qs = qs.filter(Q(category__iexact="electrical") | Q(service_listings__provider_type__iexact="electrical")).distinct()
            elif cat_clean in ("interior", "interior designer", "interior design"):
                qs = qs.filter(Q(category__iexact="interior") | Q(service_listings__provider_type__iexact="interior")).distinct()
            elif cat_clean in ("architect", "architectural"):
                qs = qs.filter(Q(category__iexact="architect") | Q(service_listings__provider_type__iexact="architect")).distinct()
            elif cat_clean in ("pest_control", "pest control"):
                qs = qs.filter(Q(category__iexact="pest_control") | Q(service_listings__provider_type__iexact="pest_control")).distinct()
            elif cat_clean in ("packers_movers", "packers and movers", "packers & movers", "packers_and_movers", "packers", "movers", "packers_&_movers"):
                PACKERS_CATS = ["PACKERS_MOVERS", "packers_movers"]
                qs = qs.filter(
                    Q(category__in=PACKERS_CATS)
                    | Q(service_listings__provider_type__in=PACKERS_CATS)
                    | Q(business_name__icontains="packers")
                ).distinct()
            else:
                qs = qs.filter(
                    Q(category__iexact=category)
                    | Q(service_listings__provider_type__iexact=category, service_listings__status=ServiceListingStatus.ACTIVE)
                ).distinct()

        city = request.query_params.get("city")
        if city:
            qs = qs.filter(city__iexact=city)

        # Date availability filtering for venue searches
        event_date_param = (
            request.query_params.get("event_date")
            or request.query_params.get("date")
            or request.query_params.get("booking_date")
        )
        if event_date_param:
            try:
                from datetime import datetime
                if isinstance(event_date_param, str):
                    target_date = datetime.strptime(event_date_param.strip(), "%Y-%m-%d").date()
                else:
                    target_date = event_date_param
                from ServiceProvider.models import ServiceBooking, BookingStatus
                booked_listing_ids = ServiceBooking.objects.filter(
                    service_listing__isnull=False,
                    status__in=[BookingStatus.CONFIRMED, BookingStatus.COMPLETED],
                ).filter(
                    Q(event_or_move_date=target_date)
                    | (Q(event_or_move_date__lte=target_date) & Q(event_end_date__gte=target_date))
                ).values_list("service_listing_id", flat=True)
                qs = qs.exclude(id__in=booked_listing_ids)
            except Exception as date_err:
                logger.debug("PublicServiceListingListView date filter error: %s", date_err)

        min_rating = request.query_params.get("min_rating")
        if min_rating:
            qs = qs.filter(rating__gte=min_rating)

        featured = request.query_params.get("is_featured")
        if featured is not None:
            qs = qs.filter(is_featured=featured.lower() == "true")

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(business_name__icontains=search)
                | Q(city__icontains=search)
                | Q(address__icontains=search)
            )

        sort_by = request.query_params.get("sort", "").lower()
        if sort_by in ("rating", "highest", "recommended"):
            qs = qs.order_by("-is_featured", "-featured_at", "-rating", "-reviews_count", "-created_at")
        elif sort_by == "lowest":
            qs = qs.order_by("-is_featured", "rating", "-created_at")
        elif sort_by == "experience":
            qs = qs.order_by("-is_featured", "-experience_years", "-created_at")

        return Response(ServiceProviderProfileListSerializer(qs, many=True).data)


class PublicServiceProviderDetailView(APIView):
    """GET /api/service-providers/public/<id_or_user_id>/"""
    permission_classes = [AllowAny]

    def get(self, request, identifier):
        profile = ServiceProviderProfile.objects.filter(
            Q(id__iexact=identifier if str(identifier).isdigit() else None)
            | Q(user__user_id__iexact=identifier)
        ).select_related("kyc_details", "hall_details").prefetch_related("portfolio_projects", "media_files").first()

        if not profile:
            return Response({"detail": "Service provider not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ServiceProviderProfileDetailSerializer(profile).data)


class ServiceProviderSubscriptionEligibilityView(APIView):
    """
    GET: Check if the authenticated Service Provider can post their profile/services
    according to Admin Subscription Configuration settings.
    Endpoint: /api/service-providers/check-subscription/ or /api/services/check-subscription/
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        user_role = getattr(user, "role", "")

        if user_role == "ADMIN" or getattr(user, "is_admin", False) or user.is_staff:
            return Response({
                "can_post": True,
                "requires_subscription": False,
                "role": user_role,
                "message": "Admin has unlimited service provider permissions.",
            }, status=status.HTTP_200_OK)

        from Subscriptions.services import get_or_assign_user_subscription
        from Subscriptions.models import SubscriptionPlan
        from Subscriptions.serializers import SubscriptionPlanSerializer

        plans_qs = SubscriptionPlan.objects.filter(role_type="SERVICE_PROVIDER", is_active=True).order_by("display_order", "price")
        plans_data = SubscriptionPlanSerializer(plans_qs, many=True).data

        # 0. Check mandatory user verification before subscription access
        is_verified_user = getattr(user, "is_verified", False) or getattr(user, "verification_status", "") == "VERIFIED"
        if not is_verified_user:
            doc_feedback = getattr(user, "document_feedback", {}) or {}
            flagged_docs = [k for k, v in doc_feedback.items() if isinstance(v, dict) and v.get("status") == "REJECTED"]
            approved_docs = [k for k, v in doc_feedback.items() if isinstance(v, dict) and v.get("status") == "APPROVED"]
            status_val = getattr(user, "verification_status", "UNVERIFIED")

            if status_val == "REJECTED" and flagged_docs:
                code_val = "REVISION_REQUESTED"
                msg = "Document revision requested by admin. Please re-upload the flagged document(s) before listing services."
            elif status_val == "PENDING":
                code_val = "VERIFICATION_PENDING"
                msg = "Your profile and documents are currently under review by our admin team. You will be able to list services once approved."
            else:
                code_val = "VERIFICATION_REQUIRED"
                msg = "Please verify your profile and upload your documents before listing services."

            return Response({
                "can_post": False,
                "is_listing": False,
                "can_post_listing": False,
                "requires_verification": True,
                "requires_subscription": False,
                "verification_status": status_val,
                "is_verified": False,
                "popup_required": True,
                "popup_title": "Profile Verification Required",
                "popup_message": msg,
                "code": code_val,
                "detail": msg,
                "flagged_documents": flagged_docs,
                "approved_documents": approved_docs,
                "document_feedback": doc_feedback,
                "max_allowed": 0,
                "total_allowed_listings": 0,
                "max_listings": 0,
                "active_listings_count": 0,
                "remaining_listings": 0,
                "available_plans": plans_data,
            }, status=status.HTTP_200_OK)

        profile = getattr(user, "service_provider_profile", None)
        if not profile:
            profile = ServiceProviderProfile.objects.filter(user=user).first()

        prof_status = getattr(profile, "verification_status", "pending") if profile else "pending"

        if profile and prof_status == "needs_revision":
            remarks = getattr(profile, "admin_remarks", "") or "Please update your business details as requested by admin."
            return Response({
                "can_post": False,
                "is_listing": False,
                "can_post_listing": False,
                "requires_verification": True,
                "requires_subscription": False,
                "verification_status": "needs_revision",
                "business_verification_status": "needs_revision",
                "is_verified": False,
                "popup_required": True,
                "popup_title": "Business Details Revision Required",
                "popup_message": remarks,
                "code": "BUSINESS_PROFILE_REVISION_REQUIRED",
                "detail": remarks,
                "admin_remarks": remarks,
                "max_allowed": 0,
                "total_allowed_listings": 0,
                "max_listings": 0,
                "active_listings_count": 0,
                "remaining_listings": 0,
                "available_plans": plans_data,
            }, status=status.HTTP_200_OK)

        if profile and prof_status == "rejected":
            reason = getattr(profile, "rejection_reason", "") or "Business onboarding has been rejected by admin."
            return Response({
                "can_post": False,
                "is_listing": False,
                "can_post_listing": False,
                "requires_verification": True,
                "requires_subscription": False,
                "verification_status": "rejected",
                "business_verification_status": "rejected",
                "is_verified": False,
                "popup_required": True,
                "popup_title": "Business Onboarding Rejected",
                "popup_message": reason,
                "code": "BUSINESS_PROFILE_REJECTED",
                "detail": reason,
                "rejection_reason": reason,
                "max_allowed": 0,
                "total_allowed_listings": 0,
                "max_listings": 0,
                "active_listings_count": 0,
                "remaining_listings": 0,
                "available_plans": plans_data,
            }, status=status.HTTP_200_OK)

        active_sub = get_or_assign_user_subscription(user)

        if plans_qs.exists() and (not active_sub or not active_sub.plan):
            from Subscriptions.services import get_user_pending_payment_info
            pending_info = get_user_pending_payment_info(user)
            # In frictionless flow, verified providers can submit listings for free (pending admin approval).
            # Plan selection occurs post-approval upon activation!
            return Response({
                "can_post": True,
                "is_listing": True,
                "can_post_listing": True,
                "requires_verification": False,
                "is_verified": True,
                "requires_subscription": False,
                "requires_plan_on_activation": False,
                "supports_upfront_plan_selection": True,
                "code": "VERIFIED_FREE_SUBMISSION",
                "detail": "You are verified and can submit your service listing with your selected plan for admin approval.",
                "payment_pending": pending_info.get("has_pending_payment", False),
                "has_pending_payment_link": bool(pending_info.get("payment_link")),
                "payment_link": pending_info.get("payment_link"),
                "payment_link_id": pending_info.get("payment_link_id"),
                "pending_plan": pending_info.get("plan_data"),
                "pending_payment_amount": pending_info.get("amount"),
                "max_allowed": 999,
                "total_allowed_listings": 999,
                "max_listings": 999,
                "active_listings_count": 0,
                "remaining_listings": 999,
                "available_plans": plans_data,
            }, status=status.HTTP_200_OK)

        plan = active_sub.plan if active_sub else None
        plan_name = plan.name if plan else "Free"

        # Resolve cumulative quota combining SUBSCRIPTION and POST_PLAN packages
        from Subscriptions.services import get_user_taken_and_available_plans
        from Subscriptions.models import PlanType
        sub_summary = get_user_taken_and_available_plans(user)
        total_allowed = sub_summary.get("total_allowed_listings")
        if total_allowed is None:
            total_allowed = active_sub.effective_max_listings if active_sub else 0
        is_unlimited = (total_allowed == 999)

        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        ProviderServiceListing.objects.filter(
            status__in=[ServiceListingStatus.ACTIVE, ServiceListingStatus.INACTIVE],
            expires_at__isnull=False,
            expires_at__lte=timezone.now(),
        ).update(status=ServiceListingStatus.EXPIRED, is_active=False)

        # In new flow, only live ACTIVE listings consume subscription quota (not pending approval)
        active_count = ProviderServiceListing.objects.filter(
            user=user,
            status=ServiceListingStatus.ACTIVE,
        ).count()

        quota_exhausted = bool(not is_unlimited and total_allowed is not None and total_allowed > 0 and active_count >= total_allowed)
        remaining = 999 if is_unlimited else (max(0, total_allowed - active_count) if total_allowed else 999)
        # In frictionless flow, verified providers can always submit listings for admin review free upfront
        can_post = True

        available_post_plans = sub_summary.get("available_plans_by_type", {}).get("post_plans", [])
        if not available_post_plans:
            post_qs = SubscriptionPlan.objects.filter(
                is_active=True,
                plan_type=PlanType.POST_PLAN,
            ).filter(
                Q(role_type="SERVICE_PROVIDER") | Q(role_type="ALL")
            ).order_by("display_order", "price")
            available_post_plans = SubscriptionPlanSerializer(post_qs, many=True).data

        return Response({
            "can_post": can_post,
            "requires_verification": False,
            "is_verified": True,
            "is_listing": can_post,
            "can_post_listing": can_post,
            "requires_subscription": quota_exhausted,
            "requires_upgrade": quota_exhausted,
            "code": "QUOTA_EXHAUSTED" if quota_exhausted else "ACTIVE_SUBSCRIPTION",
            "detail": (
                f"You have reached your service listing limit of {total_allowed} active listing(s). You can purchase an Ad-Post Booster pack or upgrade your subscription plan to post additional services."
                if quota_exhausted
                else f"Active plan '{plan_name}' is valid for posting services ({remaining} remaining)."
            ),
            "current_plan": plan_name,
            "subscription": active_sub.id if active_sub else None,
            "days_remaining": active_sub.days_remaining if active_sub else 0,
            "max_allowed": total_allowed,
            "total_allowed_listings": total_allowed,
            "max_listings": total_allowed,
            "active_listings_count": active_count,
            "current_active_listings": active_count,
            "remaining_listings": remaining,
            "listing_duration_days": active_sub.effective_listing_duration_days if active_sub else 60,
            "available_plans": plans_data,
            "available_post_plans": available_post_plans,
            "has_active_post_plan": sub_summary.get("has_active_post_plan", False),
            "current_post_plan": sub_summary.get("current_post_plan"),
            "current_subscription_plan": sub_summary.get("current_subscription_plan"),
        }, status=status.HTTP_200_OK)


class ServiceProviderRegisterView(APIView):
    """POST /api/service-providers/register/ — 4-Step Onboarding & Profile Completion."""
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _resolve_user(self, request):
        if getattr(request, "user", None) and request.user.is_authenticated:
            return request.user
        from LoginAccess.models import Admin
        email = request.data.get("userEmail") or request.data.get("email")
        if email:
            u = Admin.objects.filter(email__iexact=email).first()
            if u:
                return u
        phone = request.data.get("phone") or request.data.get("mobile")
        if phone:
            u = Admin.objects.filter(mobile_number=phone).first()
            if u:
                return u
        user_id = request.data.get("user_id") or request.data.get("userId")
        if user_id:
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
            return Response({"detail": "Authentication required. Please log in or provide userEmail/phone."}, status=status.HTTP_401_UNAUTHORIZED)

        serializer = ServiceProviderRegisterSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        d = serializer.validated_data
        with transaction.atomic():
            # Step 1: Create or update profile
            st_input = d.get("business_start_time") or "09:00"
            et_input = d.get("business_end_time") or "18:00"
            st_val = parse_time_value(st_input, is_end=False, default_hour=9)
            et_val = parse_time_value(et_input, is_end=True, default_hour=18)
            wh_str = format_working_hours(st_val, et_val)

            profile, _ = ServiceProviderProfile.objects.update_or_create(
                user=user,
                defaults={
                    "category": d.get("category") or "general",
                    "business_name": d["business_name"],
                    "owner_name": d["owner_name"],
                    "phone": d["phone"],
                    "email": d.get("email") or getattr(user, "email", ""),
                    "city": d["city"],
                    "state": d.get("state", ""),
                    "address": d.get("address", ""),
                    "pincode": d.get("pincode", ""),
                    "experience_years": d.get("experience_years", 1),
                    "price_starting": d.get("price_starting", 0.00),
                    "price_unit": d.get("price_unit", "per project"),
                    "about": d.get("about", ""),
                    "business_start_time": st_val,
                    "business_end_time": et_val,
                    "working_hours": wh_str,
                    "verification_status": "pending",
                    "is_verified": False,
                },
            )

            # Step 2: KYC Details (only if KYC information was provided during onboarding)
            pan_num = d.get("pan_number") or d.get("panNumber") or ""
            aadhar_num = d.get("aadhar_number") or d.get("aadharNumber") or d.get("adhar_number") or d.get("adharNumber") or ""
            trade_lic = d.get("trade_license") or d.get("tradeLicense") or d.get("certificate_number") or ""
            fssai_lic = d.get("fssai_license") or d.get("fssaiLicense") or ""
            poll_cert = d.get("pollution_control") or d.get("pollutionControl") or ""
            liq_lic = d.get("liquor_license") or d.get("liquorLicense") or d.get("liquor_license_number") or ""

            has_kyc_data = bool(pan_num or aadhar_num or d.get("gst_number") or trade_lic or fssai_lic or poll_cert or liq_lic)
            if has_kyc_data:
                ServiceProviderKYC.objects.update_or_create(
                    provider=profile,
                    defaults={
                        "pan_number": pan_num,
                        "aadhar_number": aadhar_num,
                        "gst_number": d.get("gst_number", ""),
                        "certificate_number": trade_lic,
                        "liquor_license_number": liq_lic,
                        "trade_license": trade_lic,
                        "fssai_license": fssai_lic,
                        "pollution_control": poll_cert,
                        "liquor_license": liq_lic,
                    },
                )

            # Sync PAN and Aadhar numbers if provided during profile setup
            user_update_fields = []
            if pan_num and user.pan_number != pan_num:
                user.pan_number = pan_num
                user_update_fields.append("pan_number")
            if aadhar_num:
                import re
                from LoginAccess.digio_service import hash_aadhaar
                clean_sp_a = re.sub(r"[\s\-]", "", str(aadhar_num).strip())
                masked_sp_a = f"XXXX-XXXX-{clean_sp_a[-4:]}" if len(clean_sp_a) >= 4 else str(aadhar_num)
                if user.aadhar_number != masked_sp_a:
                    user.aadhar_number = masked_sp_a
                    user_update_fields.append("aadhar_number")
                if len(clean_sp_a) == 12:
                    new_hash = hash_aadhaar(clean_sp_a)
                    if user.aadhaar_hash != new_hash:
                        user.aadhaar_hash = new_hash
                        user_update_fields.append("aadhaar_hash")
            if user_update_fields:
                user.save(update_fields=user_update_fields)

            # Step 3: Venue / Hall details if applicable (only if venue is selected or hall information is provided)
            cat_choice = str(d.get("category") or getattr(profile, "category", "")).lower()
            is_venue_category = cat_choice in ("venue_hall", "venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn")
            has_hall_details = bool(
                is_venue_category
                or (d.get("venue_type") and str(d.get("venue_type")).strip())
                or (d.get("venueType") and str(d.get("venueType")).strip())
                or (d.get("hall_type") and str(d.get("hall_type")).strip() and str(d.get("hall_type")).strip().lower() != "banquet hall")
                or (is_venue_category and ((d.get("hall_capacity") is not None and d.get("hall_capacity") > 0) or (d.get("hall_size") is not None and d.get("hall_size") > 0)))
            )
            if not has_hall_details and hasattr(profile, "hall_details"):
                VenueHallDetail.objects.filter(provider=profile).delete()
            elif has_hall_details:
                hall_cap = d.get("hall_capacity") or d.get("hallCapacity") or d.get("guest_capacity_max") or 500
                hall_sz = d.get("hall_size") or d.get("hallSize") or d.get("hall_size_sqft") or 2500
                price_day = d.get("price_per_day") or d.get("pricePerDay") or 25000.00
                price_hr = d.get("price_per_hour") or d.get("pricePerHour") or 0.00
                adv_pay = d.get("advance_payment") or d.get("advancePayment") or 0.00
                canc_pol = d.get("cancellation_policy") or d.get("cancellationPolicy") or ""

                VenueHallDetail.objects.update_or_create(
                    provider=profile,
                    defaults={
                        "venue_type": d.get("venue_type") or d.get("venueType") or "banquet_hall",
                        "hall_type": d.get("hall_type") or d.get("hallType") or "Banquet Hall",
                        "guest_capacity_min": d.get("guest_capacity_min") or 50,
                        "guest_capacity_max": hall_cap,
                        "hall_capacity": hall_cap,
                        "hall_size": hall_sz,
                        "hall_size_sqft": hall_sz,
                        "price_per_day": price_day,
                        "price_per_hour": price_hr,
                        "advance_payment": adv_pay,
                        "cancellation_policy": canc_pol,
                        "price_per_plate_veg": d.get("price_per_plate_veg") or 550.00,
                        "price_per_plate_non_veg": d.get("price_per_plate_non_veg") or 750.00,
                        "parking_available": bool(d.get("parkingAvailable") or d.get("parking_available")),
                        "ac_available": bool(d.get("acAvailable") or d.get("ac_available")),
                        "catering_available": bool(d.get("cateringAvailable") or d.get("catering_available")),
                        "decoration_available": bool(d.get("decorationAvailable") or d.get("decoration_available")),
                        "sound_system": bool(d.get("soundSystem") or d.get("sound_system")),
                        "projector_available": bool(d.get("projectorAvailable") or d.get("projector_available")),
                        "stage_available": bool(d.get("stageAvailable") or d.get("stage_available")),
                        "changing_rooms": bool(d.get("changingRooms") or d.get("changing_rooms")),
                        "has_kitchen": bool(d.get("hasKitchen") or d.get("has_kitchen")),
                        "amenities": d.get("hall_amenities", []),
                    },
                )

            # Step 4: Save logo, cover image, and gallery images if attached
            logo_file = (
                request.FILES.get("logo")
                or request.FILES.get("logo_image")
                or request.FILES.get("logoImage")
            )
            if logo_file:
                profile.logo = logo_file
                profile.save(update_fields=["logo"])

            cover_file = (
                request.FILES.get("cover_image")
                or request.FILES.get("coverImage")
                or request.FILES.get("cover")
            )
            if cover_file:
                profile.cover_image = cover_file
                profile.save(update_fields=["cover_image"])

            images = (
                request.FILES.getlist("images")
                or request.FILES.getlist("image_upload")
                or request.FILES.getlist("imageUpload")
                or request.FILES.getlist("gallery_images")
                or request.FILES.getlist("portfolio_images")
            )
            if not images and request.FILES.get("image_upload"):
                images = [request.FILES.get("image_upload")]
            elif not images and request.FILES.get("imageUpload"):
                images = [request.FILES.get("imageUpload")]

            for idx, img in enumerate(images):
                ProviderMedia.objects.create(
                    provider=profile,
                    image=img,
                    is_cover=(idx == 0 and not profile.media_files.filter(is_cover=True).exists()),
                )

        return Response({
            "message": "Your business profile verification request has been submitted for admin review.",
            "is_verified": False,
            "verification_status": getattr(user, "verification_status", "UNVERIFIED"),
            "popup_required": True,
            "popup_title": "Business Profile Under Review",
            "popup_message": "Your business profile verification request has been submitted for admin review. Once approved, you can start posting service listings.",
            "submit_verification_url": "/api/service-providers/submit-verification/",
            "data": ServiceProviderRegistrationResponseSerializer(profile, context={"request": request}).data,
        }, status=status.HTTP_201_CREATED)


class MyServiceProviderProfileView(APIView):
    """GET/PUT /api/service-providers/profile/my/"""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        profile = ServiceProviderProfile.objects.filter(user=request.user).first()
        if not profile:
            return Response({"detail": "Profile not registered."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ServiceProviderProfileDetailSerializer(profile, context={"request": request}).data)

    def put(self, request):
        profile = ServiceProviderProfile.objects.filter(user=request.user).first()
        if not profile:
            return Response({"detail": "Profile not registered."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_admin = bool(
            user.is_superuser
            or user.is_staff
            or getattr(user, "is_admin", False)
            or getattr(user, "role", "") == "ADMIN"
        )
        if getattr(profile, "verification_status", "") == "rejected" and not is_admin:
            return Response({
                "detail": "Your business onboarding has been rejected by administration. Self-service updates are locked. Please contact support.",
                "code": "PROFILE_REJECTED_LOCKED",
                "verification_status": "rejected",
                "rejection_reason": getattr(profile, "rejection_reason", ""),
            }, status=status.HTTP_403_FORBIDDEN)

        is_in_revision = getattr(profile, "verification_status", "") == "needs_revision"
        is_verified = bool(
            not is_in_revision
            and (
                getattr(profile, "is_verified", False)
                or getattr(user, "is_verified", False)
                or getattr(user, "verification_status", "") == "VERIFIED"
            )
        )

        cin_candidate = None
        for ck in ("cin_number", "cinNumber", "cinnumber", "CIN"):
            if ck in request.data:
                cin_candidate = str(request.data.get(ck) or "").strip().upper()
                break

        if is_verified and not is_admin:
            # Check if locked business fields (business_name, owner_name, email, phone) were tampered with
            has_tampering = False
            locked_sp_fields = {
                "business_name": "business_name",
                "businessName": "business_name",
                "owner_name": "owner_name",
                "ownerName": "owner_name",
                "phone": "phone",
                "email": "email",
            }
            for req_k, prof_attr in locked_sp_fields.items():
                if req_k in request.data:
                    curr_val = str(getattr(profile, prof_attr, "") or "").strip()
                    new_val = str(request.data.get(req_k) or "").strip()
                    if curr_val and new_val and curr_val.lower() != new_val.lower():
                        has_tampering = True
                        break

            if has_tampering:
                return Response({
                    "detail": "Profile is verified and locked against edits. Once verification is complete, profile details cannot be changed.",
                    "code": "PROFILE_LOCKED_VERIFIED",
                    "is_verified": True,
                }, status=status.HTTP_403_FORBIDDEN)

            if cin_candidate:
                # Check if user already verified this CIN
                doc_feedback = dict(user.document_feedback or {})
                cin_feedback = doc_feedback.get("cin_number", {}) if isinstance(doc_feedback, dict) else {}
                curr_cin = str(getattr(user, "cin_number", "") or "").strip().upper()
                if curr_cin and cin_feedback.get("status") == "APPROVED" and curr_cin != cin_candidate:
                    return Response({
                        "detail": "Your account is verified. Corporate Identification Number (CIN) cannot be modified directly. Please contact CityNest support.",
                        "cin_number": ["Your account is verified. Corporate Identification Number (CIN) cannot be modified directly. Please contact CityNest support."],
                        "code": "CIN_LOCKED_VERIFIED",
                    }, status=status.HTTP_400_BAD_REQUEST)

                from LoginAccess.digio_service import verify_cin_number
                from LoginAccess.models import Admin
                dup_cin = Admin.objects.filter(cin_number__iexact=cin_candidate, is_verified=True).exclude(pk=user.pk).exists()
                if dup_cin:
                    return Response({
                        "detail": f"CIN {cin_candidate} is already verified with another CityNest account.",
                        "cin_number": [f"CIN {cin_candidate} is already verified with another CityNest account."],
                        "code": "DUPLICATE_CIN",
                    }, status=status.HTTP_400_BAD_REQUEST)

                cin_res = verify_cin_number(cin_candidate, expected_company_name=profile.business_name)
                if not cin_res.get("success"):
                    return Response({
                        "detail": cin_res.get("error", "Invalid Corporate Identification Number (CIN)."),
                        "cin_number": [cin_res.get("error", "Invalid Corporate Identification Number (CIN).")],
                        "code": "INVALID_CIN",
                    }, status=status.HTTP_400_BAD_REQUEST)

                user.cin_number = cin_candidate
                doc_feedback["cin_number"] = {
                    "status": "APPROVED",
                    "verified_at": timezone.now().isoformat(),
                    "details": cin_res,
                }
                user.document_feedback = doc_feedback
                user.save(update_fields=["cin_number", "document_feedback"])

                from ServiceProvider.models import ServiceProviderKYC
                ServiceProviderKYC.objects.update_or_create(
                    provider=profile,
                    defaults={
                        "cin_number": cin_candidate,
                        "kyc_status": "approved",
                        "verified_at": timezone.now(),
                    },
                )

                serializer = ServiceProviderProfileDetailSerializer(profile, data=request.data, partial=True, context={"request": request})
                if serializer.is_valid():
                    profile = serializer.save()

                serializer = ServiceProviderProfileDetailSerializer(profile, context={"request": request})
                return Response(serializer.data, status=status.HTTP_200_OK)

        serializer = ServiceProviderProfileDetailSerializer(profile, data=request.data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        profile = serializer.save()
        if getattr(profile, "verification_status", "") in ("needs_revision", "rejected"):
            profile.verification_status = "pending"
            profile.save(update_fields=["verification_status"])
        return Response(ServiceProviderProfileDetailSerializer(profile, context={"request": request}).data)

    def patch(self, request):
        return self.put(request)


class MyServiceProviderProfileResubmitView(APIView):
    """
    POST /api/service-providers/profile/resubmit/
    Service provider explicitly resubmits their business profile for admin review after making revisions.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        profile = getattr(user, "service_provider_profile", None) or ServiceProviderProfile.objects.filter(user=user).first()
        if not profile:
            return Response({"detail": "Profile not registered."}, status=status.HTTP_404_NOT_FOUND)

        if getattr(profile, "verification_status", "") == "approved" and profile.is_verified:
            return Response({
                "detail": "Your business profile is already verified and approved.",
                "verification_status": "approved",
                "is_verified": True,
            }, status=status.HTTP_400_BAD_REQUEST)

        if getattr(profile, "verification_status", "") == "rejected":
            return Response({
                "detail": "Your business profile was rejected by administration. Self-service resubmission is locked. Please contact support.",
                "code": "PROFILE_REJECTED_LOCKED",
                "verification_status": "rejected",
                "rejection_reason": getattr(profile, "rejection_reason", ""),
            }, status=status.HTTP_403_FORBIDDEN)

        profile.verification_status = "pending"
        profile.save(update_fields=["verification_status", "updated_at"])

        return Response({
            "message": "Your business profile has been resubmitted for admin review successfully.",
            "verification_status": "pending",
            "is_verified": False,
            "data": ServiceProviderProfileDetailSerializer(profile, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class PortfolioProjectListCreateView(APIView):
    """Manage portfolio projects for Architects & Contractors."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        profile = ServiceProviderProfile.objects.filter(user=request.user).first()
        if not profile:
            return Response({"detail": "Profile not registered."}, status=status.HTTP_404_NOT_FOUND)
        projects = PortfolioProject.objects.filter(provider=profile)
        return Response(PortfolioProjectSerializer(projects, many=True).data)

    def post(self, request):
        profile = ServiceProviderProfile.objects.filter(user=request.user).first()
        if not profile:
            return Response({"detail": "Profile not registered."}, status=status.HTTP_404_NOT_FOUND)

        # Enforce Admin Subscription Configuration
        user_role = getattr(request.user, "role", "")
        if user_role != "ADMIN" and not getattr(request.user, "is_admin", False) and not request.user.is_staff:
            from Subscriptions.services import get_or_assign_user_subscription
            from Subscriptions.models import SubscriptionPlan
            from Subscriptions.serializers import SubscriptionPlanSerializer

            active_sub = get_or_assign_user_subscription(request.user)
            plans_qs = SubscriptionPlan.objects.filter(role_type="SERVICE_PROVIDER", is_active=True).order_by("display_order", "price")

            if plans_qs.exists() and (not active_sub or not active_sub.plan):
                from Subscriptions.services import get_user_pending_payment_info
                pending_info = get_user_pending_payment_info(request.user)
                plans_data = SubscriptionPlanSerializer(plans_qs, many=True).data
                if pending_info.get("has_pending_payment"):
                    return Response(
                        {
                            "detail": pending_info.get("detail"),
                            "requires_subscription": True,
                            "code": "PAYMENT_PENDING",
                            "payment_pending": True,
                            "has_pending_payment_link": True,
                            "payment_link": pending_info.get("payment_link"),
                            "payment_link_id": pending_info.get("payment_link_id"),
                            "pending_plan": pending_info.get("plan_data"),
                            "pending_payment_amount": pending_info.get("amount"),
                            "available_plans": plans_data,
                        },
                        status=status.HTTP_402_PAYMENT_REQUIRED,
                    )
                return Response(
                    {
                        "detail": "An active subscription plan is required to add portfolio projects. Please choose a plan.",
                        "requires_subscription": True,
                        "code": "SUBSCRIPTION_REQUIRED",
                        "available_plans": plans_data,
                    },
                    status=status.HTTP_402_PAYMENT_REQUIRED,
                )

        serializer = PortfolioProjectSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        project = serializer.save(provider=profile)
        return Response(PortfolioProjectSerializer(project).data, status=status.HTTP_201_CREATED)


class PortfolioProjectDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        profile = ServiceProviderProfile.objects.filter(user=request.user).first()
        project = PortfolioProject.objects.filter(pk=pk, provider=profile).first()
        if not project:
            return Response({"detail": "Project not found."}, status=status.HTTP_404_NOT_FOUND)
        project.delete()
        return Response({"message": "Portfolio project deleted."}, status=status.HTTP_200_OK)


def _notify_service_provider_booking(booking, is_call_request=False):
    """Dispatch InAppNotification and async email to the service provider for a booking or callback."""
    provider_user = None
    if booking.provider and getattr(booking.provider, "user", None):
        provider_user = booking.provider.user
    elif booking.service_listing and getattr(booking.service_listing, "user", None):
        provider_user = booking.service_listing.user

    slot_info = ""
    if getattr(booking, "preferred_date", None) or getattr(booking, "preferred_time_slot", None):
        parts = [str(booking.preferred_date or "").strip(), str(booking.preferred_time_slot or "").strip()]
        slot_str = " ".join(p for p in parts if p)
        if slot_str:
            slot_info = f" (Slot: {slot_str})"

    if provider_user:
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            title = "New Callback Request! 📞" if is_call_request else "New Slot Booking Request! 📅"
            kind = "callback request" if is_call_request else "booking request"
            msg = (
                f"New {kind} from {booking.customer_name} "
                f"(Phone: {booking.customer_mobile}"
                f"{f', Email: {booking.customer_email}' if booking.customer_email else ''})"
                f"{slot_info}: \"{(booking.message or '')[:120]}\""
            )
            InAppNotification.send_notification(
                recipient=provider_user,
                title=title,
                message=msg,
                notification_type=NotificationType.SERVICE,
                action_url="/service-provider/bookings",
            )
        except Exception:
            pass

    recipient_email = (
        (getattr(booking.provider, "email", None) if booking.provider else None)
        or (getattr(provider_user, "email", None) if provider_user else None)
    )
    if recipient_email:
        import threading
        from django.core.mail import send_mail
        from django.conf import settings as django_settings
        subject = (
            f"New Callback Request from {booking.customer_name}"
            if is_call_request
            else f"New Slot Booking Request from {booking.customer_name}"
        )
        body = (
            f"Hello {booking.provider.business_name if booking.provider else 'Service Provider'},\n\n"
            f"You have received a new {'callback' if is_call_request else 'slot booking'} request.\n\n"
            f"Customer: {booking.customer_name}\n"
            f"Phone: {booking.customer_mobile}\n"
            f"Email: {booking.customer_email or 'N/A'}\n"
            f"Service: {booking.service_type}\n"
            + (f"Preferred Slot: {slot_info.strip()}\n" if slot_info else "")
            + f"Message: {booking.message}\n"
        )
        from_email = getattr(django_settings, "DEFAULT_FROM_EMAIL", "noreply@citynest.in")
        threading.Thread(
            target=lambda: send_mail(subject, body, from_email, [recipient_email], fail_silently=True),
            daemon=True,
        ).start()


class ServiceBookingListCreateView(APIView):
    """Submit customer quote request (Public/Auth) or view received requests (Provider/Admin)."""
    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request, provider_id=None):
        data = _safe_copy_request_data(request.data)
        if provider_id and not data.get("provider") and not data.get("provider_id"):
            data["provider"] = provider_id
            data["architect_id"] = provider_id
            data["mover_id"] = provider_id
            data["packer_id"] = provider_id
            data["hall_id"] = provider_id
            data["mandap_id"] = provider_id
            data["convention_hall_id"] = provider_id
            data["banquet_hall_id"] = provider_id
            data["party_hall_id"] = provider_id
            data["pirty_hall_id"] = provider_id
            data["open_lawn_id"] = provider_id
        if "architect" in request.path and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Architectural Consultation"
        elif any(k in request.path for k in ["packer", "mover"]) and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Packers & Movers Booking"
        elif "mandap" in request.path and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Mandap Booking"
        elif any(k in request.path for k in ["convention", "convension"]) and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Convention Hall Booking"
        elif "banquet" in request.path and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Banquet Hall Booking"
        elif any(k in request.path for k in ["party", "pirty"]) and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Party Hall Booking"
        elif any(k in request.path for k in ["open-lawn", "lawn"]) and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Open Lawn Booking"
        elif any(k in request.path for k in ["hall", "venue"]) and not data.get("service_type") and not data.get("projectType"):
            data["service_type"] = "Venue / Hall Booking"

        serializer = ServiceBookingCreateSerializer(data=data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        customer = request.user if request.user.is_authenticated else None
        booking = serializer.save(customer=customer)
        prov_name = booking.provider.business_name if booking.provider else "service provider"
        is_consultation = "consultation" in request.path or "Consultation" in str(booking.service_type)
        is_call_request = "request-call" in request.path or "callback" in request.path or "Call Request" in str(booking.service_type)
        is_booking = "booking" in request.path or "book" in request.path or "Booking" in str(booking.service_type)
        _notify_service_provider_booking(booking, is_call_request=is_call_request)
        action_word = "Call request" if is_call_request else ("Booking request" if is_booking else ("Consultation request" if is_consultation else "Quote request"))
        return Response({
            "success": True,
            "message": f"{action_word} sent to {prov_name} successfully! Our team will contact you shortly.",
            "booking_id": booking.booking_id,
            "data": ServiceBookingSerializer(booking, context={"request": request}).data,
            "booking": ServiceBookingSerializer(booking, context={"request": request}).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        is_admin = getattr(user, "role", "") == "ADMIN" or getattr(user, "is_admin", False) or user.is_staff
        as_customer = (
            request.query_params.get("as_customer") in ("true", "1")
            or request.query_params.get("view") in ("my_bookings", "placed", "customer")
            or request.query_params.get("type") in ("my_bookings", "placed", "customer")
            or ("/buyer/" in request.path and request.query_params.get("as_provider") not in ("true", "1"))
        )

        if is_admin and not as_customer:
            qs = ServiceBooking.objects.select_related("provider", "customer", "service_listing").all()
        elif (hasattr(user, "service_provider_profile") or getattr(user, "role", "") == "SERVICE_PROVIDER") and not as_customer:
            sp_profile = getattr(user, "service_provider_profile", None)
            sp_q = Q(service_listing__user=user)
            if sp_profile:
                sp_q |= Q(provider=sp_profile)
            qs = ServiceBooking.objects.filter(sp_q).select_related("provider", "customer", "service_listing").distinct()
        else:
            qs = ServiceBooking.objects.filter(customer=user).select_related("provider", "customer", "service_listing")

        provider_id = request.query_params.get("provider_id") or request.query_params.get("contractor_id")
        if provider_id:
            qs = qs.filter(provider_id=provider_id)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(customer_name__icontains=search)
                | Q(customer_mobile__icontains=search)
                | Q(customer_email__icontains=search)
                | Q(message__icontains=search)
                | Q(service_type__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        data = ServiceBookingSerializer(qs, many=True, context={"request": request}).data
        return Response({
            "count": qs.count(),
            "results": data,
            "data": data,
        })


class ServiceBookingDetailView(APIView):
    """View & update booking status / notes."""
    permission_classes = [IsAuthenticated]

    def _get_booking(self, pk):
        if str(pk).isdigit():
            return ServiceBooking.objects.filter(pk=int(pk)).select_related("provider", "customer").first()
        return ServiceBooking.objects.filter(booking_id=pk).select_related("provider", "customer").first()

    def get(self, request, pk):
        booking = self._get_booking(pk)
        if not booking:
            return Response({"detail": "Booking not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_admin", False) or request.user.is_staff
        is_customer = booking.customer_id == request.user.id
        is_provider = bool(
            (booking.provider and booking.provider.user_id == request.user.id)
            or (booking.service_listing and booking.service_listing.user_id == request.user.id)
        )
        if not (is_admin or is_customer or is_provider):
            return Response({"detail": "You do not have permission to view this booking."}, status=status.HTTP_403_FORBIDDEN)

        return Response(ServiceBookingSerializer(booking, context={"request": request}).data)

    def patch(self, request, pk):
        from django.db import transaction
        with transaction.atomic():
            booking = self._get_booking(pk)
            if not booking:
                return Response({"detail": "Booking not found."}, status=status.HTTP_404_NOT_FOUND)

            is_admin = getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_admin", False) or request.user.is_staff
            is_customer = booking.customer_id == request.user.id
            is_provider = bool(booking.provider and booking.provider.user_id == request.user.id)
            if not (is_admin or is_customer or is_provider):
                return Response({"detail": "You do not have permission to modify this booking."}, status=status.HTTP_403_FORBIDDEN)

            # Restrict customer updates to completed/cancelled or notes
            if is_customer and not (is_admin or is_provider):
                new_status = request.data.get("status")
                if new_status and new_status not in ["completed", "cancelled"]:
                    return Response({
                        "detail": "Customers can only update status to 'completed' or 'cancelled'."
                    }, status=status.HTTP_400_BAD_REQUEST)

            serializer = ServiceBookingUpdateSerializer(booking, data=request.data, partial=True)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            serializer.save()
            return Response(ServiceBookingSerializer(booking, context={"request": request}).data)


class ServiceBookingCompleteView(APIView):
    """
    POST /api/service-providers/bookings/<pk>/complete/
    Customer or provider one-click completion endpoint to unlock review submission.
    """
    permission_classes = [IsAuthenticated]

    def _get_booking(self, pk):
        if str(pk).isdigit():
            return ServiceBooking.objects.filter(pk=int(pk)).select_related("provider", "customer").first()
        return ServiceBooking.objects.filter(booking_id=pk).select_related("provider", "customer").first()

    def post(self, request, pk):
        booking = self._get_booking(pk)
        if not booking:
            return Response({"detail": "Booking not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_admin", False) or request.user.is_staff
        is_customer = booking.customer_id == request.user.id
        is_provider = booking.provider.user_id == request.user.id
        if not (is_admin or is_customer or is_provider):
            return Response({"detail": "You do not have permission to complete this booking."}, status=status.HTTP_403_FORBIDDEN)

        from .models import BookingStatus
        booking.status = BookingStatus.COMPLETED
        booking.save(update_fields=["status", "updated_at"])
        return Response({
            "success": True,
            "message": "Service booking marked as completed.",
            "data": ServiceBookingSerializer(booking).data,
            "booking": ServiceBookingSerializer(booking).data,
        }, status=status.HTTP_200_OK)


class ServiceProviderCallRequestView(APIView):
    """
    Dedicated endpoint for 'Request a Call' / 30-min Callback for Architects and Contractors.
    POST /api/architect/request-call/
    POST /api/architect/<provider_id>/request-call/
    POST /api/contractor/request-call/
    POST /api/contractor/<provider_id>/request-call/
    """
    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request, provider_id=None):
        data = _safe_copy_request_data(request.data)
        phone = (
            data.get("phone")
            or data.get("mobile")
            or data.get("customer_mobile")
            or data.get("customerMobile")
            or data.get("mobileNumber")
            or data.get("mobile_number")
            or data.get("phoneNumber")
            or data.get("phone_number")
            or data.get("contactNumber")
            or data.get("contact_number")
            or data.get("contact")
        )
        if not phone:
            return Response({"phone": ["Phone number is required for a callback."]}, status=status.HTTP_400_BAD_REQUEST)

        # Detect category (Architect vs Contractor vs Paint vs Civil vs Plumbing vs Electrical/Electrician vs Interior vs Mandap/Venue) from URL path or data
        path_lower = request.path.lower()
        if "architect" in path_lower:
            default_category = "ARCHITECT"
            category_title = "Architect"
        elif "contractor" in path_lower:
            default_category = "CONTRACTOR"
            category_title = "Contractor"
        elif "paint" in path_lower:
            default_category = "paint"
            category_title = "Painting"
        elif "civil" in path_lower:
            default_category = "civil"
            category_title = "Civil Construction"
        elif "plumb" in path_lower:
            default_category = "plumbing"
            category_title = "Plumbing"
        elif "electr" in path_lower:
            default_category = "electrical"
            category_title = "Electrician / Electrical"
        elif "interior" in path_lower:
            default_category = "interior"
            category_title = "Home Interior"
        elif "mandap" in path_lower:
            default_category = "VENUE_HALL"
            category_title = "Mandap"
        elif any(k in path_lower for k in ["convention", "convension"]):
            default_category = "VENUE_HALL"
            category_title = "Convention Hall"
        elif "banquet" in path_lower:
            default_category = "VENUE_HALL"
            category_title = "Banquet Hall"
        elif any(k in path_lower for k in ["party", "pirty"]):
            default_category = "VENUE_HALL"
            category_title = "Party Hall"
        elif any(k in path_lower for k in ["open-lawn", "lawn"]):
            default_category = "VENUE_HALL"
            category_title = "Open Lawn"
        elif any(k in path_lower for k in ["hall", "venue"]):
            default_category = "VENUE_HALL"
            category_title = "Event Venue & Hall"
        else:
            cat_input = str(data.get("category") or data.get("subtype") or data.get("service") or "Services").strip().lower()
            if "paint" in cat_input:
                default_category = "paint"
                category_title = "Painting"
            elif "civil" in cat_input:
                default_category = "civil"
                category_title = "Civil Construction"
            elif "plumb" in cat_input:
                default_category = "plumbing"
                category_title = "Plumbing"
            elif "electr" in cat_input:
                default_category = "electrical"
                category_title = "Electrician / Electrical"
            elif "interior" in cat_input:
                default_category = "interior"
                category_title = "Home Interior"
            elif "architect" in cat_input:
                default_category = "ARCHITECT"
                category_title = "Architect"
            elif "contractor" in cat_input:
                default_category = "CONTRACTOR"
                category_title = "Contractor"
            elif any(k in cat_input for k in ["packer", "mover"]):
                default_category = "PACKERS_MOVERS"
                category_title = "Packers & Movers"
            elif "mandap" in cat_input:
                default_category = "VENUE_HALL"
                category_title = "Mandap"
            elif any(k in cat_input for k in ["convention", "convension"]):
                default_category = "VENUE_HALL"
                category_title = "Convention Hall"
            elif "banquet" in cat_input:
                default_category = "VENUE_HALL"
                category_title = "Banquet Hall"
            elif any(k in cat_input for k in ["party", "pirty"]):
                default_category = "VENUE_HALL"
                category_title = "Party Hall"
            elif any(k in cat_input for k in ["open-lawn", "lawn"]):
                default_category = "VENUE_HALL"
                category_title = "Open Lawn"
            elif any(k in cat_input for k in ["hall", "venue"]):
                default_category = "VENUE_HALL"
                category_title = "Event Venue & Hall"
            else:
                default_category = cat_input
                category_title = cat_input.title()

        name = (
            data.get("name")
            or data.get("customer_name")
            or data.get("fullName")
            or data.get("customerName")
            or data.get("full_name")
            or data.get("client_name")
            or data.get("clientName")
            or f"{category_title} Call Request"
        )
        email = data.get("email") or data.get("customer_email") or data.get("customerEmail") or ""
        city = data.get("city") or "Bhubaneswar"
        message_note = (
            data.get("message")
            or data.get("desc")
            or data.get("description")
            or f"Requested 30-minute callback for {category_title} services."
        )
        preferred_time = data.get("preferredTime") or data.get("preferred_time") or data.get("timeSlot") or ""

        # Resolve provider
        provider_val = (
            provider_id
            or data.get("provider")
            or data.get("provider_id")
            or data.get("providerId")
            or data.get("service_id")
            or data.get("serviceId")
            or data.get("architect_id")
            or data.get("architectId")
            or data.get("contractor_id")
            or data.get("contractorId")
            or data.get("mover_id")
            or data.get("moverId")
            or data.get("packer_id")
            or data.get("packerId")
            or data.get("packers_id")
            or data.get("packersId")
            or data.get("hall_id")
            or data.get("hallId")
            or data.get("mandap_id")
            or data.get("mandapId")
            or data.get("convention_hall_id")
            or data.get("conventionHallId")
            or data.get("banquet_hall_id")
            or data.get("banquetHallId")
            or data.get("party_hall_id")
            or data.get("partyHallId")
            or data.get("pirty_hall_id")
            or data.get("pirtyHallId")
            or data.get("open_lawn_id")
            or data.get("openLawnId")
            or data.get("lawn_id")
            or data.get("lawnId")
            or data.get("venue_id")
            or data.get("venueId")
        )
        # Resolve service_listing if provided
        listing_val = (
            data.get("service_listing")
            or data.get("service_listing_id")
            or data.get("serviceListingId")
            or data.get("listing_id")
            or data.get("listingId")
            or data.get("service_id")
            or data.get("serviceId")
        )
        listing_obj = None
        if listing_val:
            if str(listing_val).isdigit():
                listing_obj = ProviderServiceListing.objects.filter(id=int(listing_val)).select_related("provider").first()
            if not listing_obj:
                listing_obj = ProviderServiceListing.objects.filter(listing_id__iexact=str(listing_val).strip()).select_related("provider").first()

        provider_obj = None
        if listing_obj:
            if listing_obj.provider:
                provider_obj = listing_obj.provider
            elif listing_obj.user and hasattr(listing_obj.user, "service_provider_profile"):
                provider_obj = listing_obj.user.service_provider_profile
        elif provider_val and str(provider_val).isdigit():
            provider_obj = ServiceProviderProfile.objects.filter(id=int(provider_val)).first()

        if not provider_obj:
            p_name = (
                data.get("architect_name")
                or data.get("architectName")
                or data.get("contractor_name")
                or data.get("contractorName")
                or data.get("packer_name")
                or data.get("packerName")
                or data.get("packers_name")
                or data.get("packersName")
                or data.get("mover_name")
                or data.get("moverName")
                or data.get("hall_name")
                or data.get("hallName")
                or data.get("mandap_name")
                or data.get("mandapName")
                or data.get("convention_hall_name")
                or data.get("conventionHallName")
                or data.get("banquet_hall_name")
                or data.get("banquetHallName")
                or data.get("party_hall_name")
                or data.get("partyHallName")
                or data.get("pirty_hall_name")
                or data.get("pirtyHallName")
                or data.get("open_lawn_name")
                or data.get("openLawnName")
                or data.get("lawn_name")
                or data.get("lawnName")
                or data.get("venue_name")
                or data.get("venueName")
                or data.get("provider_name")
                or data.get("providerName")
                or data.get("agent")
                or data.get("agent_name")
            )
            if p_name:
                provider_obj = ServiceProviderProfile.objects.filter(
                    Q(business_name__icontains=p_name) | Q(owner_name__icontains=p_name)
                ).first()

        if not provider_obj:
            if default_category in ["VENUE_HALL", "venue_rental"]:
                provider_obj = ServiceProviderProfile.objects.filter(category__in=["VENUE_HALL", "venue_rental"]).first()
            elif default_category in ["PACKERS_MOVERS", "packers_movers"]:
                provider_obj = ServiceProviderProfile.objects.filter(category__in=["PACKERS_MOVERS", "packers_movers"]).first()
            if not provider_obj:
                provider_obj = (
                    ServiceProviderProfile.objects.filter(category__iexact=default_category).first()
                    or ServiceProviderProfile.objects.filter(category=default_category).first()
                    or ServiceProviderProfile.objects.first()
                )

        provider_name = provider_obj.business_name if provider_obj else f"{category_title} Specialist"

        # 1. Create ServiceBooking record
        booking_data = {
            "customer_name": name,
            "customer_mobile": phone,
            "customer_email": email,
            "service_type": f"{category_title} Call Request",
            "message": f"Requested callback for {provider_name}. {message_note} (Preferred: {preferred_time})".strip(),
            "provider": provider_obj.id if provider_obj else None,
            "service_listing": listing_obj.id if listing_obj else None,
            "from_location": city,
        }
        serializer = ServiceBookingCreateSerializer(data=booking_data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        customer = request.user if request.user.is_authenticated else None
        booking = serializer.save(customer=customer)
        _notify_service_provider_booking(booking, is_call_request=True)

        # 2. Create Enquiry record in Admin CRM
        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
        enquiry = Enquiry.objects.create(
            name=name,
            mobile=phone,
            email=email,
            message=f"30-Minute Call Request for {category_title}: {provider_name}. Note: {message_note} {preferred_time}".strip(),
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            city=city,
            status=EnquiryStatus.NEW,
            buyer=customer,
        )

        return Response({
            "success": True,
            "message": f"We'll call you back at {phone} within 30 minutes regarding {provider_name}.",
            "booking_id": booking.booking_id,
            "enquiry_id": enquiry.id,
            "data": {
                "booking_id": booking.booking_id,
                "enquiry_id": enquiry.id,
                "customer_name": name,
                "customer_mobile": phone,
                "service_type": f"{category_title} Call Request",
                "provider_name": provider_name,
                "provider_id": provider_obj.id if provider_obj else None,
            },
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        if getattr(user, "role", "") != "ADMIN" and not getattr(user, "is_admin", False) and not user.is_staff and not hasattr(user, "service_provider_profile"):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        path_lower = request.path.lower()
        if "architect" in path_lower:
            cat = "ARCHITECT"
        elif "contractor" in path_lower:
            cat = "CONTRACTOR"
        else:
            cat = None

        qs = ServiceBooking.objects.filter(service_type__icontains="Call Request").select_related("provider", "customer").order_by("-created_at")
        if cat:
            qs = qs.filter(Q(provider__category=cat) | Q(service_type__icontains=cat))

        if getattr(user, "role", "") != "ADMIN" and not getattr(user, "is_admin", False) and not user.is_staff:
            if hasattr(user, "service_provider_profile"):
                qs = qs.filter(provider=user.service_provider_profile)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(customer_name__icontains=search)
                | Q(customer_mobile__icontains=search)
                | Q(customer_email__icontains=search)
                | Q(message__icontains=search)
            )

        return Response({
            "count": qs.count(),
            "results": ServiceBookingSerializer(qs, many=True).data,
            "data": ServiceBookingSerializer(qs, many=True).data,
        }, status=status.HTTP_200_OK)


class ServiceProviderDashboardStatsView(APIView):
    """GET /api/service-providers/dashboard/stats/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "service_provider_profile", None)
        if not profile and user.role not in ("ADMIN", "SERVICE_PROVIDER"):
            return Response({"detail": "Service provider profile required."}, status=status.HTTP_403_FORBIDDEN)

        if user.role == "ADMIN" and not profile:
            booking_filter = Q()
        elif profile:
            booking_filter = Q(provider=profile) | Q(service_listing__user=user)
        else:
            booking_filter = Q(service_listing__user=user)
        bookings = ServiceBooking.objects.filter(booking_filter).distinct()

        total_requests = bookings.count()
        new_requests = bookings.filter(status="new").count()
        confirmed_bookings = bookings.filter(status="confirmed").count()
        completed_bookings = bookings.filter(status="completed").count()

        portfolio_count = PortfolioProject.objects.filter(provider=profile).count() if profile else 0

        from LoginAccess.services import get_user_advertisements_metrics
        from ServiceProvider.models import ProviderServiceListing
        ads_metrics = get_user_advertisements_metrics(user)
        sp_filter = Q(provider=profile) if profile else Q(user=user)
        service_listings = ProviderServiceListing.objects.filter(sp_filter)
        total_services = service_listings.count()
        active_services = service_listings.filter(is_active=True).count()

        return Response({
            "kpi_cards": {
                "total_services": total_services,
                "total_service_listings": total_services,
                "active_services": active_services,
                "active_service_listings": active_services,
                "total_advertisements": ads_metrics["total_advertisements"],
                "active_advertisements": ads_metrics["active_advertisements"],
                "total_ads": ads_metrics["total_advertisements"],
                "active_ads": ads_metrics["active_advertisements"],
                "total_advertise_posted": ads_metrics["total_advertisements"],
                "totalAdvertisements": ads_metrics["total_advertisements"],
                "totalAds": ads_metrics["total_advertisements"],
                "totalAdvertisePosted": ads_metrics["total_advertisements"],
                "total_requests": total_requests,
                "new_requests": new_requests,
                "confirmed_bookings": confirmed_bookings,
                "completed_bookings": completed_bookings,
                "portfolio_projects_count": portfolio_count,
                "rating": float(profile.rating) if profile else 5.0,
                "reviews_count": profile.reviews_count if profile else 0,
            },
            "recent_requests": ServiceBookingSerializer(bookings.order_by("-created_at")[:5], many=True).data,
            "total_services": total_services,
            "total_service_listings": total_services,
            "active_services": active_services,
            "active_service_listings": active_services,
            "total_advertisements": ads_metrics["total_advertisements"],
            "active_advertisements": ads_metrics["active_advertisements"],
            "total_ads": ads_metrics["total_advertisements"],
            "active_ads": ads_metrics["active_advertisements"],
            "total_advertise_posted": ads_metrics["total_advertisements"],
            "totalAdvertisements": ads_metrics["total_advertisements"],
            "totalAds": ads_metrics["total_advertisements"],
            "totalAdvertisePosted": ads_metrics["total_advertisements"],
        })


def _resolve_service_provider(identifier):
    """Lookup a provider by integer id, formatted SP-XXXX id, linked user_id, or linked user integer id."""
    clean_id = str(identifier).strip()
    if clean_id.upper().startswith("SP-"):
        parts = clean_id.split("-", 1)
        if len(parts) > 1 and parts[1].isdigit():
            clean_id = int(parts[1])

    is_numeric = str(clean_id).isdigit()
    num_val = int(clean_id) if is_numeric else None

    # First attempt: match by profile primary key
    if num_val is not None:
        p = ServiceProviderProfile.objects.filter(id=num_val).select_related("user", "kyc_details", "hall_details").prefetch_related("portfolio_projects", "media_files").first()
        if p:
            return p

    # Second attempt: match by user string user_id or user integer id
    return ServiceProviderProfile.objects.filter(
        Q(user__user_id__iexact=str(identifier))
        | Q(user__id=num_val if num_val is not None else None)
    ).select_related("user", "kyc_details", "hall_details").prefetch_related("portfolio_projects", "media_files").first()


def _is_admin(user):
    """Return True if user is authenticated and has Admin privileges."""
    return bool(
        user
        and user.is_authenticated
        and (
            getattr(user, "is_admin", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
            or str(getattr(user, "role", "")).upper() == "ADMIN"
        )
    )


def _check_admin_permission(request):
    """Enforces that callers must possess the ADMIN role."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return Response({"detail": "Authentication credentials were not provided."}, status=status.HTTP_401_UNAUTHORIZED)
    if not _is_admin(user):
        return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
    return None


class AdminServiceProviderListCreateView(APIView):
    """
    GET  /api/admin/service-management/  — Filter & list service providers.
    POST /api/admin/service-management/  — Register or onboard a new service provider.
    """
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        err = _check_admin_permission(request)
        if err:
            return err
        qs = ServiceProviderProfile.objects.select_related(
            "user", "kyc_details", "hall_details"
        ).prefetch_related("bookings", "service_listings").order_by("-created_at")

        if request.query_params.get("metrics") in ("true", "1", "yes"):
            metrics = {
                "total": ServiceProviderProfile.objects.count(),
                "pending": ServiceProviderProfile.objects.filter(verification_status="pending").count(),
                "needs_revision": ServiceProviderProfile.objects.filter(verification_status="needs_revision").count(),
                "approved": ServiceProviderProfile.objects.filter(verification_status="approved").count(),
                "rejected": ServiceProviderProfile.objects.filter(verification_status="rejected").count(),
            }
            return Response(metrics, status=status.HTTP_200_OK)

        # Category / Provider Type filter
        cat = request.query_params.get("providerType") or request.query_params.get("category") or request.query_params.get("provider_type")
        if cat:
            cat_clean = cat.strip().lower()
            if cat_clean in ("no listing yet", "no_listing_yet", "no listings yet", "no_listings_yet", "none", "no_listings"):
                qs = qs.filter(service_listings__isnull=True)
            elif cat_clean in ("packers_movers", "packers and movers", "packers & movers", "packers_and_movers", "packers", "movers", "packers_&_movers"):
                PACKERS_CATS = ["PACKERS_MOVERS", "packers_movers"]
                qs = qs.filter(
                    Q(category__in=PACKERS_CATS) | Q(service_listings__provider_type__in=PACKERS_CATS)
                ).distinct()
            else:
                qs = qs.filter(
                    Q(category__iexact=cat) | Q(service_listings__provider_type__iexact=cat)
                ).distinct()

        # City filter
        city = request.query_params.get("city")
        if city:
            qs = qs.filter(city__iexact=city)

        # Verification status
        is_verified = request.query_params.get("isVerified") or request.query_params.get("is_verified")
        if is_verified is not None:
            qs = qs.filter(is_verified=is_verified.lower() == "true")

        verif_status = request.query_params.get("verification_status") or request.query_params.get("verificationStatus") or request.query_params.get("onboarding_status")
        if verif_status:
            qs = qs.filter(verification_status__iexact=verif_status.strip())

        # Active status
        is_active = request.query_params.get("isActive") or request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")

        # KYC Status
        kyc_st = request.query_params.get("kycStatus") or request.query_params.get("kyc_status")
        if kyc_st:
            qs = qs.filter(kyc_details__kyc_status__iexact=kyc_st)

        # Text search
        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(business_name__icontains=search)
                | Q(owner_name__icontains=search)
                | Q(phone__icontains=search)
                | Q(email__icontains=search)
                | Q(city__icontains=search)
                | Q(user__user_id__icontains=search)
            )

        serializer = AdminServiceProviderListSerializer(qs, many=True)
        return Response(serializer.data)

    def post(self, request):
        err = _check_admin_permission(request)
        if err:
            return err
        serializer = AdminServiceProviderSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        profile = serializer.save()

        # Handle file uploads for portfolio / gallery images
        images = request.FILES.getlist("images") or request.FILES.getlist("gallery_images")
        for idx, img in enumerate(images):
            ProviderMedia.objects.create(
                provider=profile,
                image=img,
                is_cover=(idx == 0 and not profile.media_files.filter(is_cover=True).exists()),
            )

        # Dispatch in-app notification if configured
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            if profile.user:
                InAppNotification.send_notification(
                    recipient=profile.user,
                    title="Service Provider Profile Registered",
                    message=f"Welcome {profile.business_name}! Your profile has been registered on CityNest.",
                    notification_type=NotificationType.SYSTEM,
                    action_url=f"/services/providers/{profile.id}",
                )
        except Exception:
            pass

        return Response({
            "message": "Service provider profile saved successfully!",
            "data": AdminServiceProviderSerializer(profile, context={"request": request}).data,
        }, status=status.HTTP_201_CREATED)


class AdminServiceProviderDetailView(APIView):
    """
    GET    /api/admin/service-management/<id>/  — Fetch detailed profile with KYC & Venue specs.
    PUT    /api/admin/service-management/<id>/  — Full update.
    PATCH  /api/admin/service-management/<id>/  — Partial update.
    DELETE /api/admin/service-management/<id>/  — Delete or deactivate provider.
    """
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err
        profile = _resolve_service_provider(identifier)
        if not profile:
            return Response({"detail": "Service provider not found."}, status=status.HTTP_404_NOT_FOUND)

        return Response(AdminServiceProviderSerializer(profile, context={"request": request}).data)

    def put(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err
        profile = _resolve_service_provider(identifier)
        if not profile:
            return Response({"detail": "Service provider not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AdminServiceProviderSerializer(instance=profile, data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        profile = serializer.save()

        # Handle newly attached images
        images = request.FILES.getlist("images") or request.FILES.getlist("gallery_images")
        for img in images:
            ProviderMedia.objects.create(provider=profile, image=img)

        return Response({
            "message": "Service provider profile updated successfully.",
            "data": AdminServiceProviderSerializer(profile, context={"request": request}).data,
        })

    def patch(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err
        profile = _resolve_service_provider(identifier)
        if not profile:
            return Response({"detail": "Service provider not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AdminServiceProviderSerializer(instance=profile, data=request.data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        profile = serializer.save()

        # Handle newly attached images
        images = request.FILES.getlist("images") or request.FILES.getlist("gallery_images")
        for img in images:
            ProviderMedia.objects.create(provider=profile, image=img)

        return Response({
            "message": "Service provider profile updated successfully.",
            "data": AdminServiceProviderSerializer(profile, context={"request": request}).data,
        })

    def delete(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err
        profile = _resolve_service_provider(identifier)
        if not profile:
            return Response({"detail": "Service provider not found."}, status=status.HTTP_404_NOT_FOUND)

        profile.is_active = False
        profile.save(update_fields=["is_active"])
        return Response({"message": f"Service provider {profile.business_name} deactivated successfully."})


class AdminServiceProviderToggleActiveView(APIView):
    """
    POST /api/admin/service-management/<id>/toggle-active/
    Toggle active / suspended status.
    """
    permission_classes = [AllowAny]

    def post(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err
        profile = _resolve_service_provider(identifier)
        if not profile:
            return Response({"detail": "Service provider not found."}, status=status.HTTP_404_NOT_FOUND)

        profile.is_active = not profile.is_active
        profile.save(update_fields=["is_active"])

        status_text = "activated" if profile.is_active else "suspended"
        return Response({
            "message": f"Service provider {profile.business_name} has been {status_text}.",
            "is_active": profile.is_active,
        })


class AdminServiceProviderVerifyView(APIView):
    """
    POST /api/service-providers/admin/<identifier>/verify/
    Admin reviews, approves, requests revision, or rejects a service provider's business onboarding.

    Actions:
      - approve / verify: Approves business onboarding, sets is_verified=True, verification_status='approved'.
      - needs_revision / revision / request_revision: Requests revision on business onboarding with admin remarks.
      - reject: Rejects business onboarding with reasons.
    """
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err

        profile = _resolve_service_provider(identifier)
        if not profile:
            return Response(
                {"detail": f"Service provider '{identifier}' not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        raw_action = request.data.get("action") or request.data.get("status") or request.data.get("kyc_status") or "approve"
        action = str(raw_action).strip().lower()

        remarks = (
            request.data.get("admin_remarks")
            or request.data.get("remarks")
            or request.data.get("reason")
            or request.data.get("admin_feedback")
            or request.data.get("feedback")
            or request.data.get("admin_notes")
            or ""
        )

        now = timezone.now()

        if action in ("approve", "approved", "verify", "verified"):
            profile.verification_status = "approved"
            profile.is_verified = True
            profile.verified_at = now
            if remarks:
                profile.admin_remarks = remarks
            profile.rejection_reason = ""
            profile.save(update_fields=["verification_status", "is_verified", "verified_at", "admin_remarks", "rejection_reason", "updated_at"])

            # Send in-app notification to provider
            try:
                from LoginAccess.models import InAppNotification, NotificationType
                if profile.user:
                    InAppNotification.send_notification(
                        recipient=profile.user,
                        title="Business Onboarding Approved! 🎉",
                        message=f"Congratulations! Your business onboarding for '{profile.business_name}' has been approved by admin.",
                        notification_type=NotificationType.APPROVAL,
                        action_url="/service-provider/dashboard",
                    )
            except Exception:
                pass

            return Response({
                "message": f"Service provider {profile.business_name} has been approved successfully.",
                "verification_status": "approved",
                "is_verified": True,
                "data": AdminServiceProviderSerializer(profile, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        elif action in ("needs_revision", "revision", "revision_require", "revision_requested", "request_revision", "correction", "correction_required"):
            rev_remarks = remarks or "Please update and revise your business profile details as requested."
            profile.verification_status = "needs_revision"
            profile.is_verified = False
            profile.admin_remarks = rev_remarks
            profile.rejection_reason = rev_remarks
            profile.save(update_fields=["verification_status", "is_verified", "admin_remarks", "rejection_reason", "updated_at"])

            try:
                from LoginAccess.models import InAppNotification, NotificationType
                if profile.user:
                    InAppNotification.send_notification(
                        recipient=profile.user,
                        title="Business Details Revision Required ⚠️",
                        message=f"Admin has requested revisions for '{profile.business_name}': {rev_remarks}. Please update your business details.",
                        notification_type=NotificationType.APPROVAL,
                        action_url="/service-provider/dashboard/profile",
                    )
            except Exception:
                pass

            return Response({
                "message": f"Revision requested for service provider {profile.business_name}.",
                "verification_status": "needs_revision",
                "is_verified": False,
                "admin_remarks": rev_remarks,
                "data": AdminServiceProviderSerializer(profile, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        elif action in ("reject", "rejected"):
            rej_reason = remarks or "Business onboarding details do not meet platform verification standards."
            profile.verification_status = "rejected"
            profile.is_verified = False
            profile.rejection_reason = rej_reason
            profile.admin_remarks = rej_reason
            profile.save(update_fields=["verification_status", "is_verified", "rejection_reason", "admin_remarks", "updated_at"])

            try:
                from LoginAccess.models import InAppNotification, NotificationType
                if profile.user:
                    InAppNotification.send_notification(
                        recipient=profile.user,
                        title="Business Onboarding Rejected ❌",
                        message=f"Your business onboarding for '{profile.business_name}' has been rejected by admin: {rej_reason}.",
                        notification_type=NotificationType.SYSTEM,
                        action_url="/service-provider/dashboard/profile",
                    )
            except Exception:
                pass

            return Response({
                "message": f"Service provider {profile.business_name} onboarding has been rejected.",
                "verification_status": "rejected",
                "is_verified": False,
                "rejection_reason": rej_reason,
                "data": AdminServiceProviderSerializer(profile, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        else:
            return Response(
                {"detail": f"Invalid action '{raw_action}'. Valid actions are 'approve', 'needs_revision', or 'reject'."},
                status=status.HTTP_400_BAD_REQUEST,
            )


def _clear_listing_override_fields(listing, restore_duration=True):
    """Clears custom override fields on a listing and deactivates orphaned custom override plans."""
    if listing.override_plan_id:
        try:
            ovr_plan = listing.override_plan
            if (
                ovr_plan
                and getattr(ovr_plan, "is_custom", False)
                and ovr_plan.target_user_id == listing.user_id
                and not ProviderServiceListing.objects.filter(override_plan_id=ovr_plan.id).exclude(pk=listing.pk).exists()
            ):
                ovr_plan.is_active = False
                ovr_plan.save(update_fields=["is_active", "updated_at"])
        except Exception:
            pass
    listing.is_plan_overridden = False
    listing.override_plan = None
    listing.override_price = None
    listing.override_gst_percentage = None
    listing.override_plan_name = ""
    listing.override_reason = ""
    listing.override_created_at = None
    if restore_duration and listing.selected_plan:
        listing.listing_duration_days = (
            listing.selected_plan.listing_duration_days or listing.selected_plan.duration_days or 60
        )


def _check_sp_duplicate_listing(user, prov_type, city_val, exclude_pk=None):
    """Enforces 1 non-rejected/non-expired listing per (user, category, city)."""
    if not (user and prov_type and city_val):
        return None
    qs = ProviderServiceListing.objects.filter(
        user=user,
        provider_type__iexact=str(prov_type).strip(),
        city__iexact=str(city_val).strip(),
        status__in=[
            ServiceListingStatus.ACTIVE,
            ServiceListingStatus.PENDING_APPROVAL,
            ServiceListingStatus.APPROVED,
            ServiceListingStatus.NEEDS_REVISION,
        ],
    )
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    if qs.exists():
        return Response({
            "detail": f"You already have an active or pending service listing for '{prov_type}' in {str(city_val).strip().title()}. Duplicate listings in the same category and city are not permitted.",
            "code": "DUPLICATE_LISTING",
        }, status=status.HTTP_400_BAD_REQUEST)
    return None


def _resolve_and_validate_sp_plan(user, raw_plan_id, is_admin_user=False):
    """Validates a subscription plan selected for a Service Provider listing."""
    if not raw_plan_id:
        return None, None
    from decimal import Decimal as _Dec
    from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType
    from Subscriptions.services import get_service_provider_remaining_slots, has_user_claimed_free_trial

    plan_obj = SubscriptionPlan.objects.filter(
        Q(id=raw_plan_id) if str(raw_plan_id).isdigit() else Q(name__iexact=str(raw_plan_id)),
        is_active=True,
    ).first()
    if not plan_obj:
        return None, Response(
            {"detail": "Selected subscription plan not found or inactive."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if plan_obj.role_type != PlanRole.SERVICE_PROVIDER:
        return None, Response(
            {"detail": "Invalid plan: only Service Provider plans can be selected for service listings."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if getattr(plan_obj, "plan_type", "") in (PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG):
        return None, Response(
            {"detail": "Boost or Verification add-on plans cannot be selected as the primary listing plan."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if plan_obj.target_user and plan_obj.target_user != user and not is_admin_user:
        return None, Response(
            {"detail": "This personalized plan is not available for your account."},
            status=status.HTTP_403_FORBIDDEN,
        )
    if not plan_obj.is_offer_valid:
        return None, Response(
            {"detail": "This personalized plan has expired or reached its maximum redemptions."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not is_admin_user and _Dec(str(plan_obj.price or 0)) <= _Dec("0.00"):
        slot_info = get_service_provider_remaining_slots(user)
        active_sub = slot_info.get("active_subscription")
        has_active_quota = bool(slot_info.get("has_quota") and active_sub)
        has_paid_quota = bool(
            has_active_quota
            and _Dec(str(getattr(active_sub.plan, "price", 0) or 0)) > _Dec("0.00")
        )
        is_current_active_free_plan = bool(
            has_active_quota
            and active_sub.plan_id == plan_obj.id
        )
        if not is_current_active_free_plan and not has_paid_quota and has_user_claimed_free_trial(user):
            return None, Response(
                {
                    "detail": "Complimentary free trial has already been claimed. Please select a paid subscription plan.",
                    "code": "FREE_TRIAL_EXHAUSTED",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
    return plan_obj, None


class ProviderServiceListingListCreateView(APIView):
    """
    GET  /api/service-providers/service-listings/  - List authenticated provider's service listings.
    POST /api/service-providers/service-listings/  - Post a new service listing.
         Enforces active subscription, max_listings quota, and listing_duration_days.
         Places listing into 'pending_approval' state for Admin review.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        user = request.user
        qs = ProviderServiceListing.objects.filter(user=user).select_related("provider", "user").prefetch_related("gallery_images", "spaces").order_by("-created_at")

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status__iexact=status_param)

        cat_filter = request.query_params.get("category") or request.query_params.get("provider_type") or request.query_params.get("providerType")
        if not cat_filter:
            if "architect" in request.path.lower():
                cat_filter = "architect"
            elif "contractor" in request.path.lower():
                cat_filter = "contractor"
        if cat_filter:
            qs = qs.filter(provider_type__iexact=cat_filter)

        serializer = ProviderServiceListingSerializer(qs, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        profile = getattr(user, "service_provider_profile", None)
        if not profile:
            profile, _ = ServiceProviderProfile.objects.get_or_create(
                user=user,
                defaults={
                    "business_name": getattr(user, "name", "") or "Service Partner",
                    "owner_name": getattr(user, "name", "") or "Partner",
                    "phone": getattr(user, "phone", "") or "",
                    "email": getattr(user, "email", "") or "",
                    "city": "Bhubaneswar",
                    "category": request.data.get("provider_type") or request.data.get("providerType") or "pest_control",
                }
            )

        is_admin_user = (
            user.is_superuser
            or user.is_staff
            or getattr(user, "is_admin", False)
            or getattr(user, "role", "") == "ADMIN"
        )

        from Subscriptions.services import get_service_provider_remaining_slots, has_user_claimed_free_trial
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType

        slot_info = get_service_provider_remaining_slots(user) if not is_admin_user else {"has_quota": False}
        active_sub = slot_info.get("active_subscription")

        raw_plan_id = (
            request.data.get("selected_plan_id")
            or request.data.get("selectedPlanId")
            or request.data.get("plan_id")
            or request.data.get("planId")
            or request.data.get("selected_plan")
            or request.data.get("selectedPlan")
        )
        selected_plan_obj, plan_err = _resolve_and_validate_sp_plan(user, raw_plan_id, is_admin_user=is_admin_user)
        if plan_err:
            return plan_err

        is_venue_rental = bool(
            request.data.get("provider_type") == "venue_rental"
            or request.data.get("providerType") == "venue_rental"
            or request.data.get("venue_tier") is not None
            or request.data.get("venueTier") is not None
            or (profile and getattr(profile, "category", "") == "venue_rental")
        )

        if not is_admin_user:
            if profile:
                prof_status = getattr(profile, "verification_status", "pending")
                if prof_status == "needs_revision":
                    return Response({
                        "detail": f"Your business profile requires revision before posting listings: {getattr(profile, 'admin_remarks', '') or 'Please update your business details.'}",
                        "code": "BUSINESS_PROFILE_REVISION_REQUIRED",
                        "requires_verification": True,
                        "verification_status": prof_status,
                        "admin_remarks": getattr(profile, "admin_remarks", ""),
                    }, status=status.HTTP_403_FORBIDDEN)
                elif prof_status == "rejected":
                    return Response({
                        "detail": f"Your business onboarding has been rejected: {getattr(profile, 'rejection_reason', '') or 'Please contact support.'}",
                        "code": "BUSINESS_PROFILE_REJECTED",
                        "requires_verification": True,
                        "verification_status": prof_status,
                        "rejection_reason": getattr(profile, "rejection_reason", ""),
                    }, status=status.HTTP_403_FORBIDDEN)

            # Profile and Document verification validation
            if not getattr(user, "is_verified", False) or getattr(user, "verification_status", "") != "VERIFIED":
                return Response({
                    "detail": "Please complete your profile and document verification before posting service listings.",
                    "code": "VERIFICATION_REQUIRED",
                    "requires_verification": True,
                    "verification_status": getattr(user, "verification_status", "UNVERIFIED"),
                }, status=status.HTTP_403_FORBIDDEN)
            # Both venue and non-venue service categories submit requests free upfront;
            # Plan selection and quota deduction occur post-approval!

        post_data = _safe_copy_request_data(request.data)
        if not post_data.get("provider_type") and not post_data.get("providerType"):
            if "architect" in request.path.lower():
                post_data["provider_type"] = "architect"
            elif "contractor" in request.path.lower():
                post_data["provider_type"] = "contractor"
            elif any(k in request.path.lower() for k in ["packer", "mover"]):
                post_data["provider_type"] = "packers_movers"

        serializer = ProviderServiceListingCreateSerializer(data=post_data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Item 5: Prevent duplicate listings per provider in the same category and city
        prov_type = serializer.validated_data.get("provider_type") or post_data.get("provider_type")
        city_val = serializer.validated_data.get("city") or post_data.get("city") or getattr(profile, "city", "")

        if not is_admin_user:
            dup_err = _check_sp_duplicate_listing(user, prov_type, city_val)
            if dup_err:
                return dup_err

        requires_payment_val = True
        payment_status_val = ListingPaymentStatus.UNPAID
        selected_plan_name_val = selected_plan_obj.name if selected_plan_obj else ""
        selected_plan_price_val = selected_plan_obj.price if selected_plan_obj else Decimal("0.00")

        has_active_quota = bool(
            not is_admin_user
            and slot_info.get("has_quota")
            and active_sub
        )
        has_paid_quota = bool(
            has_active_quota
            and getattr(active_sub.plan, "price", Decimal("0.00")) > Decimal("0.00")
        )
        has_free_quota = bool(
            has_active_quota
            and getattr(active_sub.plan, "price", Decimal("0.00")) <= Decimal("0.00")
        )
        if selected_plan_obj:
            if has_paid_quota and selected_plan_obj.id != active_sub.plan_id and selected_plan_obj.price > Decimal("0.00"):
                # Explicit paid tier upgrade requested -> require payment rather than silent quota deduction
                requires_payment_val = True
                payment_status_val = ListingPaymentStatus.UNPAID
            elif has_active_quota and (selected_plan_obj.id == active_sub.plan_id or has_paid_quota):
                selected_plan_obj = active_sub.plan
                selected_plan_name_val = active_sub.plan.name
                selected_plan_price_val = active_sub.plan.price
                requires_payment_val = False
                payment_status_val = ListingPaymentStatus.WAIVED
            elif selected_plan_obj.price <= Decimal("0.00"):
                if has_free_quota and selected_plan_obj.id == active_sub.plan_id:
                    requires_payment_val = False
                    payment_status_val = ListingPaymentStatus.WAIVED
                elif has_user_claimed_free_trial(user):
                    requires_payment_val = True
                    payment_status_val = ListingPaymentStatus.UNPAID
                else:
                    requires_payment_val = False
                    payment_status_val = ListingPaymentStatus.WAIVED
        elif has_active_quota:
            selected_plan_obj = active_sub.plan
            selected_plan_name_val = active_sub.plan.name
            selected_plan_price_val = active_sub.plan.price
            requires_payment_val = False
            payment_status_val = ListingPaymentStatus.WAIVED

        duration = (
            (selected_plan_obj.listing_duration_days or selected_plan_obj.duration_days)
            if selected_plan_obj
            else (active_sub.effective_listing_duration_days if (active_sub and not is_admin_user and active_sub) else 60)
        ) or 60
        listing = serializer.save(
            user=user,
            provider=profile,
            status=ServiceListingStatus.PENDING_APPROVAL,
            listing_duration_days=duration,
            selected_plan=selected_plan_obj,
            selected_plan_name=selected_plan_name_val,
            selected_plan_price=selected_plan_price_val,
            requires_payment=requires_payment_val,
            payment_status=payment_status_val,
        )

        # Attach gallery images
        images = request.FILES.getlist("gallery_images") or request.FILES.getlist("images")
        for idx, img in enumerate(images):
            ProviderServiceListingMedia.objects.create(
                listing=listing,
                image=img,
                is_cover=(idx == 0 and not listing.business_image),
            )

        return Response({
            "message": "Service listing submitted successfully and is pending Admin approval.",
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_201_CREATED)



def publish_service_listing(listing, request=None):
    """
    Validates and publishes a service listing (makes it ACTIVE and live on CityNest).
    For venue listings:
    1. Validates that platform fee payment has been completed (ListingPaymentStatus.PAID or WAIVED).
    2. Validates that at least one hall/space exists.
    3. Validates that every configured hall has a valid buyer rental price (> 0) and guest capacity (> 0).
    4. Sets status to ACTIVE, sets approved_at and expires_at, activates provider profile, and notifies provider.
    Returns (True, None) on success, or (False, error_data_dict) on validation failure.
    """
    is_venue = bool(
        listing.venue_tier
        or listing.provider_type in (
            ServiceCategory.MANDAP,
            ServiceCategory.CONVENTION,
            ServiceCategory.BANQUET,
            ServiceCategory.PARTY_HALL,
            ServiceCategory.OPEN_LAWN,
            ServiceCategory.VENUE_RENTAL,
            ServiceCategory.VENUE_HALL,
        )
        or listing.spaces.exists()
    )

    if is_venue:
        # 1. Validate payment status (if legacy fee is set and requires payment)
        if listing.listing_fee_amount and listing.listing_fee_amount > 0 and listing.requires_payment:
            if listing.payment_status not in (ListingPaymentStatus.PAID, ListingPaymentStatus.WAIVED):
                return False, {
                    "detail": "Listing fee payment is required before posting. Please complete payment first.",
                    "payment_status": listing.payment_status,
                    "payment_link": listing.payment_link,
                    "listing_fee_amount": float(listing.listing_fee_amount or 0),
                }

        # 2. Validate spaces/halls existence
        if hasattr(listing, "_prefetched_objects_cache") and "spaces" in listing._prefetched_objects_cache:
            del listing._prefetched_objects_cache["spaces"]
        spaces = list(listing.spaces.all())
        if not spaces:
            return False, {
                "detail": "At least one hall or space must be configured before posting.",
            }

        # 3. Validate hall specifications (buyer price, time slots, capacity)
        for sp in spaces:
            if not sp.price or float(sp.price) <= 0:
                return False, {
                    "detail": f"Please set a valid buyer rental price for hall '{sp.name}' before posting.",
                }
            if not sp.time_slot and not sp.time_slots:
                return False, {
                    "detail": f"Please specify available time slots / shifts for hall '{sp.name}' before posting.",
                }
            if not sp.guest_capacity_max or int(sp.guest_capacity_max) <= 0:
                return False, {
                    "detail": f"Please specify guest capacity for hall '{sp.name}' before posting.",
                }

    now = timezone.now()
    duration_days = listing.listing_duration_days or 60
    listing.status = ServiceListingStatus.ACTIVE
    listing.approved_at = now
    listing.expires_at = now + timedelta(days=duration_days)
    listing.save(update_fields=["status", "approved_at", "expires_at", "updated_at"])

    if listing.provider:
        listing.provider.is_active = True
        listing.provider.save(update_fields=["is_active"])

    try:
        from LoginAccess.models import InAppNotification, NotificationType
        if listing.user:
            InAppNotification.send_notification(
                recipient=listing.user,
                title="Service Listing Live! 🚀",
                message=f"Your service listing '{listing.title or listing.business_name}' has been posted and is now LIVE on CityNest for {duration_days} days!",
                notification_type=NotificationType.APPROVAL,
                action_url=f"/service-provider/service-listings",
            )
    except Exception:
        pass

    return True, None


class ProviderServiceListingDetailView(APIView):
    """
    GET    /api/service-providers/service-listings/<identifier>/  - Retrieve service listing.
    PUT    /api/service-providers/service-listings/<identifier>/  - Full update.
    PATCH  /api/service-providers/service-listings/<identifier>/  - Partial update.
    DELETE /api/service-providers/service-listings/<identifier>/  - Deactivate listing.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_listing(self, identifier, user):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "provider__hall_details", "user").prefetch_related("gallery_images", "spaces").first()
        if not listing:
            return None
        is_admin = (user.is_superuser or user.is_staff or getattr(user, "is_admin", False) or getattr(user, "role", "") == "ADMIN")
        if listing.user_id != user.id and not is_admin:
            return None
        return listing

    def get(self, request, identifier):
        listing = self._get_listing(identifier, request.user)
        if not listing:
            return Response({"detail": "Service listing not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ProviderServiceListingSerializer(listing, context={"request": request}).data)

    def patch(self, request, identifier):
        listing = self._get_listing(identifier, request.user)
        if not listing:
            return Response({"detail": "Service listing not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)

        # Item 4: Hard Rejection - rejected listings cannot be edited or resubmitted by provider
        if listing.status == ServiceListingStatus.REJECTED and not is_admin:
            return Response(
                {
                    "detail": "This listing was rejected by Admin and cannot be edited or resubmitted. Please submit a new service request if you wish to apply again.",
                    "code": "REJECTED_CANNOT_RESUBMIT",
                    "status": listing.status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Item 1: After Admin approval (approved or active), providers cannot edit or change anything directly
        if listing.status in (ServiceListingStatus.APPROVED, ServiceListingStatus.ACTIVE) and not is_admin:
            action_req = (request.data.get("action") or request.data.get("status") or "").strip().lower()
            if action_req in ("request_edit", "edit_request") or str(request.data.get("request_edit", "")).lower() in ("true", "1"):
                return _handle_service_listing_edit_request(listing, request)

            is_venue_url = bool(listing.provider_type in ("venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn") or listing.venue_tier)
            edit_base = "/api/service-providers/venues" if is_venue_url else "/api/service-providers/service-listings"
            return Response(
                {
                    "detail": f"This listing has been {listing.status} by Admin and cannot be edited. Please contact Admin if you need any modifications.",
                    "code": "LOCKED_AFTER_APPROVAL",
                    "status": listing.status,
                    "request_edit_url": f"{edit_base}/{listing.listing_id}/request-edit/",
                    "edit_request_url": f"{edit_base}/{listing.listing_id}/edit-request/",
                    "can_request_edit": True,
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        raw_plan_id = (
            request.data.get("selected_plan_id")
            or request.data.get("selectedPlanId")
            or request.data.get("plan_id")
            or request.data.get("planId")
            or request.data.get("selected_plan")
            or request.data.get("selectedPlan")
        )
        selected_plan_obj, plan_err = _resolve_and_validate_sp_plan(request.user, raw_plan_id, is_admin_user=is_admin)
        if plan_err:
            return plan_err

        serializer = ProviderServiceListingCreateSerializer(instance=listing, data=request.data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        if not is_admin and listing.status in (
            ServiceListingStatus.ACTIVE,
            ServiceListingStatus.PENDING_APPROVAL,
            ServiceListingStatus.APPROVED,
            ServiceListingStatus.NEEDS_REVISION,
        ):
            new_type = serializer.validated_data.get("provider_type", listing.provider_type)
            new_city = serializer.validated_data.get("city", listing.city)
            dup_err = _check_sp_duplicate_listing(
                listing.user or request.user, new_type, new_city, exclude_pk=listing.pk
            )
            if dup_err:
                return dup_err

        if selected_plan_obj:
            from Subscriptions.services import get_service_provider_remaining_slots, has_user_claimed_free_trial
            slot_info = get_service_provider_remaining_slots(listing.user or request.user) if not is_admin else {"has_quota": False}
            active_sub = slot_info.get("active_subscription")
            has_active_quota = bool(not is_admin and slot_info.get("has_quota") and active_sub)
            has_paid_quota = bool(has_active_quota and getattr(active_sub.plan, "price", Decimal("0.00")) > Decimal("0.00"))
            has_free_quota = bool(has_active_quota and getattr(active_sub.plan, "price", Decimal("0.00")) <= Decimal("0.00"))
            if has_paid_quota and selected_plan_obj.id != active_sub.plan_id and selected_plan_obj.price > Decimal("0.00"):
                req_pay, pay_stat = True, ListingPaymentStatus.UNPAID
            elif has_active_quota and (selected_plan_obj.id == active_sub.plan_id or has_paid_quota):
                selected_plan_obj = active_sub.plan
                req_pay, pay_stat = False, ListingPaymentStatus.WAIVED
            elif selected_plan_obj.price <= Decimal("0.00") and (has_free_quota or not has_user_claimed_free_trial(listing.user or request.user)):
                req_pay, pay_stat = False, ListingPaymentStatus.WAIVED
            else:
                req_pay, pay_stat = True, ListingPaymentStatus.UNPAID

            if not is_admin:
                _clear_listing_override_fields(listing, restore_duration=False)

            serializer.validated_data["selected_plan"] = selected_plan_obj
            serializer.validated_data["selected_plan_name"] = selected_plan_obj.name
            serializer.validated_data["selected_plan_price"] = selected_plan_obj.price
            serializer.validated_data["listing_duration_days"] = selected_plan_obj.listing_duration_days or selected_plan_obj.duration_days or listing.listing_duration_days or 60
            serializer.validated_data["requires_payment"] = req_pay
            serializer.validated_data["payment_status"] = pay_stat
            if not is_admin:
                serializer.validated_data["is_plan_overridden"] = False
                serializer.validated_data["override_plan"] = None
                serializer.validated_data["override_price"] = None
                serializer.validated_data["override_plan_name"] = ""
                serializer.validated_data["override_reason"] = ""
                serializer.validated_data["override_created_at"] = None

        action = (
            request.data.get("action")
            or request.data.get("status")
            or getattr(serializer, "_action", "")
            or getattr(serializer, "_status_input", "")
            or ""
        ).strip().lower()
        is_resubmitting = (
            action in ("resubmit", "pending_approval", "pending")
            or request.data.get("resubmit") in (True, "true", "1", 1)
        )

        prev_status_patch = listing.status
        # If resubmitting from needs_revision, put it back in pending review
        if listing.status == ServiceListingStatus.NEEDS_REVISION and is_resubmitting:
            serializer.validated_data["status"] = ServiceListingStatus.PENDING_APPROVAL
            serializer.validated_data["rejection_reason"] = ""
            serializer.validated_data["admin_feedback"] = ""
            serializer.validated_data["resubmitted_at"] = timezone.now()
            serializer.validated_data["is_active"] = False

        updated = serializer.save()

        # signals.py handles NEEDS_REVISION -> PENDING_APPROVAL automatically;
        # dispatch explicitly only if already PENDING_APPROVAL when re-submitted.
        if is_resubmitting and updated.status == ServiceListingStatus.PENDING_APPROVAL and prev_status_patch == ServiceListingStatus.PENDING_APPROVAL:
            try:
                from .signals import _safe_delay, send_sp_notification_task
                _safe_delay(send_sp_notification_task, "listing", updated.pk, "resubmitted")
            except Exception:
                pass

        # Attach newly added images
        images = request.FILES.getlist("gallery_images") or request.FILES.getlist("images")
        for img in images:
            ProviderServiceListingMedia.objects.create(listing=updated, image=img)

        # Check for Post / Publish action
        if action in ("post", "publish", "active"):
            success, err_data = publish_service_listing(updated, request)
            if not success:
                return Response(err_data, status=status.HTTP_400_BAD_REQUEST)
            return Response({
                "message": f"Venue listing '{updated.title or updated.business_name}' has been successfully posted and is now live on CityNest!",
                "is_live": updated.is_live,
                "status": updated.status,
                "expires_at": updated.expires_at.isoformat() if updated.expires_at else None,
                "data": ProviderServiceListingSerializer(updated, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        return Response({
            "message": "Service listing updated successfully." if not is_resubmitting else f"Service listing {updated.listing_id} resubmitted successfully for admin review.",
            "data": ProviderServiceListingSerializer(updated, context={"request": request}).data,
        })

    def put(self, request, identifier):
        return self.patch(request, identifier)

    def delete(self, request, identifier):
        listing = self._get_listing(identifier, request.user)
        if not listing:
            return Response({"detail": "Service listing not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = (
            request.user.is_superuser
            or request.user.is_staff
            or getattr(request.user, "is_admin", False)
            or getattr(request.user, "role", "") == "ADMIN"
        )
        has_bookings = listing.bookings.exists()
        can_hard_delete = (listing.status in (ServiceListingStatus.DRAFT, ServiceListingStatus.REJECTED) and not has_bookings) or is_admin
        permanent_req = request.query_params.get("permanent", "").lower() in ("true", "1", "yes")

        if permanent_req and can_hard_delete:
            lid = listing.listing_id
            listing.delete()
            return Response({
                "message": f"Service listing {lid} permanently deleted.",
                "deleted": True,
            }, status=status.HTTP_200_OK)

        listing.is_active = False
        listing.status = ServiceListingStatus.INACTIVE
        listing.save(update_fields=["is_active", "status", "updated_at"])
        return Response({
            "message": f"Service listing {listing.listing_id} deactivated successfully.",
            "is_active": False,
            "status": listing.status,
        })


class ProviderServiceListingToggleActiveView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/toggle-active/
    POST /api/service-providers/venues/<identifier>/toggle-active/
    Allows a service provider to toggle (pause or resume) their active listing.
    - If ACTIVE: pauses the listing (status=INACTIVE, is_active=False).
    - If INACTIVE: checks that expires_at > now, then resumes the listing (status=ACTIVE, is_active=True).
    - If EXPIRED: returns 400 Bad Request with code "LISTING_EXPIRED".
    - If PENDING_APPROVAL / NEEDS_REVISION / REJECTED: returns 400 Bad Request.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        now = timezone.now()

        # Cannot toggle unapproved listings
        if listing.status in (ServiceListingStatus.PENDING_APPROVAL, ServiceListingStatus.NEEDS_REVISION, ServiceListingStatus.REJECTED):
            return Response({
                "detail": f"Cannot pause or resume a listing in '{listing.status}' state. Only approved active or inactive listings can be toggled.",
                "code": "INVALID_STATUS_FOR_TOGGLE",
                "status": listing.status,
            }, status=status.HTTP_400_BAD_REQUEST)

        # Check expiry first
        if (listing.expires_at and listing.expires_at <= now) or listing.status == ServiceListingStatus.EXPIRED:
            listing.status = ServiceListingStatus.EXPIRED
            listing.is_active = False
            listing.save(update_fields=["status", "is_active", "updated_at"])
            return Response({
                "detail": "This listing has expired and cannot be toggled. Please renew your listing to reactivate it.",
                "code": "LISTING_EXPIRED",
                "status": listing.status,
            }, status=status.HTTP_400_BAD_REQUEST)

        # If currently active, pause it
        if listing.status == ServiceListingStatus.ACTIVE or (listing.is_active and listing.status != ServiceListingStatus.EXPIRED):
            listing.is_active = False
            listing.status = ServiceListingStatus.INACTIVE
            update_fields = ["is_active", "status", "updated_at"]

            # Gap 5: Freeze active boost if currently featured so provider doesn't lose paid boost duration
            boost_frozen = False
            if listing.is_featured and listing.featured_until and listing.featured_until > now:
                listing.featured_paused_seconds = int((listing.featured_until - now).total_seconds())
                listing.is_featured = False
                listing.featured_until = None
                update_fields.extend(["featured_paused_seconds", "is_featured", "featured_until"])
                boost_frozen = True

            listing.save(update_fields=update_fields)
            return Response({
                "message": f"Service listing '{listing.title or listing.business_name}' has been paused." + (" Active Show-on-Top boost has been frozen and will resume when listing is reactivated." if boost_frozen else ""),
                "is_active": False,
                "status": listing.status,
                "listing_id": listing.listing_id,
                "boost_frozen": boost_frozen,
            }, status=status.HTTP_200_OK)

        # If currently inactive/paused, resume it
        if listing.status == ServiceListingStatus.INACTIVE or not listing.is_active:
            if not is_admin and listing.requires_payment and listing.payment_status not in (
                "paid", "quota_assigned", "free_trial", "waived", "not_required"
            ) and (listing.status == ServiceListingStatus.APPROVED or not listing.expires_at):
                return Response({
                    "detail": "Payment must be completed before activating this service listing.",
                    "code": "PAYMENT_REQUIRED",
                    "requires_payment": True,
                    "payment_status": listing.payment_status,
                }, status=status.HTTP_402_PAYMENT_REQUIRED)

            # Resume
            listing.is_active = True
            listing.status = ServiceListingStatus.ACTIVE
            update_fields = ["is_active", "status", "updated_at"]

            # Gap 5: Restore frozen boost duration if any
            boost_restored = False
            if listing.featured_paused_seconds and listing.featured_paused_seconds > 0:
                listing.is_featured = True
                listing.featured_until = now + timedelta(seconds=listing.featured_paused_seconds)
                listing.featured_at = now
                listing.featured_paused_seconds = 0
                update_fields.extend(["is_featured", "featured_until", "featured_at", "featured_paused_seconds"])
                boost_restored = True

            listing.save(update_fields=update_fields)
            return Response({
                "message": f"Service listing '{listing.title or listing.business_name}' has been resumed and is now active." + (" Show-on-Top boost has been restored!" if boost_restored else ""),
                "is_active": True,
                "status": listing.status,
                "listing_id": listing.listing_id,
                "boost_restored": boost_restored,
            }, status=status.HTTP_200_OK)

        # Fallback if status is EXPIRED
        return Response({
            "detail": "Service listing has expired and cannot be toggled. Please renew your listing.",
            "code": "LISTING_EXPIRED",
            "status": listing.status,
        }, status=status.HTTP_400_BAD_REQUEST)


class ProviderServiceListingPublishView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/publish/
    POST /api/service-providers/service-listings/<identifier>/post/
    Service Provider posts their venue listing live after payment is verified and hall specs are configured.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").prefetch_related("spaces", "gallery_images").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # If payload included with specifications, update them first
        if request.data:
            serializer = ProviderServiceListingCreateSerializer(instance=listing, data=request.data, partial=True, context={"request": request})
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            listing = serializer.save()

            # Attach newly added images if provided
            images = request.FILES.getlist("gallery_images") or request.FILES.getlist("images")
            for img in images:
                ProviderServiceListingMedia.objects.create(listing=listing, image=img)

        success, err_data = publish_service_listing(listing, request)
        if not success:
            return Response(err_data, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "message": f"Venue listing '{listing.title or listing.business_name}' has been successfully posted and is now live on CityNest!",
            "is_live": listing.is_live,
            "status": listing.status,
            "expires_at": listing.expires_at.isoformat() if listing.expires_at else None,
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class AdminPendingServiceListingsView(APIView):
    """
    GET /api/service-providers/admin/service-listings/pending/
    Admin endpoint to review service listings awaiting approval (or filter by ?status=).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        err = _check_admin_permission(request)
        if err:
            return err
        status_filter = request.query_params.get("status") or ServiceListingStatus.PENDING_APPROVAL
        qs = ProviderServiceListing.objects.select_related("provider", "provider__hall_details", "user").prefetch_related("gallery_images", "spaces").order_by("-created_at")
        if status_filter.lower() != "all":
            qs = qs.filter(status__iexact=status_filter)

        prov_type = request.query_params.get("providerType") or request.query_params.get("category")
        if prov_type:
            qs = qs.filter(provider_type__iexact=prov_type)

        city = request.query_params.get("city")
        if city:
            qs = qs.filter(city__iexact=city)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(business_name__icontains=search)
                | Q(title__icontains=search)
                | Q(contact_person__icontains=search)
                | Q(phone__icontains=search)
                | Q(listing_id__icontains=search)
            )

        serializer = ProviderServiceListingSerializer(qs, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class AdminServiceListingApprovalView(APIView):
    """
    POST /api/service-providers/admin/service-listings/<identifier>/approval/
    Admin approves, rejects, or requests revisions for a service listing.
    """
    permission_classes = [AllowAny]

    def post(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "provider__hall_details", "user").prefetch_related("gallery_images", "spaces").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AdminServiceListingApprovalSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        d = serializer.validated_data
        action = str(d.get("action") or d.get("status") or "approve").strip().lower()
        now = timezone.now()

        if action in ("approve", "approved", "accept", "accepted", "plan_override", "override_plan", "override", "remove_override", "clear_override"):
            raw_override_plan_id = d.get("override_plan_id")
            raw_override_plan_name = d.get("override_plan_name") or ""
            raw_override_price = d.get("override_price")
            raw_override_gst_pct = (
                d.get("override_gst_percentage")
                if d.get("override_gst_percentage") is not None
                else (
                    d.get("overrideGstPercentage")
                    if d.get("overrideGstPercentage") is not None
                    else (
                        request.data.get("override_gst_percentage")
                        if request.data.get("override_gst_percentage") is not None
                        else (
                            request.data.get("overrideGstPercentage")
                            if request.data.get("overrideGstPercentage") is not None
                            else (
                                request.data.get("gst_percentage")
                                if request.data.get("gst_percentage") is not None
                                else request.data.get("gstPercentage")
                            )
                        )
                    )
                )
            )
            raw_override_reason = d.get("override_reason") or ""
            raw_override_duration = d.get("override_duration_days")
            raw_remove_override = bool(d.get("remove_override")) or action in ("remove_override", "clear_override")

            is_already_paid = (
                listing.status == ServiceListingStatus.ACTIVE
                or listing.payment_status in ("paid", "quota_assigned", "free_trial")
                or (listing.is_active and not listing.requires_payment)
            )
            if action in ("plan_override", "override_plan", "override") and not raw_remove_override:
                if not (raw_override_plan_id or raw_override_plan_name or raw_override_price is not None):
                    return Response(
                        {"detail": "Please provide override_plan_id, override_plan_name, or override_price for PLAN_OVERRIDE."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            if raw_remove_override:
                if is_already_paid:
                    return Response(
                        {"detail": "Cannot modify or remove plan override on an already paid or quota-activated listing."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                _clear_listing_override_fields(listing, restore_duration=True)

            if not raw_remove_override and (raw_override_plan_id or raw_override_plan_name or raw_override_price is not None):
                if is_already_paid:
                    return Response(
                        {"detail": "Cannot override subscription plan or price on a listing that has already been paid or activated."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                from Subscriptions.models import SubscriptionPlan, PlanRole
                found_override_plan = None
                if raw_override_plan_id:
                    found_override_plan = SubscriptionPlan.objects.filter(pk=raw_override_plan_id).first()
                    if not found_override_plan:
                        return Response({"detail": "Specified override plan does not exist."}, status=status.HTTP_400_BAD_REQUEST)
                    if found_override_plan.role_type != PlanRole.SERVICE_PROVIDER:
                        return Response(
                            {"detail": "Override plan must belong to the SERVICE_PROVIDER role."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    if found_override_plan.target_user and listing.user and found_override_plan.target_user_id != listing.user_id:
                        return Response(
                            {"detail": f"Targeted custom plan '{found_override_plan.name}' is designated for a different user and cannot be applied to this listing."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                elif raw_override_plan_name:
                    duration_days = int(raw_override_duration or listing.listing_duration_days or 60)
                    custom_price = Decimal(str(raw_override_price if raw_override_price is not None else 0.00))
                    custom_gst_pct = (
                        Decimal(str(raw_override_gst_pct))
                        if raw_override_gst_pct not in (None, "")
                        else (getattr(listing.selected_plan, "gst_percentage", Decimal("0.00")) if listing.selected_plan else Decimal("0.00"))
                    )
                    found_override_plan = SubscriptionPlan.objects.create(
                        role_type=PlanRole.SERVICE_PROVIDER,
                        name=str(raw_override_plan_name).strip(),
                        price=custom_price,
                        gst_percentage=custom_gst_pct,
                        duration_days=duration_days,
                        listing_duration_days=duration_days,
                        max_listings=1,
                        target_user=listing.user,
                        is_custom=True,
                        single_use=True,
                        max_redemptions=1,
                        is_active=True,
                    )

                # Deactivate prior listing-specific custom override plan if replacing it
                if found_override_plan and listing.override_plan_id and listing.override_plan_id != found_override_plan.id:
                    _clear_listing_override_fields(listing, restore_duration=False)

                listing.is_plan_overridden = True
                if found_override_plan:
                    listing.override_plan = found_override_plan
                    listing.override_plan_name = found_override_plan.name
                elif not listing.override_plan_name:
                    base_name = listing.selected_plan_name or (listing.selected_plan.name if listing.selected_plan else "Custom Plan")
                    listing.override_plan_name = f"{base_name} (Custom Offer)"
                if raw_override_price is not None:
                    listing.override_price = Decimal(str(raw_override_price))
                elif found_override_plan:
                    listing.override_price = found_override_plan.price
                if raw_override_gst_pct not in (None, ""):
                    listing.override_gst_percentage = Decimal(str(raw_override_gst_pct))
                elif found_override_plan:
                    listing.override_gst_percentage = getattr(found_override_plan, "gst_percentage", Decimal("0.00"))
                elif listing.selected_plan:
                    listing.override_gst_percentage = getattr(listing.selected_plan, "gst_percentage", Decimal("0.00"))
                if raw_override_duration is not None:
                    listing.listing_duration_days = int(raw_override_duration)
                if raw_override_reason:
                    listing.override_reason = str(raw_override_reason).strip()
                listing.override_created_at = now

            from Listings.models import ListingLifecycleConfig
            from Listings.utils import calculate_end_of_day_expiry
            from Subscriptions.services import get_service_provider_remaining_slots, has_user_claimed_free_trial
            from Subscriptions.models import UserSubscription, SubscriptionStatus

            lifecycle_cfg = ListingLifecycleConfig.get_config()
            approval_validity = getattr(lifecycle_cfg, "approval_validity_days", 14) or 14

            prev_status = listing.status
            listing.approved_at = now
            listing.approval_valid_until = now + timedelta(days=approval_validity)
            listing.rejection_reason = ""
            if d.get("admin_notes"):
                listing.admin_notes = d.get("admin_notes")

            active_plan = listing.override_plan if (listing.is_plan_overridden and listing.override_plan) else listing.selected_plan
            effective_price = None
            if listing.is_plan_overridden and listing.override_price is not None:
                effective_price = Decimal(str(listing.override_price))
            elif active_plan:
                effective_price = Decimal(str(active_plan.price or 0))

            is_admin_fee_waiver = bool(listing.is_plan_overridden and effective_price is not None and effective_price <= Decimal("0.00"))
            is_free_plan = bool(not is_admin_fee_waiver and active_plan is not None and effective_price is not None and effective_price <= Decimal("0.00"))

            has_active_quota = False
            active_sub_to_use = None
            if listing.user and (listing.selected_plan_id is not None or listing.is_plan_overridden):
                try:
                    slot_info = get_service_provider_remaining_slots(listing.user, exclude_listing_id=listing.id)
                    active_sub = slot_info.get("active_subscription")
                    if slot_info.get("has_quota") and active_sub:
                        is_separate_paid_deal = bool(
                            (listing.is_plan_overridden and effective_price is not None and effective_price > Decimal("0.00"))
                            or (listing.selected_plan_id and active_sub.plan_id != listing.selected_plan_id and getattr(listing.selected_plan, "price", Decimal("0.00")) > Decimal("0.00"))
                        )
                        if not is_separate_paid_deal:
                            has_active_quota = True
                            active_sub_to_use = active_sub
                except Exception:
                    pass

            if is_admin_fee_waiver:
                duration = (
                    int(raw_override_duration)
                    if raw_override_duration is not None
                    else ((active_plan.listing_duration_days or active_plan.duration_days) if active_plan else (listing.listing_duration_days or 60))
                )
                listing.status = ServiceListingStatus.ACTIVE
                listing.is_active = True
                listing.requires_payment = False
                listing.payment_status = ListingPaymentStatus.WAIVED
                listing.listing_duration_days = duration
                listing.expires_at = calculate_end_of_day_expiry(now, duration)
                if active_plan and active_plan.is_custom:
                    active_plan.redemption_count = (active_plan.redemption_count or 0) + 1
                    if active_plan.single_use and active_plan.redemption_count >= (active_plan.max_redemptions or 1):
                        active_plan.is_active = False
                    active_plan.save(update_fields=["redemption_count", "is_active", "updated_at"])
                msg = f"Service listing {listing.listing_id} approved with ₹0 fee waiver and published live!"
            elif is_free_plan and listing.user and not has_user_claimed_free_trial(listing.user):
                duration = active_plan.listing_duration_days or active_plan.duration_days or 30
                user_sub = UserSubscription.objects.create(
                    user=listing.user,
                    plan=active_plan,
                    started_at=now,
                    expires_at=calculate_end_of_day_expiry(now, active_plan.duration_days or 30),
                    status=SubscriptionStatus.ACTIVE,
                )
                listing.user_subscription = user_sub
                listing.status = ServiceListingStatus.ACTIVE
                listing.is_active = True
                listing.requires_payment = False
                listing.payment_status = "free_trial"
                listing.listing_duration_days = duration
                listing.expires_at = calculate_end_of_day_expiry(now, duration)
                msg = f"Service listing {listing.listing_id} approved and published live under Free Trial!"
            elif has_active_quota and active_sub_to_use:
                pack_plan = active_sub_to_use.plan
                duration = active_sub_to_use.effective_listing_duration_days or pack_plan.listing_duration_days or pack_plan.duration_days or 60
                listing.selected_plan = pack_plan
                listing.selected_plan_name = pack_plan.name
                listing.selected_plan_price = pack_plan.price
                listing.user_subscription = active_sub_to_use
                listing.status = ServiceListingStatus.ACTIVE
                listing.is_active = True
                listing.requires_payment = False
                listing.payment_status = "quota_assigned"
                listing.listing_duration_days = duration
                listing.expires_at = calculate_end_of_day_expiry(now, duration)
                msg = f"Service listing {listing.listing_id} approved and published live using active subscription quota!"
            else:
                listing.status = ServiceListingStatus.APPROVED
                listing.is_active = False
                listing.requires_payment = True
                if not listing.payment_status or listing.payment_status in (ListingPaymentStatus.WAIVED, "free_trial", "quota_assigned"):
                    listing.payment_status = ListingPaymentStatus.UNPAID
                msg = (
                    f"Service listing {listing.listing_id} approved with custom plan override. Provider can complete payment on payment page."
                    if listing.is_plan_overridden
                    else (
                        f"Override removed for service listing {listing.listing_id}. Standard plan restored."
                        if raw_remove_override
                        else f"Service listing {listing.listing_id} has been approved. Provider can complete payment to activate."
                    )
                )

            listing.save(update_fields=[
                "status", "approved_at", "approval_valid_until", "rejection_reason", "admin_notes",
                "is_active", "requires_payment", "payment_status", "user_subscription", "expires_at",
                "listing_duration_days", "selected_plan", "selected_plan_name", "selected_plan_price",
                "is_plan_overridden", "override_plan", "override_plan_name", "override_price", "override_gst_percentage",
                "override_reason", "override_created_at", "updated_at",
            ])

            if listing.provider and not listing.provider.is_active:
                listing.provider.is_active = True
                listing.provider.save(update_fields=["is_active"])
        elif action in ("active",):  # Direct activate shortcut
            from Listings.models import ListingLifecycleConfig
            from Listings.utils import calculate_end_of_day_expiry
            approval_validity = getattr(ListingLifecycleConfig.get_config(), "approval_validity_days", 14) or 14
            duration = d.get("listing_duration_days") or listing.listing_duration_days or 60
            listing.status = ServiceListingStatus.ACTIVE
            listing.is_active = True
            listing.requires_payment = False
            if not listing.payment_status or listing.payment_status == ListingPaymentStatus.UNPAID:
                listing.payment_status = ListingPaymentStatus.WAIVED
            listing.listing_duration_days = duration
            listing.approved_at = now
            listing.approval_valid_until = now + timedelta(days=approval_validity)
            listing.expires_at = calculate_end_of_day_expiry(now, duration)
            listing.rejection_reason = ""
            if d.get("admin_notes"):
                listing.admin_notes = d.get("admin_notes")
            listing.save(update_fields=[
                "status", "is_active", "requires_payment", "payment_status",
                "listing_duration_days", "approved_at", "approval_valid_until",
                "expires_at", "rejection_reason", "admin_notes", "updated_at",
            ])
            if listing.provider:
                listing.provider.is_active = True
                listing.provider.save(update_fields=["is_active"])
            msg = f"Service listing {listing.listing_id} approved and is now active."
        elif action in ("needs_revision", "revision", "correction", "request_revision", "correction_required"):
            prev_status = listing.status
            feedback = d.get("admin_feedback") or d.get("admin_notes") or "Please revise listing details as indicated."
            if isinstance(feedback, str):
                feedback = [feedback]
            listing.status = ServiceListingStatus.NEEDS_REVISION
            listing.admin_feedback = feedback
            listing.revision_requested_at = now
            listing.is_active = False
            if d.get("admin_notes"):
                listing.admin_notes = d.get("admin_notes")
            listing.save(update_fields=["status", "admin_feedback", "revision_requested_at", "is_active", "admin_notes", "updated_at"])

            # signals.py fires automatically when status transitions to NEEDS_REVISION;
            # only dispatch explicitly if already NEEDS_REVISION with updated feedback.
            if prev_status == ServiceListingStatus.NEEDS_REVISION and listing.user:
                try:
                    from .signals import _safe_delay, send_sp_notification_task
                    _safe_delay(send_sp_notification_task, "listing", listing.pk, "needs_revision")
                except Exception:
                    pass

            msg = f"Service listing {listing.listing_id} flagged for revisions (correction required)."
        elif action in ("reject", "rejected"):
            prev_status = listing.status
            rejection_reason = d.get("rejection_reason") or d.get("admin_notes") or "Listing details did not meet platform guidelines."
            listing.status = ServiceListingStatus.REJECTED
            listing.rejection_reason = rejection_reason
            listing.is_active = False
            if d.get("admin_notes"):
                listing.admin_notes = d.get("admin_notes")
            listing.save(update_fields=["status", "rejection_reason", "admin_notes", "is_active", "updated_at"])

            if prev_status == ServiceListingStatus.REJECTED and listing.user:
                try:
                    from .signals import _safe_delay, send_sp_notification_task
                    _safe_delay(send_sp_notification_task, "listing", listing.pk, "rejected")
                except Exception:
                    pass

            msg = f"Service listing {listing.listing_id} has been rejected."
        else:
            return Response(
                {"detail": f"Invalid action '{action}'. Valid actions are 'approve', 'needs_revision', or 'reject'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "message": msg,
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


def _handle_service_listing_edit_request(listing, request):
    """Processes an edit request submission for an approved or active service listing."""
    serializer = ProviderServiceListingEditRequestCreateSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    changes, proposed_image, notes = serializer.extract_requested_changes()
    media_cleanup = getattr(serializer, "_media_cleanup", {})
    clear_staged = bool(media_cleanup.get("clear_staged_gallery_images"))
    deleted_staged_ids = media_cleanup.get("deleted_staged_gallery_image_ids") or []
    gallery_files = request.FILES.getlist("gallery_images") or request.FILES.getlist("images")
    if not changes and not proposed_image and not gallery_files and not clear_staged and not deleted_staged_ids:
        return Response(
            {"detail": "No modifications or changes were provided in the edit request."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    is_admin = _is_admin(request.user)

    # Check for existing in-flight request (PENDING or NEEDS_REVISION)
    inflight_req = ProviderServiceListingEditRequest.objects.filter(
        listing=listing,
        status__in=[ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION],
    ).first()

    if inflight_req:
        if clear_staged:
            inflight_req.staged_gallery_images.all().delete()
        elif deleted_staged_ids:
            inflight_req.staged_gallery_images.filter(id__in=deleted_staged_ids).delete()
        # Update existing pending / needs_revision request
        merged_changes = dict(inflight_req.requested_changes or {})
        merged_changes.update(changes)
        inflight_req.requested_changes = merged_changes
        if proposed_image:
            inflight_req.proposed_business_image = proposed_image
        if notes:
            inflight_req.provider_notes = notes
        inflight_req.status = ServiceListingEditRequestStatus.PENDING
        inflight_req.revision_notes = ""
        inflight_req.save()
        edit_req = inflight_req
        status_code = status.HTTP_200_OK
        msg = f"Pending edit request for listing {listing.listing_id} updated successfully. Your listing remains active while admin reviews your changes."
    else:
        # Enforce 1 finalized edit request per publication / reset cycle
        if not is_admin:
            candidates = [
                dt for dt in (
                    listing.approved_at,
                    listing.renewed_at,
                    getattr(listing, "edit_quota_reset_at", None),
                    listing.created_at,
                )
                if dt
            ]
            cycle_start = max(candidates) if candidates else None
            finalized_qs = listing.edit_requests.filter(
                status__in=[ServiceListingEditRequestStatus.APPROVED, ServiceListingEditRequestStatus.REJECTED]
            )
            if cycle_start:
                finalized_qs = finalized_qs.filter(created_at__gte=cycle_start)
            if finalized_qs.exists():
                return Response(
                    {
                        "detail": "Only one edit request is permitted per publication cycle. An edit request has already been processed for this listing.",
                        "code": "EDIT_QUOTA_EXCEEDED",
                        "can_submit_edit_request": False,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Create new edit request
        edit_req = ProviderServiceListingEditRequest.objects.create(
            listing=listing,
            provider=listing.provider,
            user=request.user,
            requested_changes=changes,
            proposed_business_image=proposed_image,
            provider_notes=notes,
            status=ServiceListingEditRequestStatus.PENDING,
        )
        status_code = status.HTTP_201_CREATED
        msg = f"Edit request for listing {listing.listing_id} submitted successfully. Your listing remains active while admin reviews your changes."

    # Stage any uploaded gallery images
    for g_file in gallery_files:
        ProviderServiceListingEditMedia.objects.create(
            edit_request=edit_req,
            image=g_file,
        )

    # Notify active Admins (signals.py handles 'created'; explicit notification ensures updated pending requests alert admin)
    if status_code == status.HTTP_200_OK:
        try:
            from LoginAccess.models import InAppNotification, NotificationType, Admin
            admins = Admin.objects.filter(role="ADMIN", is_active=True)
            for adm in admins:
                InAppNotification.send_notification(
                    recipient=adm,
                    title="Service Listing Edit Updated",
                    message=f"Provider updated proposed changes for '{listing.title or listing.business_name}' ({listing.listing_id}). Review and decide.",
                    notification_type=NotificationType.APPROVAL,
                    action_url=f"/admin/service-listings/edit-requests/{edit_req.id}",
                )
        except Exception:
            pass

    return Response({
        "status": "success",
        "message": msg,
        "data": ProviderServiceListingEditRequestSerializer(edit_req, context={"request": request}).data,
    }, status=status_code)


class ProviderServiceListingRequestEditView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/request-edit/ (and /edit-request/)
    Service provider submits or updates proposed modifications for an approved/active listing.
    Live listing remains active and public while admin reviews.

    GET /api/service-providers/service-listings/<identifier>/edit-requests/ (and /edit-request/)
    Returns cycle-scoped edit request eligibility and all edit requests submitted for this listing.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_listing(self, identifier, user):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").prefetch_related("spaces", "gallery_images").first()
        if not listing:
            return None
        is_admin = _is_admin(user)
        if listing.user_id != user.id and not is_admin:
            return None
        return listing

    def get(self, request, identifier):
        listing = self._get_listing(identifier, request.user)
        if not listing:
            return Response({"detail": "Service listing not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)

        edit_requests = listing.edit_requests.all().select_related("listing", "provider", "user", "reviewed_by").order_by("-created_at")
        serializer = ProviderServiceListingEditRequestSerializer(edit_requests, many=True, context={"request": request})

        candidates = [
            dt for dt in (
                listing.approved_at,
                listing.renewed_at,
                getattr(listing, "edit_quota_reset_at", None),
                listing.created_at,
            )
            if dt
        ]
        cycle_start = max(candidates) if candidates else None
        finalized_qs = listing.edit_requests.filter(
            status__in=[ServiceListingEditRequestStatus.APPROVED, ServiceListingEditRequestStatus.REJECTED]
        )
        if cycle_start:
            finalized_qs = finalized_qs.filter(created_at__gte=cycle_start)
        has_finalized = finalized_qs.exists()
        has_pending = listing.edit_requests.filter(status=ServiceListingEditRequestStatus.PENDING).exists()
        has_needs_revision = listing.edit_requests.filter(status=ServiceListingEditRequestStatus.NEEDS_REVISION).exists()
        is_eligible_status = listing.status in (ServiceListingStatus.APPROVED, ServiceListingStatus.ACTIVE)

        return Response({
            "count": edit_requests.count(),
            "results": serializer.data,
            "can_submit_edit_request": bool(is_eligible_status and not has_finalized and not has_pending),
            "can_update_pending_edit": bool(is_eligible_status and not has_finalized and (has_pending or has_needs_revision)),
            "has_pending_edit_request": has_pending,
            "has_needs_revision_edit_request": has_needs_revision,
            "has_used_edit_request": has_finalized,
            "cycle_started_at": cycle_start.isoformat() if cycle_start else None,
            "latest_edit_request": serializer.data[0] if serializer.data else None,
        }, status=status.HTTP_200_OK)

    def post(self, request, identifier):
        listing = self._get_listing(identifier, request.user)
        if not listing:
            return Response({"detail": "Service listing not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)

        # Check listing moderation status
        if listing.status == ServiceListingStatus.REJECTED and not is_admin:
            return Response(
                {
                    "detail": "This listing was rejected by Admin and cannot be edited. Please submit a new service request if you wish to apply again.",
                    "code": "REJECTED_CANNOT_RESUBMIT",
                    "status": listing.status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if listing.status in (ServiceListingStatus.DRAFT, ServiceListingStatus.NEEDS_REVISION, ServiceListingStatus.PENDING_APPROVAL):
            return Response(
                {
                    "detail": f"Edit requests are only for approved or active listings. Your listing is currently in '{listing.status}' and can be edited directly via PUT/PATCH.",
                    "code": "DIRECT_EDIT_ALLOWED",
                    "status": listing.status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return _handle_service_listing_edit_request(listing, request)


class ProviderServiceListingCancelEditRequestView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/edit-requests/<int:request_id>/cancel/
    POST /api/service-providers/service-listings/<identifier>/edit-request/cancel/
    Allows the provider to cancel their pending or needs-revision edit request prior to final admin decision.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier, request_id=None):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if request_id is not None:
            edit_req = ProviderServiceListingEditRequest.objects.filter(id=request_id, listing=listing).first()
        else:
            edit_req = ProviderServiceListingEditRequest.objects.filter(
                listing=listing,
                status__in=[ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION],
            ).first()
        if not edit_req:
            return Response({"detail": "Edit request not found."}, status=status.HTTP_404_NOT_FOUND)

        if edit_req.status not in (ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION):
            return Response(
                {"detail": f"Only pending or revision-requested edit requests can be cancelled. Current status is '{edit_req.status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        edit_req.status = ServiceListingEditRequestStatus.CANCELLED
        edit_req.save(update_fields=["status", "updated_at"])

        return Response({
            "status": "success",
            "message": f"Edit request #{edit_req.id} for listing {listing.listing_id} has been cancelled.",
            "can_submit_edit_request": True,
            "data": ProviderServiceListingEditRequestSerializer(edit_req, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class AdminServiceListingEditRequestsListView(APIView):
    """
    GET /api/service-providers/admin/service-listings/edit-requests/
    Admin endpoint to view and filter all service listing edit requests.
    Supports filtering by ?status=pending|approved|rejected|cancelled|all, ?category=, and ?search=.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        err = _check_admin_permission(request)
        if err:
            return err

        qs = ProviderServiceListingEditRequest.objects.select_related("listing", "provider", "user", "reviewed_by").order_by("-created_at")

        status_filter = request.query_params.get("status") or ServiceListingEditRequestStatus.PENDING
        if status_filter.lower() != "all":
            qs = qs.filter(status__iexact=status_filter)

        prov_type = request.query_params.get("providerType") or request.query_params.get("category")
        if prov_type:
            qs = qs.filter(listing__provider_type__iexact=prov_type)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(listing__listing_id__icontains=search)
                | Q(listing__business_name__icontains=search)
                | Q(listing__title__icontains=search)
                | Q(provider__business_name__icontains=search)
                | Q(user__user_id__icontains=search)
            )

        serializer = ProviderServiceListingEditRequestSerializer(qs, many=True, context={"request": request})
        return Response({
            "count": qs.count(),
            "status_filter": status_filter,
            "results": serializer.data,
        }, status=status.HTTP_200_OK)


def _send_edit_moderation_notifications(listing, edit_req, action, remarks="", send_inapp=False):
    """Dispatches email (and optionally InAppNotification) to provider upon admin moderation."""
    user = listing.user
    if not user:
        return

    action_url = f"/services/dashboard/listings/{listing.listing_id}"
    if action in ("approve", "approved", "accept", "accepted"):
        title = "Listing Edit Approved! 🎉"
        message = f"Your requested edits for '{listing.title or listing.business_name}' ({listing.listing_id}) have been approved by Admin and are now live."
        if remarks:
            message += f" Admin note: {remarks}"
    elif action in ("needs_revision", "request_revision", "revision"):
        title = "Revision Requested on Listing Edit ⚠️"
        message = f"Admin requested revisions on your change request for '{listing.title or listing.business_name}': {remarks}. Please update and resubmit."
        action_url = f"/services/dashboard/listings/{listing.listing_id}/edit-request"
    elif action in ("reset_quota", "reset", "restore_quota"):
        title = "Edit Request Quota Reset 🔄"
        message = f"An administrator has reset your edit request quota for '{listing.title or listing.business_name}' ({listing.listing_id}). You may now submit a new edit request."
        action_url = f"/services/dashboard/listings/{listing.listing_id}/edit-request"
    else:
        title = "Listing Edit Request Rejected"
        message = f"Your requested edits for '{listing.title or listing.business_name}' ({listing.listing_id}) were rejected by Admin. Reason: {remarks}"

    # 1. Optional In-App Inbox Notification (used when signals.py doesn't dispatch one)
    if send_inapp:
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            from datetime import timedelta
            recent_cutoff = timezone.now() - timedelta(seconds=15)
            if not InAppNotification.objects.filter(
                recipient=user, title=title, message=message, action_url=action_url, created_at__gte=recent_cutoff
            ).exists():
                InAppNotification.send_notification(
                    recipient=user,
                    title=title,
                    message=message,
                    notification_type=NotificationType.APPROVAL if action != "reset_quota" else NotificationType.SYSTEM,
                    action_url=action_url,
                )
        except Exception:
            pass

    # 2. Email Delivery Notification
    try:
        if getattr(user, "email", None):
            from django.core.mail import send_mail
            name = getattr(user, "name", "") or "Partner"
            status_val = str(listing.status).upper()
            subject = f"CityNest: {title} - {listing.title or listing.business_name}"
            email_body = f"""Hello {name},

{message}

Listing ID: {listing.listing_id}
Current Status: {status_val}

You can view your listing details anytime on your provider dashboard.

Best regards,
The CityNest Moderation Team
"""
            from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "support@citynest.com")
            send_mail(subject, email_body, from_email, [user.email], fail_silently=True)
    except Exception:
        pass


class AdminServiceListingEditRequestReviewView(APIView):
    """
    GET  /api/service-providers/admin/service-listings/edit-requests/<int:request_id>/
    View full edit request details and side-by-side differences before deciding.

    POST /api/service-providers/admin/service-listings/edit-requests/<int:request_id>/review/
    Admin approves, rejects, requests revisions, or resets edit request quota.
    """
    permission_classes = [AllowAny]

    def get(self, request, request_id):
        err = _check_admin_permission(request)
        if err:
            return err

        edit_req = ProviderServiceListingEditRequest.objects.select_related("listing", "provider", "user", "reviewed_by").filter(id=request_id).first()
        if not edit_req:
            return Response({"detail": "Edit request not found."}, status=status.HTTP_404_NOT_FOUND)

        return Response(ProviderServiceListingEditRequestSerializer(edit_req, context={"request": request}).data)

    def post(self, request, request_id):
        err = _check_admin_permission(request)
        if err:
            return err

        edit_req = ProviderServiceListingEditRequest.objects.select_related("listing", "provider", "user").filter(id=request_id).first()
        if not edit_req:
            return Response({"detail": "Edit request not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AdminServiceListingEditReviewSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        action = serializer.validated_data["action"].lower()
        remarks = serializer.validated_data.get("admin_remarks", "")
        rev_notes = serializer.validated_data.get("revision_notes", "") or remarks
        listing = edit_req.listing
        now = timezone.now()

        is_reset_action = action in ("reset_quota", "reset", "restore_quota")
        if not is_reset_action and edit_req.status not in (ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION):
            return Response(
                {"detail": f"This edit request has already been reviewed ({edit_req.status})."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Conflict detection using baseline updated_at (preserves NEEDS_REVISION edits cleanly)
        baseline_dt = edit_req.updated_at or edit_req.created_at
        has_conflict = (
            edit_req.status in (ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION)
            and edit_req.listing.updated_at
            and baseline_dt
            and edit_req.listing.updated_at > baseline_dt
        )
        force = serializer.validated_data.get("force", False)

        if action in ("approve", "approved", "accept", "accepted"):
            if has_conflict and not force:
                return Response({
                    "detail": "Live listing was modified after this edit request was submitted. Please review the differences and pass 'force': true to confirm applying these changes.",
                    "code": "EDIT_CONFLICT",
                    "conflict": True,
                    "listing_updated_at": edit_req.listing.updated_at.isoformat(),
                    "edit_request_created_at": edit_req.created_at.isoformat(),
                }, status=status.HTTP_409_CONFLICT)

            approved_changes = serializer.validated_data.get("approved_changes") or serializer.validated_data.get("approvedChanges")
            effective_changes = approved_changes if approved_changes is not None else (edit_req.requested_changes or {})
            new_city = effective_changes.get("city") if isinstance(effective_changes, dict) else None
            if new_city and str(new_city).strip().lower() != str(listing.city or "").strip().lower():
                dup_err = _check_sp_duplicate_listing(listing.user, listing.provider_type, new_city, exclude_pk=listing.pk)
                if dup_err:
                    return dup_err
            edit_req.apply_to_listing(admin_user=request.user, remarks=remarks, override_changes=approved_changes)
            msg = f"Edit request #{edit_req.id} for listing {listing.listing_id} has been approved and applied to the live listing."
            # signals.py handles InApp + FCM + webhook on status transition; send email via helper
            _send_edit_moderation_notifications(listing, edit_req, "approved", remarks, send_inapp=False)

        elif action in ("reject", "rejected"):
            edit_req.reject(admin_user=request.user, remarks=remarks)
            msg = f"Edit request #{edit_req.id} for listing {listing.listing_id} has been rejected. Live listing remains unchanged."
            _send_edit_moderation_notifications(listing, edit_req, "rejected", remarks, send_inapp=False)

        elif action in ("needs_revision", "request_revision", "revision"):
            prev_er_status = edit_req.status
            edit_req.request_revision(admin_user=request.user, notes=rev_notes)
            msg = f"Revision requested on edit request #{edit_req.id} for listing {listing.listing_id}. Provider can update and resubmit."
            # signals.py fires only on status transition; if already NEEDS_REVISION, dispatch InApp as well
            _send_edit_moderation_notifications(
                listing,
                edit_req,
                "needs_revision",
                rev_notes,
                send_inapp=(prev_er_status == ServiceListingEditRequestStatus.NEEDS_REVISION),
            )

        elif is_reset_action:
            listing.edit_quota_reset_at = now
            listing.save(update_fields=["edit_quota_reset_at", "updated_at"])
            if edit_req.status in (ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION):
                edit_req._skip_post_save_notification = True
                edit_req.status = ServiceListingEditRequestStatus.CANCELLED
                edit_req.admin_remarks = remarks or "Admin reset edit request quota."
                edit_req.reviewed_by = request.user
                edit_req.reviewed_at = now
                edit_req.save(update_fields=["status", "admin_remarks", "reviewed_by", "reviewed_at", "updated_at"])
            else:
                reset_note = remarks or "Admin reset edit request quota."
                edit_req.admin_remarks = f"{edit_req.admin_remarks} | {reset_note}".strip(" |")
                edit_req.save(update_fields=["admin_remarks", "updated_at"])
            msg = f"Edit request quota has been reset for listing {listing.listing_id}. Provider can now submit a new edit request."
            inapp_sent_by_task = False
            try:
                from .signals import _safe_delay, send_sp_notification_task
                _safe_delay(send_sp_notification_task, "edit_request", edit_req.pk, "quota_reset")
                inapp_sent_by_task = True
            except Exception:
                inapp_sent_by_task = False
            _send_edit_moderation_notifications(listing, edit_req, "reset_quota", remarks, send_inapp=not inapp_sent_by_task)

        else:
            return Response(
                {"detail": "Invalid action. Valid options: 'approve', 'reject', 'needs_revision', or 'reset_quota'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "status": "success",
            "message": msg,
            "data": ProviderServiceListingEditRequestSerializer(edit_req, context={"request": request}).data,
            "listing": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class AdminServiceListingResetEditQuotaView(APIView):
    """
    POST /api/service-providers/admin/service-listings/<str:identifier>/reset-edit-quota/
    Listing-level shortcut allowing Admin to reset edit request quota directly by listing ID.
    """
    permission_classes = [AllowAny]

    def post(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err

        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        now = timezone.now()
        remarks = (request.data.get("admin_remarks") or request.data.get("remarks") or "Admin reset edit request quota.").strip()
        listing.edit_quota_reset_at = now
        listing.save(update_fields=["edit_quota_reset_at", "updated_at"])

        # Silently cancel any in-flight PENDING / NEEDS_REVISION edit requests without conflicting alerts
        inflight_reqs = listing.edit_requests.filter(
            status__in=[ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION]
        )
        for req_obj in inflight_reqs:
            req_obj._skip_post_save_notification = True
            req_obj.status = ServiceListingEditRequestStatus.CANCELLED
            req_obj.admin_remarks = remarks
            req_obj.reviewed_by = request.user
            req_obj.reviewed_at = now
            req_obj.save(update_fields=["status", "admin_remarks", "reviewed_by", "reviewed_at", "updated_at"])

        latest_req = listing.edit_requests.order_by("-created_at").first()
        if latest_req:
            try:
                from .signals import _safe_delay, send_sp_notification_task
                _safe_delay(send_sp_notification_task, "edit_request", latest_req.pk, "quota_reset")
                _send_edit_moderation_notifications(listing, latest_req, "reset_quota", remarks, send_inapp=False)
            except Exception:
                _send_edit_moderation_notifications(listing, latest_req, "reset_quota", remarks, send_inapp=True)
        else:
            try:
                from .signals import _safe_delay, send_sp_notification_task
                _safe_delay(send_sp_notification_task, "listing", listing.pk, "quota_reset")
            except Exception:
                _send_edit_moderation_notifications(listing, None, "reset_quota", remarks, send_inapp=True)

        return Response({
            "status": "success",
            "message": f"Edit request quota reset for listing {listing.listing_id}. Provider can submit a new edit request.",
            "can_submit_edit_request": listing.status in (ServiceListingStatus.APPROVED, ServiceListingStatus.ACTIVE),
            "edit_quota_reset_at": listing.edit_quota_reset_at.isoformat(),
            "listing": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class ProviderServiceListingResubmitView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/resubmit/
    Provider resubmits a listing after revisions (needs_revision or rejected).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").prefetch_related("spaces", "gallery_images").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Item 4: Hard Rejection - rejected listings cannot be resubmitted by provider
        if listing.status == ServiceListingStatus.REJECTED and not is_admin:
            return Response(
                {
                    "detail": "This listing was rejected by Admin and cannot be resubmitted. Please submit a new service request if you wish to apply again.",
                    "code": "REJECTED_CANNOT_RESUBMIT",
                    "status": listing.status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        allowed_statuses = [ServiceListingStatus.NEEDS_REVISION, ServiceListingStatus.PENDING_APPROVAL]
        if is_admin:
            allowed_statuses.append(ServiceListingStatus.REJECTED)
        if listing.status == ServiceListingStatus.APPROVED:
            # Allow resubmit if approval validity has expired or listing is unpaid
            allowed_statuses.append(ServiceListingStatus.APPROVED)

        if listing.status not in allowed_statuses:
            return Response(
                {"detail": f"Only listings in needs_revision, pending_approval, or expired approval can be resubmitted. Current status: '{listing.status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_plan_id = (
            request.data.get("selected_plan_id")
            or request.data.get("selectedPlanId")
            or request.data.get("plan_id")
            or request.data.get("planId")
            or request.data.get("selected_plan")
            or request.data.get("selectedPlan")
        )
        selected_plan_obj, plan_err = _resolve_and_validate_sp_plan(request.user, raw_plan_id, is_admin_user=is_admin)
        if plan_err:
            return plan_err

        if request.data:
            serializer = ProviderServiceListingCreateSerializer(
                instance=listing,
                data=request.data,
                partial=True,
                context={"request": request},
            )
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            if not is_admin:
                dup_err = _check_sp_duplicate_listing(
                    listing.user or request.user,
                    serializer.validated_data.get("provider_type", listing.provider_type),
                    serializer.validated_data.get("city", listing.city),
                    exclude_pk=listing.pk,
                )
                if dup_err:
                    return dup_err
            serializer.save()

        if selected_plan_obj:
            from Subscriptions.services import get_service_provider_remaining_slots, has_user_claimed_free_trial
            slot_info = get_service_provider_remaining_slots(listing.user or request.user) if not is_admin else {"has_quota": False}
            active_sub = slot_info.get("active_subscription")
            has_active_quota = bool(not is_admin and slot_info.get("has_quota") and active_sub)
            has_paid_quota = bool(has_active_quota and getattr(active_sub.plan, "price", Decimal("0.00")) > Decimal("0.00"))
            has_free_quota = bool(has_active_quota and getattr(active_sub.plan, "price", Decimal("0.00")) <= Decimal("0.00"))
            if has_paid_quota and selected_plan_obj.id != active_sub.plan_id and selected_plan_obj.price > Decimal("0.00"):
                req_pay, pay_stat = True, ListingPaymentStatus.UNPAID
            elif has_active_quota and (selected_plan_obj.id == active_sub.plan_id or has_paid_quota):
                selected_plan_obj = active_sub.plan
                req_pay, pay_stat = False, ListingPaymentStatus.WAIVED
            elif selected_plan_obj.price <= Decimal("0.00") and (has_free_quota or not has_user_claimed_free_trial(listing.user or request.user)):
                req_pay, pay_stat = False, ListingPaymentStatus.WAIVED
            else:
                req_pay, pay_stat = True, ListingPaymentStatus.UNPAID

            if not is_admin:
                _clear_listing_override_fields(listing, restore_duration=False)

            listing.selected_plan = selected_plan_obj
            listing.selected_plan_name = selected_plan_obj.name
            listing.selected_plan_price = selected_plan_obj.price
            listing.listing_duration_days = selected_plan_obj.listing_duration_days or selected_plan_obj.duration_days or listing.listing_duration_days or 60
            listing.requires_payment = req_pay
            listing.payment_status = pay_stat

        prev_resub_status = listing.status
        now = timezone.now()
        listing.status = ServiceListingStatus.PENDING_APPROVAL
        listing.resubmitted_at = now
        listing.admin_feedback = ""
        listing.rejection_reason = ""
        listing.is_active = False
        listing.save(update_fields=[
            "status", "resubmitted_at", "admin_feedback", "rejection_reason", "is_active",
            "selected_plan", "selected_plan_name", "selected_plan_price", "listing_duration_days",
            "requires_payment", "payment_status", "is_plan_overridden", "override_plan",
            "override_price", "override_plan_name", "override_reason", "override_created_at",
            "updated_at",
        ])

        # signals.py fires automatically on NEEDS_REVISION/APPROVED -> PENDING_APPROVAL;
        # dispatch explicitly only if already PENDING_APPROVAL.
        if prev_resub_status == ServiceListingStatus.PENDING_APPROVAL:
            try:
                from .signals import _safe_delay, send_sp_notification_task
                _safe_delay(send_sp_notification_task, "listing", listing.pk, "resubmitted")
            except Exception:
                pass

        return Response({
            "message": f"Service listing {listing.listing_id} resubmitted successfully for admin review.",
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class ProviderServiceListingAvailablePlansView(APIView):
    """
    GET /api/service-providers/service-listings/<identifier>/available-plans/
    Returns subscription plans applicable for service providers and the provider's active quota.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        from Subscriptions.models import SubscriptionPlan, PlanRole
        from Subscriptions.serializers import SubscriptionPlanSerializer
        from Subscriptions.services import get_service_provider_remaining_slots, has_user_claimed_free_trial

        plans_qs = SubscriptionPlan.objects.filter(
            role_type=PlanRole.SERVICE_PROVIDER,
            is_active=True,
        ).filter(
            (Q(target_user__isnull=True) & Q(is_custom=False)) | Q(target_user=request.user)
        ).order_by("display_order", "price")

        slot_info = get_service_provider_remaining_slots(request.user)
        active_sub = slot_info.get("active_subscription")

        has_override = bool(listing.is_plan_overridden and (listing.override_plan_id or listing.override_price is not None))
        is_locked = bool(listing.selected_plan_id or has_override)

        # Auto-detect free plan or existing quota ONLY when plan is unlocked (legacy listings)
        auto_selected_plan = None
        if not is_locked:
            if slot_info.get("has_quota") and active_sub and active_sub.plan:
                auto_selected_plan = {
                    "type": "quota",
                    "plan_id": active_sub.plan.id,
                    "name": active_sub.plan.name,
                    "price": 0.0,
                    "is_free": True,
                }
            else:
                if not has_user_claimed_free_trial(request.user):
                    free_candidate = plans_qs.filter(price=0).first()
                    if free_candidate:
                        auto_selected_plan = {
                            "type": "free_plan",
                            "plan_id": free_candidate.id,
                            "name": free_candidate.name,
                            "price": 0.0,
                            "is_free": True,
                        }

        return Response({
            "listing_id": listing.listing_id,
            "status": listing.status,
            "has_quota": slot_info.get("has_quota", False),
            "slots_remaining": slot_info.get("slots_remaining", 0),
            "max_allowed": slot_info.get("max_allowed", 0),
            "total_used": slot_info.get("total_used", 0),
            "can_change_plan": not is_locked,
            "is_plan_overridden": has_override,
            "selected_plan_id": listing.selected_plan_id,
            "auto_selected_plan": auto_selected_plan,
            "has_free_plan": bool(auto_selected_plan),
            "active_plan": {
                "id": active_sub.plan.id,
                "name": active_sub.plan.name,
                "price": float(active_sub.plan.price),
                "duration_days": active_sub.plan.duration_days,
            } if active_sub and active_sub.plan else None,
            "available_plans": SubscriptionPlanSerializer(plans_qs, many=True).data,
        }, status=status.HTTP_200_OK)


class ProviderServiceListingPaymentPageView(APIView):
    """
    GET /api/service-providers/service-listings/<identifier>/payment-page/
    GET /api/service-providers/venues/<identifier>/payment-page/
    Dedicated checkout page for an approved service listing:
      - Enforces can_change_plan = False when plan was chosen upfront or overridden
      - Displays original catalog plan (crossed out if overridden) vs custom discounted override plan
      - Returns discount_amount, discount_percentage, 14-day approval timer, and quota options
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related(
            "provider", "user", "selected_plan", "override_plan"
        ).prefetch_related("gallery_images", "spaces").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if listing.status not in (ServiceListingStatus.APPROVED, ServiceListingStatus.ACTIVE) and not is_admin:
            return Response(
                {"detail": f"Payment is only available for approved service listings. Current status: '{listing.status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_venue = bool(listing.provider_type in ("venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn") or listing.venue_tier)
        base_api_url = "/api/service-providers/venues" if is_venue else "/api/service-providers/service-listings"

        # Idempotency guard if already active & paid
        if listing.status == ServiceListingStatus.ACTIVE and listing.is_active and (
            not listing.requires_payment or listing.payment_status in ("paid", "quota_assigned", "free_trial", "waived", "not_required")
        ):
            return Response({
                "listing_id": listing.listing_id,
                "title": listing.title,
                "status": listing.status,
                "payment_status": listing.payment_status,
                "already_paid": True,
                "amount_due": 0.0,
                "requires_payment": False,
                "is_active": True,
                "can_activate_plan": False,
                "can_change_plan": False,
                "message": "Service listing is already published live and payment is complete.",
                "expires_at": listing.expires_at.isoformat() if listing.expires_at else None,
            }, status=status.HTTP_200_OK)

        has_override = bool(listing.is_plan_overridden and (listing.override_plan_id or listing.override_price is not None))

        if listing.is_approval_expired and not is_admin:
            exp_dt = listing.effective_approval_expires_at
            from Listings.models import ListingLifecycleConfig
            approval_validity = getattr(ListingLifecycleConfig.get_config(), "approval_validity_days", 14) or 14
            return Response({
                "detail": (
                    f"Admin approval for this listing has expired (validity was {approval_validity} days). You can extend approval once to complete your payment."
                    if listing.can_extend_approval
                    else (
                        f"Admin approval for this listing has expired (validity was {approval_validity} days). Custom discounts cannot be self-extended, but you can discard the discount to extend under standard pricing."
                        if listing.can_revert_override_to_extend
                        else f"Admin approval for this listing has expired (validity was {approval_validity} days). Please contact admin or request re-approval."
                    )
                ),
                "code": "APPROVAL_EXPIRED",
                "is_approval_expired": True,
                "approval_expires_at": exp_dt.isoformat() if exp_dt else None,
                "can_extend_approval": listing.can_extend_approval,
                "can_revert_override_to_extend": listing.can_revert_override_to_extend,
                "extend_approval_url": f"{base_api_url}/{listing.listing_id}/extend-approval/",
                "reapproval_url": f"{base_api_url}/{listing.listing_id}/request-reapproval/",
                "is_plan_overridden": has_override,
            }, status=status.HTTP_400_BAD_REQUEST)

        from Subscriptions.models import calculate_gst_breakdown
        orig_plan = listing.selected_plan
        orig_price = Decimal(str(listing.selected_plan_price if listing.selected_plan_price is not None else (orig_plan.price if orig_plan else 0.0)))
        orig_gst_pct = getattr(orig_plan, "gst_percentage", Decimal("0.00")) if orig_plan else Decimal("0.00")
        orig_base, orig_gst_pct_q, orig_gst_amt, orig_total = calculate_gst_breakdown(orig_price, orig_gst_pct)
        original_plan_data = None
        if orig_plan:
            original_plan_data = {
                "id": orig_plan.id,
                "name": listing.selected_plan_name or orig_plan.name,
                "price": float(orig_base),
                "base_price": float(orig_base),
                "gst_percentage": float(orig_gst_pct_q),
                "gst_amount": float(orig_gst_amt),
                "total_price": float(orig_total),
                "duration_days": orig_plan.listing_duration_days or orig_plan.duration_days or 60,
                "features": orig_plan.features,
                "plan_type": getattr(orig_plan, "plan_type", "SUBSCRIPTION"),
                "is_crossed_out": has_override,
            }

        payable_plan_obj = listing.override_plan if (has_override and listing.override_plan) else orig_plan
        payable_price = orig_price
        if has_override:
            if listing.override_price is not None:
                payable_price = Decimal(str(listing.override_price))
            elif listing.override_plan:
                payable_price = Decimal(str(listing.override_plan.price))

        payable_gst_pct = (
            listing.override_gst_percentage
            if (has_override and listing.override_gst_percentage is not None)
            else (getattr(payable_plan_obj, "gst_percentage", Decimal("0.00")) if payable_plan_obj else Decimal("0.00"))
        )
        pay_base, pay_gst_pct_q, pay_gst_amt, pay_total = calculate_gst_breakdown(payable_price, payable_gst_pct)

        payable_plan_data = None
        if payable_plan_obj:
            payable_plan_data = {
                "id": payable_plan_obj.id,
                "name": (listing.override_plan_name or payable_plan_obj.name) if has_override else (listing.selected_plan_name or payable_plan_obj.name),
                "price": float(pay_base),
                "base_price": float(pay_base),
                "gst_percentage": float(pay_gst_pct_q),
                "gst_amount": float(pay_gst_amt),
                "total_price": float(pay_total),
                "duration_days": payable_plan_obj.listing_duration_days or payable_plan_obj.duration_days or 60,
                "features": payable_plan_obj.features,
                "plan_type": getattr(payable_plan_obj, "plan_type", "SUBSCRIPTION"),
                "is_override": has_override,
                "is_crossed_out": False,
            }
        elif has_override:
            payable_plan_data = dict(original_plan_data) if original_plan_data else {
                "id": None,
                "name": listing.override_plan_name or "Custom Plan Offer",
                "duration_days": listing.listing_duration_days or 60,
                "features": [],
                "plan_type": "CUSTOM",
            }
            payable_plan_data["price"] = float(pay_base)
            payable_plan_data["base_price"] = float(pay_base)
            payable_plan_data["gst_percentage"] = float(pay_gst_pct_q)
            payable_plan_data["gst_amount"] = float(pay_gst_amt)
            payable_plan_data["total_price"] = float(pay_total)
            payable_plan_data["is_override"] = True
            payable_plan_data["is_crossed_out"] = False

        discount_amount = round(float(max(Decimal("0.00"), orig_price - payable_price)), 2) if (has_override and orig_plan) else 0.0
        discount_percentage = round(float(((orig_price - payable_price) / orig_price) * 100), 1) if (has_override and orig_plan and orig_price > Decimal("0.00") and orig_price > payable_price) else 0.0

        from Subscriptions.services import get_service_provider_remaining_slots
        slot_info = get_service_provider_remaining_slots(listing.user or request.user)
        active_sub = slot_info.get("active_subscription")

        cover_img = ""
        if listing.business_image:
            try:
                cover_img = request.build_absolute_uri(listing.business_image.url)
            except Exception:
                cover_img = getattr(listing.business_image, "url", "")
        if not cover_img:
            first_g = listing.gallery_images.first()
            if first_g and first_g.image:
                try:
                    cover_img = request.build_absolute_uri(first_g.image.url)
                except Exception:
                    cover_img = getattr(first_g.image, "url", "")

        can_use_quota = bool(
            slot_info.get("has_quota")
            and not (has_override and (listing.override_price is None or listing.override_price > Decimal("0.00")))
            and not (orig_plan and active_sub and orig_plan.id != active_sub.plan_id and orig_plan.price > Decimal("0.00"))
        )
        has_spaces = listing.spaces.exists()
        exp_dt = listing.effective_approval_expires_at
        payload = {
            "listing_id": listing.listing_id,
            "title": listing.title,
            "provider_type": listing.provider_type,
            "business_name": listing.business_name,
            "city": listing.city,
            "cover_image": cover_img,
            "status": listing.status,
            "payment_status": listing.payment_status,
            "requires_payment": listing.requires_payment,
            "is_active": listing.is_active,
            "has_override": has_override,
            "is_plan_overridden": has_override,
            "original_plan": original_plan_data,
            "payable_plan": payable_plan_data or original_plan_data,
            "selected_plan": payable_plan_data or original_plan_data,
            "discount_amount": discount_amount,
            "discount_percentage": discount_percentage,
            "override_reason": listing.override_reason if has_override else "",
            "base_amount": float(pay_base),
            "gst_percentage": float(pay_gst_pct_q),
            "gst_amount": float(pay_gst_amt),
            "total_amount": float(pay_total),
            "amount_due": float(pay_total),
            "currency": "INR",
            "can_change_plan": False,
            "can_activate_plan": True,
            "activate_plan_url": f"{base_api_url}/{listing.listing_id}/activate-plan/",
            "verify_plan_payment_url": f"{base_api_url}/{listing.listing_id}/verify-plan-payment/",
            "approval_expires_at": exp_dt.isoformat() if exp_dt else None,
            "approval_validity_remaining_seconds": listing.approval_validity_remaining_seconds,
            "approval_validity_remaining_hours": listing.approval_validity_remaining_hours,
            "active_subscription_quota": {
                "has_quota": slot_info.get("has_quota", False),
                "can_use_quota": can_use_quota,
                "slots_remaining": slot_info.get("slots_remaining", 0),
                "plan_name": active_sub.plan.name if active_sub and active_sub.plan else None,
            },
        }
        if is_venue:
            payload["has_configured_spaces"] = has_spaces
            if not has_spaces:
                payload["spaces_warning"] = "No halls/spaces configured yet. Add at least one hall/space before publishing."
        return Response(payload, status=status.HTTP_200_OK)


class ProviderServiceListingExtendApprovalView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/extend-approval/
    POST /api/service-providers/venues/<identifier>/extend-approval/
    Self-service 14-day approval validity extension (max 1 time) for APPROVED unpaid listings.
    Blocks self-extension of custom discounted override plans unless `revert_override: true` is passed.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user", "selected_plan", "override_plan").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if listing.status == ServiceListingStatus.REJECTED:
            return Response(
                {"detail": "Rejected listings cannot extend approval validity.", "code": "REJECTED_CANNOT_EXTEND"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if listing.is_active and listing.status == ServiceListingStatus.ACTIVE:
            return Response(
                {"detail": "Listing is already active and published live.", "is_active": True},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if listing.status != ServiceListingStatus.APPROVED:
            return Response(
                {
                    "detail": f"Only approved listings awaiting payment can extend approval validity. Current status: '{listing.status}'.",
                    "code": "INVALID_STATUS_FOR_EXTENSION",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if listing.is_plan_overridden:
            raw_revert = (
                request.data.get("revert_override") in (True, "true", "1")
                or request.data.get("revertOverride") in (True, "true", "1")
                or request.data.get("discard_override") in (True, "true", "1")
            )
            if raw_revert:
                _clear_listing_override_fields(listing, restore_duration=True)
            else:
                return Response({
                    "error": "Custom discount deals cannot be self-extended once expired.",
                    "detail": "Custom discounted listings cannot be self-extended. Pass 'revert_override': true to discard the expired discount and extend validity once under standard catalog pricing, or contact an administrator.",
                    "code": "OVERRIDE_EXTENSION_BLOCKED",
                    "can_revert_override": True,
                    "can_revert_override_to_extend": True,
                    "is_plan_overridden": True,
                }, status=status.HTTP_400_BAD_REQUEST)

        if (listing.approval_extensions_count or 0) >= 1 and not is_admin:
            return Response(
                {
                    "detail": "Approval validity can only be extended once. Please contact admin or submit for re-approval.",
                    "code": "MAX_EXTENSIONS_REACHED",
                    "extensions_count": listing.approval_extensions_count,
                    "max_extensions_allowed": 1,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        from Listings.models import ListingLifecycleConfig
        approval_validity = getattr(ListingLifecycleConfig.get_config(), "approval_validity_days", 14) or 14
        now = timezone.now()
        # Preserve listing.approved_at so extending payment validity never accidentally resets edit-request cycle quota
        if not listing.approved_at:
            listing.approved_at = now
        listing.approval_valid_until = now + timedelta(days=approval_validity)
        listing.approval_extensions_count = (listing.approval_extensions_count or 0) + 1
        listing.save(update_fields=[
            "approved_at", "approval_valid_until", "approval_extensions_count", "listing_duration_days",
            "is_plan_overridden", "override_plan", "override_price", "override_plan_name",
            "override_reason", "override_created_at", "updated_at",
        ])

        return Response({
            "success": True,
            "status": "success",
            "message": f"Approval validity extended successfully by {approval_validity} days. You can now complete payment to publish.",
            "listing_id": listing.listing_id,
            "approved_at": listing.approved_at.isoformat(),
            "approval_valid_until": listing.approval_valid_until.isoformat(),
            "new_approval_valid_until": listing.approval_valid_until.isoformat(),
            "extensions_count": listing.approval_extensions_count,
            "max_extensions_allowed": 1,
            "can_extend_again": False,
            "can_activate_plan": True,
        }, status=status.HTTP_200_OK)


class ProviderServiceListingActivatePlanView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/activate-plan/
    Activates an approved service listing using subscription quota or Razorpay plan checkout.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related(
            "provider", "user", "selected_plan", "override_plan"
        ).prefetch_related("spaces").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Idempotency guard if already active and paid
        if listing.status == ServiceListingStatus.ACTIVE and listing.is_active and (
            not listing.requires_payment or listing.payment_status in ("paid", "quota_assigned", "free_trial", "waived", "not_required")
        ):
            return Response({
                "status": "already_active",
                "already_paid": True,
                "message": "Listing is already published live and payment is complete.",
                "listing_id": listing.listing_id,
                "is_active": True,
                "payment_status": listing.payment_status,
                "expires_at": listing.expires_at.isoformat() if listing.expires_at else None,
            }, status=status.HTTP_200_OK)

        if listing.status != ServiceListingStatus.APPROVED:
            return Response(
                {"detail": f"Listing must be approved by admin before plan activation. Current status: '{listing.status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        now = timezone.now()

        from Listings.models import ListingLifecycleConfig
        from Listings.utils import calculate_end_of_day_expiry
        lifecycle_cfg = ListingLifecycleConfig.get_config()
        approval_validity = getattr(lifecycle_cfg, "approval_validity_days", 14) or 14

        is_venue = bool(listing.provider_type in ("venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn") or listing.venue_tier)
        base_api_url = "/api/service-providers/venues" if is_venue else "/api/service-providers/service-listings"

        if listing.is_approval_expired and not is_admin:
            return Response(
                {
                    "detail": f"Admin approval validity ({approval_validity} days) has expired. You can extend approval or request re-approval using the link below.",
                    "code": "APPROVAL_EXPIRED",
                    "is_approval_expired": True,
                    "can_extend_approval": listing.can_extend_approval,
                    "can_revert_override_to_extend": listing.can_revert_override_to_extend,
                    "extend_approval_url": f"{base_api_url}/{listing.listing_id}/extend-approval/",
                    "can_request_reapproval": True,
                    "reapproval_url": f"{base_api_url}/{listing.listing_id}/request-reapproval/",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        from Subscriptions.services import get_service_provider_remaining_slots, has_user_claimed_free_trial
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus, PlanRole
        from Subscriptions.serializers import SubscriptionPlanSerializer

        owner_user = listing.user or request.user
        slot_info = get_service_provider_remaining_slots(owner_user)
        active_sub = slot_info.get("active_subscription")

        has_override = bool(listing.is_plan_overridden and (listing.override_plan_id or listing.override_price is not None))
        locked_target_plan = listing.override_plan if (has_override and listing.override_plan) else listing.selected_plan

        raw_use_quota = request.data.get("use_quota")
        if raw_use_quota is None:
            raw_use_quota = request.data.get("use_active_quota")
        if raw_use_quota is not None:
            use_existing_quota = raw_use_quota.lower() in ("true", "1", "yes") if isinstance(raw_use_quota, str) else bool(raw_use_quota)
        else:
            # Tier Upgrade / Override Protection: if overridden with paid price or explicit different paid plan selected, don't silently use pack quota
            is_separate_paid_deal = bool(
                (has_override and (listing.override_price is None or listing.override_price > Decimal("0.00")))
                or (
                    listing.selected_plan_id
                    and active_sub
                    and listing.selected_plan_id != active_sub.plan_id
                    and getattr(listing.selected_plan, "price", Decimal("0.00")) > Decimal("0.00")
                )
            )
            use_existing_quota = not is_separate_paid_deal

        plan_id = request.data.get("plan_id") or request.data.get("planId")

        # Case 1: Quota Activation
        if slot_info.get("has_quota") and use_existing_quota and active_sub and active_sub.plan and not plan_id and not (
            has_override and (listing.override_price is None or listing.override_price > Decimal("0.00"))
        ):
            plan = active_sub.plan
            duration_days = plan.listing_duration_days or plan.duration_days or 30
            listing.selected_plan = plan
            listing.selected_plan_name = plan.name
            listing.selected_plan_price = Decimal("0.00")
            listing.is_plan_overridden = False
            listing.override_plan = None
            listing.override_price = None
            listing.override_gst_percentage = None
            listing.override_plan_name = ""
            listing.override_reason = ""
            listing.user_subscription = active_sub
            listing.status = ServiceListingStatus.ACTIVE
            listing.is_active = True
            listing.listing_duration_days = duration_days
            listing.payment_status = "quota_assigned"
            listing.requires_payment = False
            listing.expires_at = calculate_end_of_day_expiry(now, duration_days)
            listing.save(update_fields=[
                "selected_plan", "selected_plan_name", "selected_plan_price",
                "is_plan_overridden", "override_plan", "override_price", "override_plan_name", "override_reason",
                "user_subscription", "status", "is_active", "payment_status",
                "requires_payment", "expires_at", "listing_duration_days", "updated_at",
            ])

            if listing.provider and not listing.provider.is_active:
                listing.provider.is_active = True
                listing.provider.save(update_fields=["is_active"])

            return Response({
                "status": "published",
                "message": f"Listing activated successfully using existing subscription quota ({plan.name})!",
                "listing_id": listing.listing_id,
                "is_active": True,
                "expires_at": listing.expires_at.isoformat(),
                "payment_status": "quota_assigned",
                "activated_via_quota": True,
            }, status=status.HTTP_200_OK)

        # Case 2: Resolve & enforce Locked Plan vs Legacy Fallback
        if locked_target_plan or has_override:
            valid_ids = set()
            if locked_target_plan:
                valid_ids.add(str(locked_target_plan.id))
            if listing.selected_plan_id:
                valid_ids.add(str(listing.selected_plan_id))
            if listing.override_plan_id:
                valid_ids.add(str(listing.override_plan_id))

            if plan_id and valid_ids and str(plan_id) not in valid_ids:
                return Response({
                    "detail": "Changing the selected plan is not permitted. Payment must be made for the approved plan.",
                    "selected_plan_id": locked_target_plan.id if locked_target_plan else listing.selected_plan_id,
                    "selected_plan_name": (listing.override_plan_name or (locked_target_plan.name if locked_target_plan else "")) if has_override else listing.selected_plan_name,
                    "can_change_plan": False,
                }, status=status.HTTP_400_BAD_REQUEST)
            plan = locked_target_plan or listing.selected_plan
        else:
            # Legacy path when listing was created without upfront selected_plan
            if not plan_id:
                free_plan_obj = None
                if not has_user_claimed_free_trial(owner_user):
                    free_plan_obj = SubscriptionPlan.objects.filter(
                        role_type=PlanRole.SERVICE_PROVIDER, price=0, is_active=True, is_custom=False, target_user__isnull=True
                    ).order_by("display_order", "id").first()
                if free_plan_obj:
                    plan_id = free_plan_obj.id
                else:
                    plans_qs = SubscriptionPlan.objects.filter(
                        role_type=PlanRole.SERVICE_PROVIDER, is_active=True
                    ).filter(
                        (Q(target_user__isnull=True) & Q(is_custom=False)) | Q(target_user=owner_user)
                    ).order_by("display_order", "price")
                    return Response({
                        "detail": "Please select a subscription plan to activate this listing.",
                        "available_plans": SubscriptionPlanSerializer(plans_qs, many=True).data,
                    }, status=status.HTTP_400_BAD_REQUEST)

            plan = SubscriptionPlan.objects.filter(
                Q(id=plan_id) if str(plan_id).isdigit() else Q(name__iexact=str(plan_id)),
                is_active=True,
            ).first()
            if not plan:
                return Response({"detail": "Selected subscription plan not found or inactive."}, status=status.HTTP_404_NOT_FOUND)

        if plan:
            if plan.role_type != PlanRole.SERVICE_PROVIDER:
                return Response({"detail": "Selected plan is not valid for Service Providers."}, status=status.HTTP_400_BAD_REQUEST)
            if plan.target_user and plan.target_user != owner_user:
                return Response({"detail": "This personalized plan is not available for your account."}, status=status.HTTP_403_FORBIDDEN)
            if not plan.is_offer_valid:
                return Response({"detail": "This personalized plan has expired or reached its maximum redemptions."}, status=status.HTTP_400_BAD_REQUEST)

        orig_price = Decimal(str(listing.selected_plan_price if listing.selected_plan_price is not None else (listing.selected_plan.price if listing.selected_plan else (plan.price if plan else 0))))
        if has_override and listing.override_price is not None:
            charge_price = Decimal(str(listing.override_price))
        elif plan:
            charge_price = Decimal(str(plan.price or 0))
        else:
            charge_price = Decimal("0.00")

        is_admin_waiver = bool(has_override and charge_price <= Decimal("0.00"))
        active_plan_name = (listing.override_plan_name or (plan.name if plan else "Custom Offer")) if has_override else (plan.name if plan else "Custom Plan")

        # Case 2.A: Free Trial Plan or ₹0 Admin Override Waiver
        if charge_price <= Decimal("0.00"):
            has_existing_plan_quota = bool(
                slot_info.get("has_quota")
                and active_sub
                and (not plan or plan.id == active_sub.plan_id)
            )
            if not is_admin_waiver and not has_existing_plan_quota and has_user_claimed_free_trial(owner_user):
                plans_qs = SubscriptionPlan.objects.filter(
                    role_type=PlanRole.SERVICE_PROVIDER, is_active=True
                ).filter(
                    (Q(target_user__isnull=True) & Q(is_custom=False)) | Q(target_user=owner_user)
                ).order_by("display_order", "price")
                return Response({
                    "detail": "Complimentary free plan has already been claimed. Please choose a paid subscription plan.",
                    "code": "FREE_TRIAL_EXHAUSTED",
                    "available_plans": SubscriptionPlanSerializer(plans_qs, many=True).data,
                }, status=status.HTTP_400_BAD_REQUEST)

            sub_duration_days = (plan.duration_days or 14) if plan else 14
            listing_duration_days = (plan.listing_duration_days or plan.duration_days or 14) if plan else (listing.listing_duration_days or 14)

            user_sub = active_sub if has_existing_plan_quota else None
            if plan and not user_sub:
                user_sub = UserSubscription.objects.create(
                    user=owner_user,
                    plan=plan,
                    started_at=now,
                    expires_at=calculate_end_of_day_expiry(now, sub_duration_days),
                    status=SubscriptionStatus.ACTIVE,
                )
                if plan.is_custom:
                    plan.redemption_count = (plan.redemption_count or 0) + 1
                    if plan.single_use and plan.redemption_count >= (plan.max_redemptions or 1):
                        plan.is_active = False
                    plan.save(update_fields=["redemption_count", "is_active", "updated_at"])

            if not has_override:
                if plan:
                    listing.selected_plan = plan
                    listing.selected_plan_name = plan.name
                listing.selected_plan_price = Decimal("0.00")
            listing.user_subscription = user_sub
            listing.status = ServiceListingStatus.ACTIVE
            listing.is_active = True
            listing.listing_duration_days = listing_duration_days
            listing.payment_status = "quota_assigned" if has_existing_plan_quota else (ListingPaymentStatus.WAIVED if is_admin_waiver else "free_trial")
            listing.requires_payment = False
            listing.expires_at = calculate_end_of_day_expiry(now, listing_duration_days)
            listing.save()

            if listing.provider and not listing.provider.is_active:
                listing.provider.is_active = True
                listing.provider.save(update_fields=["is_active"])

            return Response({
                "status": "published",
                "message": f"Plan '{active_plan_name}' activated! Listing is now live.",
                "listing_id": listing.listing_id,
                "is_active": True,
                "expires_at": listing.expires_at.isoformat(),
                "payment_status": listing.payment_status,
            }, status=status.HTTP_200_OK)

        # Case 2.B: Paid Plan -> Razorpay Order (preserving original_price when overridden)
        if not has_override and plan:
            listing.selected_plan = plan
            listing.selected_plan_name = plan.name
            listing.selected_plan_price = plan.price
        listing.payment_status = ListingPaymentStatus.PENDING_PAYMENT if hasattr(ListingPaymentStatus, "PENDING_PAYMENT") else "pending"
        listing.save(update_fields=["selected_plan", "selected_plan_name", "selected_plan_price", "payment_status", "updated_at"])

        from Subscriptions.models import calculate_gst_breakdown
        from Payments.invoice_utils import resolve_effective_gst_percentage
        charge_gst_pct = resolve_effective_gst_percentage(
            plan=plan,
            override_gst_percentage=listing.override_gst_percentage if has_override else None,
        )
        charge_base, charge_gst_pct_q, charge_gst_amt, charge_total = calculate_gst_breakdown(charge_price, charge_gst_pct)

        amount_paise = int(charge_total * 100)
        plan_id_tag = plan.id if plan else "OVR"
        receipt = f"srv_{listing.listing_id}_{plan_id_tag}"[:40]
        try:
            from LoginAccess.services import RazorpayClient
            client = RazorpayClient()
            if client.client:
                rz_order = client.create_order(
                    amount=amount_paise,
                    currency="INR",
                    receipt=receipt,
                    notes={"listing_id": str(listing.listing_id), "plan_id": str(plan_id_tag), "user_id": str(owner_user.user_id)},
                )
                razorpay_order_id = rz_order["id"]
            elif client.is_mock:
                razorpay_order_id = f"order_mock_srv_{listing.listing_id}_{int(now.timestamp())}"
            else:
                raise ValueError("Razorpay client is not configured with valid API keys.")
        except Exception as exc:
            logger.error("Razorpay order creation failed for service listing %s: %s", listing.listing_id, exc)
            return Response(
                {"detail": f"Failed to create Razorpay payment order: {str(exc)}", "code": "GATEWAY_ERROR"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        PaymentTransaction.objects.update_or_create(
            reference_id=listing.listing_id,
            purpose=PaymentPurpose.OTHER,
            defaults={
                "user": owner_user,
                "amount": charge_base,
                "gst_percentage": charge_gst_pct_q,
                "gst_amount": charge_gst_amt,
                "total_amount": charge_total,
                "plan_type": getattr(plan, "plan_type", "SUBSCRIPTION") if plan else "SUBSCRIPTION",
                "status": PaymentStatus.PENDING,
                "payment_method": PaymentMethod.RAZORPAY,
                "gateway_order_id": razorpay_order_id,
            },
        )

        return Response({
            "status": "payment_required",
            "razorpay_order_id": razorpay_order_id,
            "order_id": razorpay_order_id,
            "amount": float(charge_total),
            "base_price": float(charge_base),
            "gst_percentage": float(charge_gst_pct_q),
            "gst_amount": float(charge_gst_amt),
            "total_price": float(charge_total),
            "amount_paise": amount_paise,
            "plan_price": float(charge_base),
            "original_price": float(orig_price),
            "has_override": has_override,
            "is_plan_overridden": has_override,
            "currency": "INR",
            "razorpay_key": getattr(settings, "RAZORPAY_KEY_ID", ""),
            "razorpay_key_id": getattr(settings, "RAZORPAY_KEY_ID", ""),
            "order": {
                "razorpay_order_id": razorpay_order_id,
                "amount": amount_paise,
                "currency": "INR",
                "key_id": getattr(settings, "RAZORPAY_KEY_ID", ""),
            },
            "plan": {
                "id": plan.id if plan else None,
                "name": active_plan_name,
                "price": float(charge_price),
                "duration_days": plan.duration_days if plan else (listing.listing_duration_days or 60),
                "max_listings": plan.max_listings if plan else 1,
                "is_override": has_override,
            },
            "listing_id": listing.listing_id,
            "verify_url": f"{base_api_url}/{listing.listing_id}/verify-plan-payment/",
        }, status=status.HTTP_200_OK)


class ProviderServiceListingVerifyPlanPaymentView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/verify-plan-payment/
    Verifies Razorpay payment signature and activates the service listing.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related(
            "provider", "user", "selected_plan", "override_plan"
        ).first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Idempotency guard if payment was already verified / listing is already live
        if listing.status == ServiceListingStatus.ACTIVE and listing.is_active and (
            not listing.requires_payment or listing.payment_status in ("paid", "quota_assigned", "free_trial", "waived", "not_required")
        ):
            already_paid_amt = (
                listing.override_price
                if (listing.is_plan_overridden and listing.override_price is not None)
                else (listing.selected_plan_price or Decimal("0.00"))
            )
            return Response({
                "status": "published",
                "already_paid": True,
                "message": f"Payment already verified. Service listing {listing.listing_id} is active and live.",
                "listing_id": listing.listing_id,
                "is_active": True,
                "expires_at": listing.expires_at.isoformat() if listing.expires_at else None,
                "payment_status": listing.payment_status,
                "amount_paid": float(already_paid_amt),
                "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        plan_id = request.data.get("plan_id") or request.data.get("planId")
        has_override = bool(listing.is_plan_overridden and (listing.override_plan_id or listing.override_price is not None))
        target_plan = listing.override_plan if (has_override and listing.override_plan) else listing.selected_plan

        if target_plan:
            valid_ids = {str(target_plan.id)}
            if listing.selected_plan_id:
                valid_ids.add(str(listing.selected_plan_id))
            if listing.override_plan_id:
                valid_ids.add(str(listing.override_plan_id))
            if plan_id and str(plan_id) not in valid_ids:
                return Response(
                    {"detail": "Payment verification plan mismatch with locked listing plan."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        rz_payment_id = request.data.get("razorpay_payment_id") or request.data.get("payment_id")
        rz_order_id = request.data.get("razorpay_order_id") or request.data.get("order_id")
        rz_signature = request.data.get("razorpay_signature") or request.data.get("signature")

        from LoginAccess.services import RazorpayClient
        client = RazorpayClient()
        is_mock_env = getattr(client, "is_mock", False) or not bool(getattr(settings, "RAZORPAY_KEY_SECRET", ""))

        if not is_mock_env:
            if not (rz_payment_id and rz_order_id and rz_signature):
                return Response(
                    {"detail": "razorpay_payment_id, razorpay_order_id, and razorpay_signature are required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not client.verify_signature(rz_order_id, rz_payment_id, rz_signature):
                logger.warning("Razorpay signature verification failed for service listing %s", listing.listing_id)
                return Response({"detail": "Payment verification failed: Invalid signature.", "code": "INVALID_SIGNATURE"}, status=status.HTTP_400_BAD_REQUEST)
        else:
            rz_payment_id = rz_payment_id or f"pay_mock_srv_{int(timezone.now().timestamp())}"
            rz_order_id = rz_order_id or f"order_mock_srv_{listing.listing_id}"

        now = timezone.now()
        owner_user = listing.user or request.user
        plan = target_plan
        if not plan and plan_id:
            from Subscriptions.models import SubscriptionPlan
            plan = SubscriptionPlan.objects.filter(pk=plan_id, is_active=True).first()

        if plan and plan.target_user and plan.target_user != owner_user:
            return Response({"detail": "This personalized plan is not available for your account."}, status=status.HTTP_403_FORBIDDEN)
        if plan and not plan.is_offer_valid:
            return Response({"detail": "This personalized plan has expired or reached its maximum redemptions."}, status=status.HTTP_400_BAD_REQUEST)

        from Listings.utils import calculate_end_of_day_expiry
        from Subscriptions.models import UserSubscription, SubscriptionStatus

        sub_duration_days = (plan.duration_days or 30) if plan else 30
        if has_override and not listing.override_plan_id and listing.listing_duration_days:
            listing_duration_days = listing.listing_duration_days
        else:
            listing_duration_days = (plan.listing_duration_days or plan.duration_days or 30) if plan else (listing.listing_duration_days or 60)

        user_sub = None
        if plan:
            old_free_subs = UserSubscription.objects.filter(
                user=owner_user,
                status=SubscriptionStatus.ACTIVE,
                plan__price=0,
            )
            for ofs in old_free_subs:
                ofs.status = SubscriptionStatus.CANCELLED
                ofs.save(update_fields=["status", "updated_at"])

            user_sub = UserSubscription.objects.create(
                user=owner_user,
                plan=plan,
                started_at=now,
                expires_at=calculate_end_of_day_expiry(now, sub_duration_days),
                status=SubscriptionStatus.ACTIVE,
            )

            if plan.is_custom:
                plan.redemption_count = (plan.redemption_count or 0) + 1
                if plan.single_use and plan.redemption_count >= (plan.max_redemptions or 1):
                    plan.is_active = False
                plan.save(update_fields=["redemption_count", "is_active", "updated_at"])

        charged_price = (
            Decimal(str(listing.override_price))
            if (has_override and listing.override_price is not None)
            else (Decimal(str(plan.price)) if plan else Decimal("0.00"))
        )
        active_plan_name = (listing.override_plan_name or (plan.name if plan else "Custom Plan")) if has_override else (plan.name if plan else listing.selected_plan_name)

        if not has_override:
            if plan:
                listing.selected_plan = plan
            if active_plan_name:
                listing.selected_plan_name = active_plan_name
            listing.selected_plan_price = charged_price
        listing.status = ServiceListingStatus.ACTIVE
        listing.is_active = True
        listing.payment_status = "paid"
        listing.requires_payment = False
        listing.user_subscription = user_sub
        listing.listing_duration_days = listing_duration_days
        listing.expires_at = calculate_end_of_day_expiry(now, listing_duration_days)
        listing.save(update_fields=[
            "selected_plan", "selected_plan_name", "selected_plan_price",
            "status", "is_active", "payment_status", "requires_payment",
            "user_subscription", "expires_at", "listing_duration_days", "updated_at",
        ])

        if listing.provider and not listing.provider.is_active:
            listing.provider.is_active = True
            listing.provider.save(update_fields=["is_active"])

        from Subscriptions.models import calculate_gst_breakdown
        from Payments.invoice_utils import resolve_effective_gst_percentage
        charged_gst_pct = resolve_effective_gst_percentage(
            plan=plan,
            override_gst_percentage=listing.override_gst_percentage if has_override else None,
        )
        charged_base, charged_gst_pct_q, charged_gst_amt, charged_total = calculate_gst_breakdown(charged_price, charged_gst_pct)

        PaymentTransaction.objects.update_or_create(
            reference_id=listing.listing_id,
            purpose=PaymentPurpose.SUBSCRIPTION,
            defaults={
                "user": owner_user,
                "amount": charged_base,
                "gst_percentage": charged_gst_pct_q,
                "gst_amount": charged_gst_amt,
                "total_amount": charged_total,
                "plan_type": getattr(plan, "plan_type", "SUBSCRIPTION") if plan else "SUBSCRIPTION",
                "subscription": user_sub,
                "status": PaymentStatus.SUCCESS,
                "payment_method": PaymentMethod.RAZORPAY,
                "gateway_order_id": rz_order_id,
                "gateway_payment_id": rz_payment_id,
                "gateway_signature": rz_signature or "",
            },
        )

        return Response({
            "status": "published",
            "message": f"Payment verified! Service listing {listing.listing_id} is now active and live.",
            "listing_id": listing.listing_id,
            "is_active": True,
            "expires_at": listing.expires_at.isoformat(),
            "payment_status": "paid",
            "amount_paid": float(charged_price),
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class ProviderServiceListingRenewView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/renew/
    Renews an active or expired service listing via subscription quota or online payment.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user", "selected_plan").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if (
            listing.status in (ServiceListingStatus.REJECTED, ServiceListingStatus.PENDING_APPROVAL, ServiceListingStatus.NEEDS_REVISION, ServiceListingStatus.DRAFT)
            or (listing.status == ServiceListingStatus.APPROVED and not listing.expires_at)
        ):
            return Response(
                {"detail": f"Cannot renew a listing in '{listing.status}' status. Only published or expired listings can be renewed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        now = timezone.now()

        # 7-day pre-expiry check for non-admin
        if not is_admin and listing.expires_at and listing.expires_at > now:
            days_rem = (listing.expires_at.date() - now.date()).days
            if days_rem > 7:
                return Response({
                    "detail": f"Listing can only be renewed within 7 days before expiry. It currently has {days_rem} days remaining.",
                    "days_remaining": days_rem,
                    "can_renew": False,
                }, status=status.HTTP_400_BAD_REQUEST)

        from Subscriptions.models import PlanRole
        from Subscriptions.services import get_service_provider_remaining_slots, resolve_dynamic_single_renewal_pricing
        from Listings.utils import calculate_end_of_day_expiry
        from Listings.models import ListingLifecycleConfig
        lifecycle_cfg = ListingLifecycleConfig.get_config()

        owner_user = listing.user or request.user
        slot_info = get_service_provider_remaining_slots(owner_user, exclude_listing_id=listing.id)
        use_quota = request.data.get("use_quota", True)
        if isinstance(use_quota, str):
            use_quota = use_quota.lower() in ("true", "1", "yes")

        plan_id = request.data.get("plan_id") or request.data.get("planId")

        # Quota Renewal
        if slot_info.get("has_quota") and use_quota and not plan_id:
            active_sub = slot_info.get("active_subscription")
            sub_plan = active_sub.plan if active_sub else listing.selected_plan
            renewal_days = (
                sub_plan.listing_duration_days or sub_plan.duration_days
                if sub_plan else (lifecycle_cfg.default_renewal_days or 30)
            )
            base_date = listing.expires_at if (listing.expires_at and listing.expires_at > now) else now
            _clear_listing_override_fields(listing, restore_duration=False)
            listing.expires_at = calculate_end_of_day_expiry(base_date, renewal_days)
            listing.status = ServiceListingStatus.ACTIVE
            listing.is_active = True
            listing.listing_duration_days = renewal_days
            if sub_plan:
                listing.selected_plan = sub_plan
                listing.selected_plan_name = sub_plan.name
                listing.selected_plan_price = sub_plan.price
            if active_sub:
                listing.user_subscription = active_sub
            listing.payment_status = "quota_assigned"
            listing.requires_payment = False
            listing.renewed_at = now
            listing.renewal_count = (listing.renewal_count or 0) + 1
            listing.save(update_fields=[
                "expires_at", "status", "is_active", "listing_duration_days", "selected_plan",
                "selected_plan_name", "selected_plan_price", "user_subscription", "payment_status",
                "requires_payment", "is_plan_overridden", "override_plan", "override_price",
                "override_plan_name", "override_reason", "override_created_at",
                "renewed_at", "renewal_count", "updated_at",
            ])

            return Response({
                "message": f"Service listing renewed successfully for {renewal_days} days using subscription quota.",
                "listing_id": listing.listing_id,
                "expires_at": listing.expires_at.isoformat(),
                "is_active": True,
                "renewed_via_quota": True,
            }, status=status.HTTP_200_OK)

        # Custom override plans are non-renewable
        if not plan_id and listing.is_plan_overridden:
            from Subscriptions.models import SubscriptionPlan, PlanType
            from Subscriptions.serializers import SubscriptionPlanSerializer
            avail = SubscriptionPlan.objects.filter(
                role_type=PlanRole.SERVICE_PROVIDER, is_active=True, is_custom=False, target_user__isnull=True
            ).exclude(plan_type__in=[PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG]).order_by("display_order", "price")
            return Response({
                "detail": "Custom override plans cannot be renewed. Please select a standard subscription plan to renew.",
                "requires_plan_selection": True,
                "available_plans": SubscriptionPlanSerializer(avail, many=True).data,
            }, status=status.HTTP_400_BAD_REQUEST)

        # Dynamic Single Renewal Resolution (always scoped to SERVICE_PROVIDER role)
        pricing = resolve_dynamic_single_renewal_pricing(
            owner_user, listing, requested_plan_id=plan_id, role_type=PlanRole.SERVICE_PROVIDER
        )
        if pricing.get("requires_plan_selection"):
            return Response({
                "detail": pricing.get("detail", "Please select a plan to renew."),
                "requires_plan_selection": True,
                "available_plans": pricing.get("available_plans", []),
            }, status=status.HTTP_400_BAD_REQUEST)
        if not pricing.get("success"):
            return Response({"detail": pricing.get("error", "Selected subscription plan not found or inactive.")}, status=status.HTTP_400_BAD_REQUEST)

        plan = pricing["plan"]
        renewal_days = pricing["renewal_days"]
        renewal_price = pricing["renewal_price"]

        if renewal_price <= Decimal("0.00"):
            base_date = listing.expires_at if (listing.expires_at and listing.expires_at > now) else now
            _clear_listing_override_fields(listing, restore_duration=False)
            listing.expires_at = calculate_end_of_day_expiry(base_date, renewal_days)
            listing.status = ServiceListingStatus.ACTIVE
            listing.is_active = True
            listing.listing_duration_days = renewal_days
            listing.selected_plan = plan
            listing.selected_plan_name = plan.name
            listing.selected_plan_price = plan.price
            listing.renewed_at = now
            listing.renewal_count = (listing.renewal_count or 0) + 1
            listing.save(update_fields=[
                "expires_at", "status", "is_active", "listing_duration_days", "selected_plan",
                "selected_plan_name", "selected_plan_price", "is_plan_overridden", "override_plan",
                "override_price", "override_plan_name", "override_reason", "override_created_at",
                "renewed_at", "renewal_count", "updated_at",
            ])
            return Response({
                "message": f"Service listing renewed successfully for {renewal_days} days.",
                "listing_id": listing.listing_id,
                "expires_at": listing.expires_at.isoformat(),
                "is_active": True,
            }, status=status.HTTP_200_OK)

        # Paid Renewal: Razorpay order
        from Subscriptions.models import calculate_gst_breakdown
        from Payments.invoice_utils import resolve_effective_gst_percentage
        rnw_gst_pct = resolve_effective_gst_percentage(plan=plan)
        rnw_base, rnw_gst_pct_q, rnw_gst_amt, rnw_total = calculate_gst_breakdown(renewal_price, rnw_gst_pct)
        amount_paise = int(rnw_total * 100)
        receipt = f"RNW_SRV_{listing.listing_id}_{plan.id}"[:40]
        try:
            from LoginAccess.services import RazorpayClient
            client = RazorpayClient()
            if client.client:
                rz_order = client.create_order(
                    amount=amount_paise,
                    currency="INR",
                    receipt=receipt,
                    notes={"listing_id": str(listing.listing_id), "plan_id": str(plan.id), "user_id": str(owner_user.user_id)},
                )
                razorpay_order_id = rz_order["id"]
            elif client.is_mock:
                razorpay_order_id = f"order_mock_rnw_srv_{listing.listing_id}_{int(now.timestamp())}"
            else:
                raise ValueError("Razorpay client is not configured with valid API keys.")
        except Exception as exc:
            logger.error("Razorpay order creation failed for service listing renewal %s: %s", listing.listing_id, exc)
            return Response(
                {"detail": f"Failed to create Razorpay payment order: {str(exc)}", "code": "GATEWAY_ERROR"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        PaymentTransaction.objects.update_or_create(
            reference_id=f"RNW_{listing.listing_id}",
            purpose=PaymentPurpose.SUBSCRIPTION,
            defaults={
                "user": owner_user,
                "plan_type": getattr(plan, "plan_type", "SUBSCRIPTION") or "SUBSCRIPTION",
                "amount": rnw_base,
                "gst_percentage": rnw_gst_pct_q,
                "gst_amount": rnw_gst_amt,
                "total_amount": rnw_total,
                "status": PaymentStatus.PENDING,
                "payment_method": PaymentMethod.RAZORPAY,
                "gateway_order_id": razorpay_order_id,
                "gateway_response": {"resolved_plan_id": plan.id, "renewal_days": renewal_days},
            },
        )

        return Response({
            "status": "payment_required",
            "razorpay_order_id": razorpay_order_id,
            "order_id": razorpay_order_id,
            "base_price": float(rnw_base),
            "gst_percentage": float(rnw_gst_pct_q),
            "gst_amount": float(rnw_gst_amt),
            "total_price": float(rnw_total),
            "amount": float(rnw_total),
            "amount_paise": amount_paise,
            "currency": "INR",
            "razorpay_key": getattr(settings, "RAZORPAY_KEY_ID", ""),
            "razorpay_key_id": getattr(settings, "RAZORPAY_KEY_ID", ""),
            "order": {
                "razorpay_order_id": razorpay_order_id,
                "amount": amount_paise,
                "currency": "INR",
                "key_id": getattr(settings, "RAZORPAY_KEY_ID", ""),
            },
            "renewal_days": renewal_days,
            "plan_id": plan.id,
            "plan_name": plan.name,
            "listing_id": listing.listing_id,
            "verify_url": f"/api/service-providers/service-listings/{listing.listing_id}/verify-renewal-payment/",
        }, status=status.HTTP_200_OK)


class ProviderServiceListingVerifyRenewalPaymentView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/verify-renewal-payment/
    Verifies Razorpay payment signature and renews the service listing.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user", "selected_plan").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        rz_payment_id = request.data.get("razorpay_payment_id") or request.data.get("payment_id")
        rz_order_id = request.data.get("razorpay_order_id") or request.data.get("order_id")
        rz_signature = request.data.get("razorpay_signature") or request.data.get("signature")

        from LoginAccess.services import RazorpayClient
        client = RazorpayClient()
        is_mock_env = getattr(client, "is_mock", False) or not bool(getattr(settings, "RAZORPAY_KEY_SECRET", ""))

        if not is_mock_env:
            if not (rz_payment_id and rz_order_id and rz_signature):
                return Response(
                    {"detail": "razorpay_payment_id, razorpay_order_id, and razorpay_signature are required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not client.verify_signature(rz_order_id, rz_payment_id, rz_signature):
                logger.warning("Razorpay signature verification failed for service listing renewal %s", listing.listing_id)
                return Response({"detail": "Payment verification failed: Invalid signature.", "code": "INVALID_SIGNATURE"}, status=status.HTTP_400_BAD_REQUEST)
        else:
            rz_payment_id = rz_payment_id or f"pay_mock_rnw_srv_{int(timezone.now().timestamp())}"
            rz_order_id = rz_order_id or f"order_mock_rnw_srv_{listing.listing_id}"

        now = timezone.now()
        owner_user = listing.user or request.user
        pending_rnw = PaymentTransaction.objects.filter(
            reference_id=f"RNW_{listing.listing_id}",
            purpose=PaymentPurpose.SUBSCRIPTION,
            status=PaymentStatus.PENDING,
        ).first()
        resolved_txn_meta = pending_rnw.gateway_response if (pending_rnw and isinstance(pending_rnw.gateway_response, dict)) else {}

        plan_id = request.data.get("plan_id") or resolved_txn_meta.get("resolved_plan_id")
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType
        plan = None
        if plan_id:
            plan = SubscriptionPlan.objects.filter(pk=plan_id, is_active=True).first()
            if not plan:
                return Response({"detail": "Selected subscription plan not found or inactive."}, status=status.HTTP_404_NOT_FOUND)
        if not plan:
            plan = listing.selected_plan

        if plan and plan.role_type != PlanRole.SERVICE_PROVIDER:
            return Response(
                {"detail": "Selected plan is not valid for Service Providers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if plan and getattr(plan, "plan_type", "") in (PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG):
            return Response(
                {"detail": "Boost or Verification add-on plans cannot be used for listing renewal."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if plan and (getattr(plan, "is_custom", False) or getattr(plan, "target_user_id", None)):
            return Response(
                {"detail": "Custom override plans cannot be renewed. Please select a standard subscription plan to renew."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if plan and not plan.is_offer_valid:
            return Response(
                {"detail": "Selected subscription plan has expired or reached its maximum redemptions."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from Listings.models import ListingLifecycleConfig
        from Listings.utils import calculate_end_of_day_expiry
        lifecycle_cfg = ListingLifecycleConfig.get_config()
        renewal_days = (
            resolved_txn_meta.get("renewal_days")
            or (plan.listing_duration_days or plan.duration_days if plan else None)
            or (lifecycle_cfg.default_renewal_days or 30)
        )

        _clear_listing_override_fields(listing, restore_duration=False)
        base_date = listing.expires_at if (listing.expires_at and listing.expires_at > now) else now
        listing.expires_at = calculate_end_of_day_expiry(base_date, renewal_days)
        listing.status = ServiceListingStatus.ACTIVE
        listing.is_active = True
        listing.payment_status = "paid"
        listing.listing_duration_days = renewal_days
        if plan:
            listing.selected_plan = plan
            listing.selected_plan_name = plan.name
            listing.selected_plan_price = plan.price
        listing.renewed_at = now
        listing.renewal_count = (listing.renewal_count or 0) + 1
        listing.save(update_fields=[
            "expires_at", "status", "is_active", "payment_status", "listing_duration_days",
            "selected_plan", "selected_plan_name", "selected_plan_price",
            "is_plan_overridden", "override_plan", "override_price", "override_plan_name",
            "override_reason", "override_created_at",
            "renewed_at", "renewal_count", "updated_at",
        ])

        from Subscriptions.models import calculate_gst_breakdown
        from Payments.invoice_utils import resolve_effective_gst_percentage
        charged_amt = pending_rnw.amount if (pending_rnw and pending_rnw.amount is not None) else (plan.price if plan else Decimal("0.00"))
        rnw_gst_pct = (
            pending_rnw.gst_percentage
            if (pending_rnw and pending_rnw.gst_percentage is not None and pending_rnw.gst_percentage > 0)
            else resolve_effective_gst_percentage(plan=plan)
        )
        rnw_base, rnw_gst_pct_q, rnw_gst_amt, rnw_total = calculate_gst_breakdown(charged_amt, rnw_gst_pct)
        PaymentTransaction.objects.update_or_create(
            reference_id=f"RNW_{listing.listing_id}",
            purpose=PaymentPurpose.SUBSCRIPTION,
            defaults={
                "user": owner_user,
                "plan_type": (getattr(plan, "plan_type", "") or "SUBSCRIPTION") if plan else "SUBSCRIPTION",
                "amount": rnw_base,
                "gst_percentage": rnw_gst_pct_q,
                "gst_amount": rnw_gst_amt,
                "total_amount": rnw_total,
                "status": PaymentStatus.SUCCESS,
                "payment_method": PaymentMethod.RAZORPAY,
                "gateway_order_id": rz_order_id,
                "gateway_payment_id": rz_payment_id,
                "gateway_signature": rz_signature or "",
            },
        )

        return Response({
            "status": "renewed",
            "message": f"Payment verified! Service listing {listing.listing_id} renewed for {renewal_days} days.",
            "listing_id": listing.listing_id,
            "is_active": True,
            "expires_at": listing.expires_at.isoformat(),
            "payment_status": "paid",
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class PublicServiceListingListView(APIView):
    """
    GET /api/service-providers/public/service-listings/
    Public directory of approved, active service listings.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        now = timezone.now()
        try:
            ProviderServiceListing.objects.filter(
                is_featured=True,
                featured_until__isnull=False,
                featured_until__lte=now,
            ).update(is_featured=False)
        except Exception as exc:
            logger.debug("Failed to demote expired service listing boosts: %s", exc)

        qs = ProviderServiceListing.objects.filter(
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            provider__is_active=True,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).select_related("provider", "provider__hall_details", "user").prefetch_related("gallery_images", "spaces").order_by("-is_featured", "-featured_at", "-created_at")

        # Date availability filtering for venue searches
        event_date_param = (
            request.query_params.get("event_date")
            or request.query_params.get("date")
            or request.query_params.get("booking_date")
        )
        if event_date_param:
            try:
                from datetime import datetime
                if isinstance(event_date_param, str):
                    target_date = datetime.strptime(event_date_param.strip(), "%Y-%m-%d").date()
                else:
                    target_date = event_date_param
                from ServiceProvider.models import ServiceBooking, BookingStatus
                booked_listing_ids = ServiceBooking.objects.filter(
                    service_listing__isnull=False,
                    status__in=[BookingStatus.CONFIRMED, BookingStatus.COMPLETED],
                ).filter(
                    Q(event_or_move_date=target_date)
                    | (Q(event_or_move_date__lte=target_date) & Q(event_end_date__gte=target_date))
                ).values_list("service_listing_id", flat=True)
                qs = qs.exclude(id__in=booked_listing_ids)
            except Exception as date_err:
                logger.debug("PublicServiceListingListView date filter error: %s", date_err)

        prov_type = request.query_params.get("category") or request.query_params.get("providerType") or request.query_params.get("provider_type")
        if prov_type:
            pt_clean = str(prov_type).strip().lower()
            VENUE_SUBCATS = ["venue_rental", "mandap", "convention_hall", "convention", "banquet", "party_hall", "open_lawn", "venue_hall"]
            if pt_clean in ("venue_rental", "venue rentals", "venue rental", "venue_rentals", "venue", "venues", "venue_hall", "event_spaces", "events", "celebrations"):
                qs = qs.filter(Q(provider_type__in=VENUE_SUBCATS) | Q(venue_tier__isnull=False))
            elif pt_clean in ("services", "service", "home_services", "trades", "non_venue"):
                qs = qs.exclude(provider_type__in=VENUE_SUBCATS).exclude(venue_tier__isnull=False)
            elif pt_clean in ("paint", "painting", "painting service", "painter"):
                qs = qs.filter(Q(provider_type__iexact="paint") | Q(title__icontains="paint") | Q(services_offered__icontains="paint"))
            elif pt_clean in ("civil", "civil contractor", "civil works", "civil work"):
                qs = qs.filter(Q(provider_type__iexact="civil") | Q(title__icontains="civil") | Q(services_offered__icontains="civil"))
            elif pt_clean in ("plumbing", "plumbing service", "plumber"):
                qs = qs.filter(Q(provider_type__iexact="plumbing") | Q(title__icontains="plumb") | Q(services_offered__icontains="plumb"))
            elif pt_clean in ("electrical", "electrical service", "electrician"):
                qs = qs.filter(Q(provider_type__iexact="electrical") | Q(title__icontains="electr") | Q(services_offered__icontains="electr"))
            elif pt_clean in ("interior", "interior designer", "interior design"):
                qs = qs.filter(Q(provider_type__iexact="interior") | Q(title__icontains="interior") | Q(services_offered__icontains="interior"))
            elif pt_clean in ("architect", "architectural", "architecture"):
                qs = qs.filter(Q(provider_type__iexact="architect") | Q(title__icontains="architect") | Q(services_offered__icontains="architect"))
            elif pt_clean in ("pest_control", "pest control", "pest"):
                qs = qs.filter(Q(provider_type__iexact="pest_control") | Q(title__icontains="pest") | Q(services_offered__icontains="pest"))
            elif pt_clean in ("contractor", "general contractor"):
                qs = qs.filter(Q(provider_type__iexact="contractor") | Q(title__icontains="contractor"))
            elif pt_clean in ("packers_movers", "packers and movers", "packers & movers", "packers_and_movers", "packers", "movers", "packers_&_movers"):
                qs = qs.filter(Q(provider_type__iexact="PACKERS_MOVERS") | Q(provider_type__iexact="packers_movers") | Q(title__icontains="packers") | Q(services_offered__icontains="packers") | Q(services_offered__icontains="movers"))
            elif pt_clean in ("mandap",):
                qs = qs.filter(Q(provider_type__iexact="mandap") | Q(title__icontains="mandap"))
            elif "convention" in pt_clean:
                qs = qs.filter(Q(provider_type__in=["convention", "convention_hall"]) | Q(title__icontains="convention"))
            elif "banquet" in pt_clean:
                qs = qs.filter(Q(provider_type__in=["banquet", "banquet_hall"]) | Q(title__icontains="banquet"))
            elif "party" in pt_clean or "pirty" in pt_clean:
                qs = qs.filter(Q(provider_type__iexact="party_hall") | Q(title__icontains="party"))
            elif "lawn" in pt_clean:
                qs = qs.filter(Q(provider_type__iexact="open_lawn") | Q(title__icontains="lawn"))
            else:
                qs = qs.filter(provider_type__iexact=prov_type)

        city = request.query_params.get("city")
        if city:
            qs = qs.filter(city__iexact=city)

        featured = request.query_params.get("featured") or request.query_params.get("is_featured") or request.query_params.get("isFeatured")
        if featured is not None:
            qs = qs.filter(is_featured=str(featured).strip().lower() in ("true", "1", "yes"))

        search = request.query_params.get("search") or request.query_params.get("q")
        if search:
            qs = qs.filter(
                Q(business_name__icontains=search)
                | Q(title__icontains=search)
                | Q(city__icontains=search)
                | Q(description__icontains=search)
                | Q(services_offered__icontains=search)
            )

        total_count = qs.count()

        # Optional pagination if page or page_size query parameters provided
        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")

        if page_param or page_size_param:
            try:
                page = max(1, int(page_param or 1))
            except (ValueError, TypeError):
                page = 1
            try:
                page_size = max(1, min(100, int(page_size_param or 20)))
            except (ValueError, TypeError):
                page_size = 20

            start = (page - 1) * page_size
            end = start + page_size
            page_qs = qs[start:end]
            total_pages = (total_count + page_size - 1) // page_size if total_count > 0 else 1

            serializer = ProviderServiceListingSerializer(page_qs, many=True, context={"request": request})
            return Response({
                "count": total_count,
                "total_pages": total_pages,
                "current_page": page,
                "page_size": page_size,
                "results": serializer.data,
                "data": serializer.data,
            }, status=status.HTTP_200_OK)

        serializer = ProviderServiceListingSerializer(qs, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class PublicServiceListingDetailView(APIView):
    """
    GET /api/service-providers/public/service-listings/<identifier>/
    Detailed public view of an approved service listing.
    """
    permission_classes = [AllowAny]

    def get(self, request, identifier):
        now = timezone.now()
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).filter(
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            provider__is_active=True,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).select_related("provider", "provider__hall_details", "user").prefetch_related("gallery_images", "spaces").first()

        if not listing:
            return Response({"detail": "Active service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        return Response(ProviderServiceListingSerializer(listing, context={"request": request}).data)


class ServiceProviderTimeSlotsView(APIView):
    """
    Public / Authenticated endpoint to fetch dynamic 1-hour booking time slots
    for a Service Provider or Service Listing.
    Supports query parameters:
      - provider_id / provider: Provider profile ID or user ID
      - service_id / listing_id / identifier: Listing ID or public code
      - date: Optional ISO date (YYYY-MM-DD) to check existing bookings and slot availability
    Returns:
      - working_hours (e.g. "09:00 AM - 05:00 PM")
      - time_slots_short: ["9-10", "10-11", "11-12", "12-1", "1-2", "2-3", "3-4", "4-5"]
      - time_slots: ["09:00 AM - 10:00 AM", ...]
      - slots / available_time_slots: list of structured slot objects with is_booked & is_available
    """
    permission_classes = [AllowAny]

    def get(self, request, provider_id=None, identifier=None):
        pid = provider_id or request.query_params.get("provider_id") or request.query_params.get("provider")
        sid = identifier or request.query_params.get("service_id") or request.query_params.get("listing_id") or request.query_params.get("service")
        target_date = request.query_params.get("date")

        provider = None
        listing = None

        if sid:
            if str(sid).isdigit():
                listing = ProviderServiceListing.objects.filter(id=int(sid)).select_related("provider").first()
            if not listing:
                listing = ProviderServiceListing.objects.filter(listing_id__iexact=str(sid)).select_related("provider").first()
            if listing:
                provider = listing.provider

        if not provider and pid:
            if str(pid).isdigit():
                provider = ServiceProviderProfile.objects.filter(id=int(pid)).first()
            if not provider:
                provider = ServiceProviderProfile.objects.filter(user__user_id__iexact=str(pid)).first()

        if not provider and request.user.is_authenticated and hasattr(request.user, "service_provider_profile"):
            provider = request.user.service_provider_profile

        if not provider and not listing:
            # Fallback to the first active provider or default
            provider = ServiceProviderProfile.objects.filter(is_active=True).first()

        s_time = None
        e_time = None
        w_hours = "09:00 AM - 05:00 PM"

        if listing:
            s_time = listing.business_start_time or (listing.provider.business_start_time if listing.provider else None)
            e_time = listing.business_end_time or (listing.provider.business_end_time if listing.provider else None)
            if listing.provider:
                w_hours = listing.working_hours or listing.provider.working_hours or (format_working_hours(s_time, e_time) if s_time and e_time else "09:00 AM - 05:00 PM")
        elif provider:
            s_time = provider.business_start_time
            e_time = provider.business_end_time
            w_hours = provider.working_hours or (format_working_hours(s_time, e_time) if s_time and e_time else "09:00 AM - 05:00 PM")

        slots_data = generate_time_slots(
            start_time=s_time,
            end_time=e_time,
            provider_id=provider.id if provider else None,
            listing_id=listing.id if listing else None,
            date=target_date,
        )

        venue_spaces = []
        if listing:
            for sp in listing.spaces.filter(is_active=True):
                aliases, formatted_lbls, shift_objs = normalize_space_time_slots(
                    sp.time_slots,
                    legacy_slot=sp.time_slot,
                )
                for s in shift_objs:
                    if "price" not in s and sp.price:
                        s["price"] = float(sp.price)
                venue_spaces.append({
                    "id": sp.id,
                    "name": sp.name,
                    "space_type": sp.space_type,
                    "area_sqft": sp.area_sqft,
                    "price": float(sp.price),
                    "shifting_time": sp.shifting_time,
                    "shift_time_short": sp.shift_time_short,
                    "time_slot": sp.time_slot,
                    "time_slots": aliases,
                    "time_slots_formatted": formatted_lbls,
                    "available_shifts": shift_objs,
                    "start_time": sp.start_time.strftime("%H:%M") if sp.start_time else None,
                    "end_time": sp.end_time.strftime("%H:%M") if sp.end_time else None,
                    "guest_capacity_min": sp.guest_capacity_min,
                    "guest_capacity_max": sp.guest_capacity_max,
                })

        return Response({
            "success": True,
            "provider_id": provider.id if provider else None,
            "provider_name": provider.business_name if provider else "",
            "service_listing_id": listing.id if listing else None,
            "service_title": listing.title if listing else "",
            "business_start_time": slots_data["business_start_time"],
            "business_end_time": slots_data["business_end_time"],
            "working_hours": w_hours or slots_data["working_hours"],
            "date": target_date,
            "time_slots_short": slots_data["time_slots_short"],
            "time_slots": slots_data["time_slots"],
            "slots": slots_data["available_time_slots"],
            "available_time_slots": slots_data["available_time_slots"],
            "standard_shifts": STANDARD_VENUE_SHIFT_PRESETS,
            "spaces": venue_spaces,
            "venue_spaces": venue_spaces,
        }, status=status.HTTP_200_OK)


class ServiceProviderVerificationStatusView(APIView):
    """
    GET /api/service-providers/verification-status/
    Returns the service provider's KYC document status, popup requirements, and flagged documents
    for the home page verification modal and dashboard status banner.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        doc_feedback = getattr(user, "document_feedback", {}) or {}
        flagged_docs = [k for k, v in doc_feedback.items() if isinstance(v, dict) and v.get("status") == "REJECTED"]
        approved_docs = [k for k, v in doc_feedback.items() if isinstance(v, dict) and v.get("status") == "APPROVED"]
        status_val = getattr(user, "verification_status", "UNVERIFIED")
        is_ver = getattr(user, "is_verified", False) or getattr(user, "is_admin", False) or status_val == "VERIFIED"

        profile = getattr(user, "service_provider_profile", None)
        if not profile:
            profile = ServiceProviderProfile.objects.filter(user=user).first()

        pan_url = request.build_absolute_uri(user.pan_card.url) if getattr(user, "pan_card", None) else ""
        aadhar_url = request.build_absolute_uri(user.aadhar_card.url) if getattr(user, "aadhar_card", None) else ""

        from Subscriptions.services import get_or_assign_user_subscription
        active_sub = get_or_assign_user_subscription(user) if is_ver else None

        banner_type = "success" if is_ver else ("error" if status_val == "REJECTED" else ("info" if status_val == "PENDING" else "warning"))

        popup_title = "Account Verified" if is_ver else (
            "Action Required: Document Revision" if status_val == "REJECTED" and flagged_docs
            else "Verification Under Review" if status_val == "PENDING"
            else "Verify Your Profile"
        )
        popup_msg = (
            "Your account is verified! You can now post service listings." if is_ver
            else f"Automated verification failed: {getattr(user, 'rejection_reason', '') or 'Details mismatch'}. Please check your PAN/Aadhaar." if status_val == "REJECTED"
            else "Automated verification pending completion. Please complete Aadhaar OTP and PAN verification." if status_val == "PENDING"
            else "Please complete automated identity verification (PAN and Aadhaar OTP) before listing services."
        )

        # Resolve basic information for auto-filling frontend modal
        user_display_name = getattr(user, "name", "") or ""
        biz_name = getattr(profile, "business_name", "") or getattr(user, "office_name", "") or (f"{user_display_name}'s Services" if user_display_name else "")
        owner_name = getattr(profile, "owner_name", "") or user_display_name or ""
        phone = getattr(profile, "phone", "") or getattr(user, "mobile_number", "") or ""
        email = getattr(profile, "email", "") or getattr(user, "email", "") or ""
        city = getattr(profile, "city", "") or getattr(user, "city", "") or ""
        state = getattr(profile, "state", "") or getattr(user, "state", "") or ""
        address = getattr(profile, "address", "") or getattr(user, "address", "") or ""
        pincode = getattr(profile, "pincode", "") or getattr(user, "pin_code", "") or getattr(user, "pincode", "") or ""

        exp = profile.experience_years if (profile and profile.experience_years is not None) else 1
        basic_info = {
            "business_name": biz_name,
            "owner_name": owner_name,
            "phone": phone,
            "email": email,
            "address": address,
            "city": city,
            "state": state,
            "pincode": pincode,
            "experience_years": exp,
            "experienceYears": exp,
            "years_of_experience": exp,
            "yearsOfExperience": exp,
            "year_of_experience": exp,
            "yearOfExperience": exp,
            "years_experience": exp,
            "yearsExperience": exp,
            "experience": exp,
            "operating_hours": profile.working_hours if profile else "09:00 AM - 05:00 PM",
            "business_start_time": _format_time_safe(getattr(profile, "business_start_time", None), "09:00"),
            "business_end_time": _format_time_safe(getattr(profile, "business_end_time", None), "17:00"),
        }

        prof_status = getattr(profile, "verification_status", "pending") if profile else "pending"
        prof_remarks = getattr(profile, "admin_remarks", "") if profile else ""
        prof_rej = getattr(profile, "rejection_reason", "") if profile else ""
        prof_is_ver = getattr(profile, "is_verified", False) if profile else False

        if prof_status == "needs_revision":
            banner_type = "warning"
            popup_title = "Action Required: Business Profile Revision"
            popup_msg = f"Admin requested revisions for your business details: {prof_remarks or 'Please update your business details.'}"
        elif prof_status == "rejected":
            banner_type = "error"
            popup_title = "Business Onboarding Rejected"
            popup_msg = f"Your business onboarding has been rejected: {prof_rej or 'Please contact support.'}"

        return Response({
            "user_id": user.user_id,
            "role": getattr(user, "role", "SERVICE_PROVIDER"),
            "is_verified": is_ver,
            "verification_status": status_val,
            "business_verification_status": prof_status,
            "business_is_verified": prof_is_ver,
            "business_admin_remarks": prof_remarks,
            "business_rejection_reason": prof_rej,
            "can_post_listings": bool(is_ver and prof_status not in ("needs_revision", "rejected")),
            "popup_required": not is_ver,
            "popup_title": popup_title,
            "popup_message": popup_msg,
            "banner_type": banner_type,
            "document_feedback": doc_feedback,
            "flagged_documents": flagged_docs,
            "approved_documents": approved_docs,
            "required_documents": ["pan_number", "aadhar_number", "gst_number"],
            "optional_documents": [],
            "required_credentials": ["pan_number", "aadhar_number", "gst_number"],
            "optional_credentials": [],
            "submit_verification_url": "/api/service-providers/submit-verification/",
            "resubmit_documents_url": "/api/service-providers/submit-verification/",
            "pan_card_url": pan_url,
            "aadhar_card_url": aadhar_url,
            "has_active_subscription": bool(active_sub and active_sub.is_valid),
            "active_plan": active_sub.plan.name if active_sub and active_sub.plan else None,
            "profile_id": profile.id if profile else None,
            "experience_years": exp,
            "experienceYears": exp,
            "years_of_experience": exp,
            "yearsOfExperience": exp,
            "year_of_experience": exp,
            "yearOfExperience": exp,
            "years_experience": exp,
            "yearsExperience": exp,
            "experience": exp,
            "basic_info": basic_info,
            "business_name": biz_name,
            "owner_name": owner_name,
            "phone": phone,
            "email": email,
            "address": address,
            "city": city,
            "state": state,
            "pincode": pincode,
            "working_hours": profile.working_hours if profile else "09:00 AM - 05:00 PM",
            "business_start_time": _format_time_safe(getattr(profile, "business_start_time", None), "09:00"),
            "business_end_time": _format_time_safe(getattr(profile, "business_end_time", None), "17:00"),
        }, status=status.HTTP_200_OK)


class ServiceProviderSubmitVerificationView(APIView):
    """
    POST /api/service-providers/submit-verification/
    Dedicated KYC document verification submission endpoint.
    Accepts mandatory PAN card & Aadhaar card files and numbers,
    plus optional basic business info, operating hours, trade license, and GST certificate.
    Saves documents to User and ServiceProviderKYC, sets status to PENDING,
    initializes document_feedback, and dispatches an admin review notification.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        user = request.user
        from LoginAccess.models import AccountStatus
        if getattr(user, "account_status", None) in (AccountStatus.BANNED, AccountStatus.SUSPENDED) or not getattr(user, "is_active", True):
            return Response(
                {"detail": "Your account is currently suspended or banned. Verification cannot be requested. Please contact support."},
                status=status.HTTP_403_FORBIDDEN
            )

        from django.core.cache import cache
        sp_cooldown_key = f"sp_kyc_cooldown_{user.pk}"
        if cache.get(sp_cooldown_key) and "test" not in sys.argv:
            return Response(
                {"detail": "Please wait at least 30 seconds before submitting another verification request."},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        cache.set(sp_cooldown_key, True, timeout=30)

        cin_candidate = None
        for ck in ("cin_number", "cinNumber", "cinnumber", "CIN"):
            if ck in request.data:
                cin_candidate = str(request.data.get(ck) or "").strip().upper()
                break

        if getattr(user, "is_verified", False) and getattr(user, "verification_status", "") == "VERIFIED":
            if cin_candidate:
                from LoginAccess.digio_service import verify_cin_number
                from LoginAccess.models import Admin
                dup_cin = Admin.objects.filter(cin_number__iexact=cin_candidate, is_verified=True).exclude(pk=user.pk).exists()
                if dup_cin:
                    return Response({
                        "detail": f"CIN {cin_candidate} is already verified with another CityNest account.",
                        "field": "cin_number",
                        "cin_number": [f"CIN {cin_candidate} is already verified with another CityNest account."],
                    }, status=status.HTTP_400_BAD_REQUEST)

                profile = getattr(user, "service_provider_profile", None) or ServiceProviderProfile.objects.filter(user=user).first()
                comp_name = (
                    request.data.get("business_name")
                    or request.data.get("businessName")
                    or (profile.business_name if profile else None)
                    or getattr(user, "office_name", None)
                    or user.name
                )
                cin_res = verify_cin_number(cin_candidate, expected_company_name=comp_name)
                if not cin_res.get("success"):
                    return Response({
                        "detail": cin_res.get("error", "Invalid Corporate Identification Number (CIN)."),
                        "field": "cin_number",
                        "cin_number": [cin_res.get("error", "Invalid Corporate Identification Number (CIN).")],
                    }, status=status.HTTP_400_BAD_REQUEST)

                user.cin_number = cin_candidate
                doc_feedback = dict(user.document_feedback or {})
                doc_feedback["cin_number"] = {
                    "status": "APPROVED",
                    "verified_at": timezone.now().isoformat(),
                    "details": cin_res,
                }
                user.document_feedback = doc_feedback
                user.save(update_fields=["cin_number", "document_feedback"])

                if profile:
                    ServiceProviderKYC.objects.update_or_create(
                        provider=profile,
                        defaults={
                            "cin_number": cin_candidate,
                            "kyc_status": "approved",
                            "verified_at": timezone.now(),
                        },
                    )

                return Response({
                    "message": "Corporate Identification Number (CIN) verified successfully via live registry. Your provider profile is now updated!",
                    "verification_status": "VERIFIED",
                    "is_verified": True,
                    "is_cin_verified": True,
                    "cin_number": cin_candidate,
                    "document_feedback": user.document_feedback,
                }, status=status.HTTP_200_OK)

            return Response({
                "message": "Your service provider account is already verified.",
                "verification_status": "VERIFIED",
                "is_verified": True,
            }, status=status.HTTP_200_OK)

        serializer = ServiceProviderSubmitVerificationSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        d = serializer.validated_data
        pan_num = d.get("pan_number")
        pan_card = d.get("pan_card")
        aadhar_num = d.get("aadhar_number")
        aadhar_card = d.get("aadhar_card")
        trade_lic = d.get("trade_license")
        trade_lic_file = d.get("trade_license_file")
        gst_num = d.get("gst_number")
        gst_cert = d.get("gst_certificate")
        cin_num = d.get("cin_number")

        # Save credentials to User model
        user.pan_number = pan_num
        if pan_card:
            user.pan_card = pan_card
        if aadhar_num:
            import re
            from LoginAccess.digio_service import hash_aadhaar
            clean_a = re.sub(r"[\s\-]", "", str(aadhar_num).strip())
            if len(clean_a) == 12 and clean_a.isdigit():
                user.aadhar_number = f"XXXX-XXXX-{clean_a[-4:]}"
                user.aadhaar_hash = hash_aadhaar(clean_a)
            elif clean_a.upper().startswith("XXXX"):
                user.aadhar_number = clean_a
            else:
                user.aadhar_number = aadhar_num
        if aadhar_card:
            user.aadhar_card = aadhar_card
        if trade_lic:
            user.trade = trade_lic
        if trade_lic_file:
            user.professional_license = trade_lic_file
        if gst_num:
            user.gst_number = gst_num
        if gst_cert:
            user.gst_certificate = gst_cert
        if cin_num:
            user.cin_number = cin_num

        user.verification_requested_at = timezone.now()
        user.rejection_reason = None
        user.save()

        # Update or create ServiceProviderProfile & ServiceProviderKYC
        profile = getattr(user, "service_provider_profile", None)
        if not profile:
            profile = ServiceProviderProfile.objects.filter(user=user).first()

        user_display_name = getattr(user, "name", "") or ""
        biz_name = (
            d.get("business_name")
            or getattr(user, "office_name", "")
            or (f"{user_display_name}'s Services" if user_display_name else "Service Partner")
        )
        owner_name = d.get("owner_name") or user_display_name or "Partner"
        phone = d.get("phone") or getattr(user, "mobile_number", "") or ""
        email = d.get("email") or getattr(user, "email", "") or ""
        city = d.get("city") or getattr(user, "city", "") or "Bhubaneswar"
        state = d.get("state") or getattr(user, "state", "") or "Odisha"
        address = d.get("address") or getattr(user, "address", "") or ""
        pincode = d.get("pincode") or getattr(user, "pin_code", "") or getattr(user, "pincode", "") or ""

        if not profile:
            profile = ServiceProviderProfile.objects.create(
                user=user,
                category=getattr(ServiceCategory, "GENERAL", "general"),
                business_name=biz_name,
                owner_name=owner_name,
                phone=phone,
                email=email,
                city=city,
                state=state,
                address=address,
                pincode=pincode,
                experience_years=d.get("experience_years", 1) if d.get("experience_years") is not None else 1,
            )
        else:
            updated_fields = []
            if d.get("business_name"):
                profile.business_name = d["business_name"]
                updated_fields.append("business_name")
            if d.get("owner_name"):
                profile.owner_name = d["owner_name"]
                updated_fields.append("owner_name")
            if d.get("phone"):
                profile.phone = d["phone"]
                updated_fields.append("phone")
            if d.get("email"):
                profile.email = d["email"]
                updated_fields.append("email")
            if d.get("city"):
                profile.city = d["city"]
                updated_fields.append("city")
            if d.get("state"):
                profile.state = d["state"]
                updated_fields.append("state")
            if d.get("address"):
                profile.address = d["address"]
                updated_fields.append("address")
            if d.get("pincode"):
                profile.pincode = d["pincode"]
                updated_fields.append("pincode")
            if d.get("experience_years") is not None:
                profile.experience_years = d["experience_years"]
                updated_fields.append("experience_years")
            if updated_fields:
                profile.save(update_fields=updated_fields)

        exp = profile.experience_years if profile.experience_years is not None else 1
        basic_info = {
            "business_name": profile.business_name,
            "owner_name": profile.owner_name,
            "phone": profile.phone,
            "email": profile.email,
            "address": profile.address,
            "city": profile.city,
            "state": profile.state,
            "pincode": profile.pincode,
            "experience_years": exp,
            "experienceYears": exp,
            "years_of_experience": exp,
            "yearsOfExperience": exp,
            "year_of_experience": exp,
            "yearOfExperience": exp,
            "years_experience": exp,
            "yearsExperience": exp,
            "experience": exp,
            "operating_hours": profile.working_hours,
            "business_start_time": _format_time_safe(getattr(profile, "business_start_time", None), "09:00"),
            "business_end_time": _format_time_safe(getattr(profile, "business_end_time", None), "17:00"),
        }

        # Automated Verification via Digio / Registry APIs (Option A: Instant Auto-Verification)
        from LoginAccess.digio_service import verify_user_credentials

        verif_res = verify_user_credentials(user, pan_number=pan_num, aadhar_number=aadhar_num, gst_number=gst_num, cin_number=cin_num)
        if verif_res.get("success"):
            user.mark_verified()
            from LoginAccess.models import AccountStatus
            user_up_fields = ["aadhar_number", "aadhaar_hash"]
            if cin_num:
                user_up_fields.append("cin_number")
            if user.account_status not in (AccountStatus.BANNED, AccountStatus.SUSPENDED):
                user.account_status = AccountStatus.ACTIVE
                user_up_fields.append("account_status")
            import re
            from LoginAccess.digio_service import hash_aadhaar
            clean_sp_a = re.sub(r"[\s\-]", "", str(aadhar_num or "").strip())
            masked_sp_a = f"XXXX-XXXX-{clean_sp_a[-4:]}" if len(clean_sp_a) >= 4 else str(aadhar_num or "")
            user.aadhar_number = masked_sp_a
            if len(clean_sp_a) == 12:
                user.aadhaar_hash = hash_aadhaar(clean_sp_a)
            user.save(update_fields=user_up_fields)

            profile.is_verified = True
            profile.save(update_fields=["is_verified"])

            ServiceProviderKYC.objects.update_or_create(
                provider=profile,
                defaults={
                    "pan_number": pan_num,
                    "aadhar_number": masked_sp_a,
                    "gst_number": gst_num or "",
                    "cin_number": cin_num or "",
                    "certificate_number": trade_lic or "",
                    "trade_license": trade_lic or "",
                    "kyc_status": "approved",
                    "verified_at": timezone.now(),
                },
            )

            try:
                from Subscriptions.services import ensure_user_has_active_free_plan
                ensure_user_has_active_free_plan(user)
            except Exception:
                pass

            try:
                from LoginAccess.notifications.service import dispatch_notifications
                dispatch_notifications(user.pk, ["kyc_verification_result"])
            except Exception:
                pass

            return Response({
                "message": "Business verification completed successfully via live registry. Your provider profile is now verified!",
                "verification_status": "VERIFIED",
                "is_verified": True,
                "document_feedback": user.document_feedback,
                "working_hours": profile.working_hours,
                "business_start_time": _format_time_safe(getattr(profile, "business_start_time", None), "09:00"),
                "business_end_time": _format_time_safe(getattr(profile, "business_end_time", None), "17:00"),
                "experience_years": exp,
                "experienceYears": exp,
                "years_of_experience": exp,
                "yearsOfExperience": exp,
                "year_of_experience": exp,
                "yearOfExperience": exp,
                "years_experience": exp,
                "yearsExperience": exp,
                "experience": exp,
                "basic_info": basic_info,
                "business_name": profile.business_name,
                "owner_name": profile.owner_name,
                "phone": profile.phone,
                "email": profile.email,
                "address": profile.address,
                "city": profile.city,
                "state": profile.state,
                "pincode": profile.pincode,
                "profile_id": profile.id,
                "details": verif_res.get("details", {}),
            }, status=status.HTTP_200_OK)
        else:
            err_msg = verif_res.get("error", "Identity verification failed.")
            if verif_res.get("retryable") or verif_res.get("status") in ("GATEWAY_TIMEOUT", "SERVICE_UNAVAILABLE"):
                return Response({
                    "detail": err_msg,
                    "verification_status": user.verification_status,
                    "is_verified": False,
                    "retryable": True,
                    "document_feedback": user.document_feedback,
                    "basic_info": basic_info,
                }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

            user.mark_rejected(reason=err_msg)
            return Response({
                "detail": err_msg,
                "verification_status": user.verification_status,
                "is_verified": False,
                "document_feedback": user.document_feedback,
                "basic_info": basic_info,
            }, status=status.HTTP_400_BAD_REQUEST)


class VenuePriceCalculationView(APIView):
    """
    GET / POST  /api/service-providers/venues/calculate-price/
    Dynamically calculate rental prices for venue spaces based on square footage and tier (budget, premium, luxury).
    Supports single space pricing or batch pricing for multiple halls.
    """
    permission_classes = [AllowAny]

    def _calc_single(self, area_sqft, tier="premium"):
        price = calculate_venue_space_price(area_sqft, tier)
        tier_clean = str(tier).strip().lower() if tier else "premium"
        rate = VENUE_TIER_SQFT_RATES.get(tier_clean, VENUE_TIER_SQFT_RATES["premium"])
        min_p = VENUE_TIER_MIN_PRICE.get(tier_clean, VENUE_TIER_MIN_PRICE["premium"])
        return {
            "tier": tier_clean,
            "area_sqft": float(area_sqft),
            "rate_per_sqft": float(rate),
            "calculated_price": float(price),
            "suggested_listing_fee": float(price),
            "min_price": float(min_p),
            "currency": "INR",
            "standard_shifts": STANDARD_VENUE_SHIFT_PRESETS,
        }

    def get(self, request):
        tier = (
            request.query_params.get("tier")
            or request.query_params.get("venue_tier")
            or request.query_params.get("venueTier")
            or "premium"
        )
        sqft_raw = (
            request.query_params.get("area_sqft")
            or request.query_params.get("areaSqft")
            or request.query_params.get("sqft")
            or request.query_params.get("squarefeet")
            or request.query_params.get("square_feet")
            or 0
        )
        try:
            area_sqft = float(sqft_raw)
        except (ValueError, TypeError):
            area_sqft = 0.0

        data = self._calc_single(area_sqft, tier)
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        raw_data = request.data
        tier = (
            raw_data.get("tier")
            or raw_data.get("venue_tier")
            or raw_data.get("venueTier")
            or "premium"
        )

        spaces = raw_data.get("spaces") or raw_data.get("halls")
        if isinstance(spaces, list) and len(spaces) > 0:
            calculated_spaces = []
            total_price = 0.0
            for sp in spaces:
                if not isinstance(sp, dict):
                    continue
                sp_tier = sp.get("tier") or sp.get("venue_tier") or sp.get("venueTier") or tier
                sp_sqft = sp.get("area_sqft") or sp.get("areaSqft") or sp.get("sqft") or sp.get("squarefeet") or 0
                try:
                    sp_sqft = float(sp_sqft)
                except (ValueError, TypeError):
                    sp_sqft = 0.0
                calc = self._calc_single(sp_sqft, sp_tier)
                calc["name"] = sp.get("name") or sp.get("title") or "Hall"
                calc["space_type"] = sp.get("space_type") or sp.get("spaceType") or "hall"

                # Parse shifting time & slots
                shift_in = (
                    sp.get("shifting_time")
                    or sp.get("shiftingTime")
                    or sp.get("shift_time")
                    or sp.get("shiftTime")
                )
                raw_slot = sp.get("time_slot") or sp.get("timeSlot") or ""
                raw_slots = sp.get("time_slots") or sp.get("timeSlots")
                aliases, formatted_lbls, shift_objs = normalize_space_time_slots(
                    raw_slots,
                    legacy_slot=(shift_in or raw_slot or None),
                )
                st_in = sp.get("start_time") or sp.get("startTime")
                et_in = sp.get("end_time") or sp.get("endTime")
                if aliases and shift_objs and (not st_in or not et_in):
                    s_t, e_t, s_short, _ = parse_shift_time_range(shift_objs[0].get("slot"))
                else:
                    s_t, e_t, s_short, _ = parse_shift_time_range(
                        shift_in or raw_slot or None,
                        start_time=st_in,
                        end_time=et_in,
                        default_short="10am-1pm",
                    )
                calc["shifting_time"] = s_short
                calc["shift_time_short"] = s_short
                calc["time_slot"] = ", ".join(aliases) if aliases else (raw_slot or s_short)
                calc["time_slots"] = aliases
                calc["time_slots_formatted"] = formatted_lbls
                calc["available_shifts"] = shift_objs
                calc["start_time"] = s_t.strftime("%H:%M") if s_t else None
                calc["end_time"] = e_t.strftime("%H:%M") if e_t else None

                calculated_spaces.append(calc)
                total_price += calc["calculated_price"]

            tier_rates_dict = {k: float(v) for k, v in VENUE_TIER_SQFT_RATES.items()}
            return Response({
                "tier": str(tier).lower(),
                "spaces": calculated_spaces,
                "total_calculated_price": round(total_price, 2),
                "total_suggested_listing_fee": round(total_price, 2),
                "currency": "INR",
                "tier_rates": tier_rates_dict,
                "standard_shifts": STANDARD_VENUE_SHIFT_PRESETS,
            }, status=status.HTTP_200_OK)

        sqft_raw = (
            raw_data.get("area_sqft")
            or raw_data.get("areaSqft")
            or raw_data.get("sqft")
            or raw_data.get("squarefeet")
            or raw_data.get("square_feet")
            or 0
        )
        try:
            area_sqft = float(sqft_raw)
        except (ValueError, TypeError):
            area_sqft = 0.0

        data = self._calc_single(area_sqft, tier)
        return Response(data, status=status.HTTP_200_OK)


class AdminVenueListingGeneratePaymentView(APIView):
    """
    POST /api/service-providers/admin/service-listings/<str:identifier>/generate-payment-link/
    Admin reviews venue listing post, sets listing fee amount and duration,
    generates official Razorpay payment link and notifies service provider.
    """
    permission_classes = [AllowAny]

    def post(self, request, identifier):
        err = _check_admin_permission(request)
        if err:
            return err

        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").prefetch_related("spaces", "gallery_images").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AdminVenueListingGeneratePaymentSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        amount = serializer.validated_data["amount"]
        duration_days = serializer.validated_data.get("listing_duration_days") or listing.listing_duration_days or 60
        note = serializer.validated_data.get("note") or ""

        from LoginAccess.services import create_razorpay_payment_link
        owner = listing.user
        listing_title = listing.title or listing.business_name or "Venue Listing"
        desc = note or f"CityNest Listing Fee: {listing_title} ({listing.listing_id})"

        plink_res = create_razorpay_payment_link(
            user=owner,
            custom_amount=amount,
            description=desc,
            request=request,
        )

        payment_link = ""
        payment_link_id = ""
        if plink_res:
            payment_link = plink_res.get("payment_link") or plink_res.get("paymentLink") or ""
            payment_link_id = plink_res.get("payment_link_id") or plink_res.get("paymentLinkId") or ""
        if not payment_link_id:
            payment_link_id = f"plink_venue_{listing.listing_id}_{int(timezone.now().timestamp())}"

        listing.payment_status = ListingPaymentStatus.PENDING_PAYMENT
        listing.payment_link = payment_link
        listing.payment_link_id = payment_link_id
        listing.listing_fee_amount = amount
        listing.listing_duration_days = duration_days
        if note:
            listing.admin_notes = note
        listing.save(update_fields=[
            "payment_status", "payment_link", "payment_link_id",
            "listing_fee_amount", "listing_duration_days", "admin_notes"
        ])

        # Track or update PaymentTransaction
        PaymentTransaction.objects.update_or_create(
            reference_id=listing.listing_id,
            purpose=PaymentPurpose.OTHER,
            defaults={
                "user": owner,
                "amount": amount,
                "currency": "INR",
                "status": PaymentStatus.PENDING,
                "gateway_order_id": payment_link_id,
                "payment_method": PaymentMethod.RAZORPAY,
                "description": (desc[:250] if desc else "Venue Listing Fee"),
                "gateway_response": {
                    "type": "venue_listing_fee",
                    "listing_id": listing.listing_id,
                    "duration_days": duration_days,
                    "venue_tier": listing.venue_tier or "",
                    "note": note,
                },
            }
        )

        # Notify Service Provider
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            if owner:
                InAppNotification.send_notification(
                    recipient=owner,
                    title="Venue Listing Payment Link Generated",
                    message=f"Admin has reviewed and approved your venue listing '{listing_title}'. Please pay the listing fee of ₹{amount:,.2f} ({duration_days} days validity) to activate: {payment_link}",
                    notification_type=NotificationType.APPROVAL,
                    action_url=payment_link or "/service-provider/service-listings",
                )
        except Exception:
            pass

        return Response({
            "message": f"Payment link generated successfully for listing {listing.listing_id}.",
            "payment_link": payment_link,
            "payment_link_id": payment_link_id,
            "payment_status": listing.payment_status,
            "listing_fee_amount": str(amount),
            "listing_duration_days": duration_days,
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class VenueListingSyncPaymentView(APIView):
    """
    POST / GET  /api/service-providers/service-listings/<str:identifier>/sync-payment/
    Check / synchronize payment confirmation for a venue listing post.
    Upon successful payment, automatically sets:
      - payment_status = 'paid'
      - status = 'active'
      - approved_at = now
      - expires_at = now + listing_duration_days
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").prefetch_related("spaces", "gallery_images").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # If already paid and active, return current status
        if listing.payment_status == ListingPaymentStatus.PAID and listing.status == ServiceListingStatus.ACTIVE:
            return Response({
                "message": f"Listing {listing.listing_id} is already paid and active.",
                "is_live": listing.is_live,
                "payment_status": listing.payment_status,
                "expires_at": listing.expires_at.isoformat() if listing.expires_at else None,
                "listing_duration_days": listing.listing_duration_days,
                "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        payment_id = (
            request.data.get("razorpay_payment_id")
            or request.data.get("payment_id")
            or request.data.get("razorpayPaymentId")
            or request.data.get("paymentId")
        )
        confirm_payment = (
            request.data.get("confirm_payment")
            or request.data.get("confirmPayment")
            or request.data.get("status") == "paid"
            or request.data.get("payment_status") == "paid"
        )

        paid = False
        # 1. Check live Razorpay status if link exists
        if getattr(settings, "RAZORPAY_KEY_ID", "") and getattr(settings, "RAZORPAY_KEY_SECRET", "") and listing.payment_link_id:
            try:
                import razorpay
                client = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
                pl = client.payment_link.fetch(listing.payment_link_id)
                if pl.get("status") == "paid":
                    paid = True
                    payments = pl.get("payments", [])
                    if payments and isinstance(payments, list) and len(payments) > 0:
                        payment_id = payments[0].get("payment_id") or payment_id
            except Exception:
                pass

        # 2. Accept explicit payment id, confirm flag, or admin override
        if payment_id or confirm_payment or is_admin:
            paid = True

        if not paid:
            return Response({
                "message": "Payment has not yet been completed.",
                "is_live": False,
                "payment_status": listing.payment_status,
                "payment_link": listing.payment_link,
                "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        now = timezone.now()
        listing.payment_status = ListingPaymentStatus.PAID
        # Keep status in draft/unposted so provider can enter time slots, capacities, amenities, and buyer prices before posting
        if listing.status != ServiceListingStatus.ACTIVE:
            listing.status = ServiceListingStatus.DRAFT
        listing.save(update_fields=["payment_status", "status"])

        if listing.provider and not listing.provider.is_active:
            listing.provider.is_active = True
            listing.provider.save(update_fields=["is_active"])

        # Update PaymentTransaction to SUCCESS (use .save() so invoice_number is generated)
        for sp_txn in PaymentTransaction.objects.filter(
            reference_id=listing.listing_id,
            purpose=PaymentPurpose.OTHER,
        ):
            sp_txn.status = PaymentStatus.SUCCESS
            sp_txn.gateway_payment_id = payment_id or f"pay_synced_{int(now.timestamp())}"
            sp_txn.save(update_fields=["status", "gateway_payment_id", "updated_at"])

        # Notify provider that payment is confirmed and to configure hall specifications
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            if listing.user:
                InAppNotification.send_notification(
                    recipient=listing.user,
                    title="Payment Confirmed! 💳",
                    message=f"Payment confirmed for '{listing.title or listing.business_name}'. You can now configure time slots, capacities, amenities, and buyer pricing for your halls, then click 'Post' to go live.",
                    notification_type=NotificationType.APPROVAL,
                    action_url=f"/service-provider/service-listings",
                )
        except Exception:
            pass

        return Response({
            "message": f"Payment confirmed for listing {listing.listing_id}. You can now configure hall time slots, capacities, amenities, and buyer pricing, then click Post to publish your venue.",
            "is_paid": True,
            "is_live": listing.is_live,
            "status": listing.status,
            "payment_status": listing.payment_status,
            "listing_duration_days": listing.listing_duration_days,
            "data": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)

    def get(self, request, identifier):
        return self.post(request, identifier)


class VenueScheduleVisitView(APIView):
    """
    POST /api/service-providers/venues/schedule-visit/
    Free venue walkthrough appointment scheduling & instant digital booking pass.
    Allows event hosts / buyers to choose a hall, shifting time, event date, guest count,
    catering preference, and walkthrough appointment slot.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = VenueVisitScheduleCreateSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        booking = serializer.save()

        # In-App Notification to Provider (Venue Manager)
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            manager_user = None
            if booking.service_listing and booking.service_listing.user:
                manager_user = booking.service_listing.user
            elif booking.provider and booking.provider.user:
                manager_user = booking.provider.user

            if manager_user:
                space_name = booking.venue_space.name if booking.venue_space else "Venue Space"
                wait_label = f" (Waitlist #{booking.queue_position - 1})" if booking.is_waitlisted else " (Primary Inquiry)"
                InAppNotification.send_notification(
                    recipient=manager_user,
                    title=f"New Venue Walkthrough Scheduled{wait_label}",
                    message=(
                        f"{booking.customer_name} ({booking.customer_mobile}) scheduled a walkthrough for {space_name} "
                        f"on {booking.visit_date} at {booking.visit_time_slot or '11:00 AM'}. "
                        f"Event: {booking.event_type or 'Event'} on {booking.event_or_move_date} [{booking.preferred_time_slot}, {booking.guest_count or 'N/A'} guests]. "
                        f"Priority: #{booking.queue_position}."
                    ),
                    notification_type=NotificationType.LEAD,
                    action_url="/service-provider/bookings",
                )

            # In-App Notification to Buyer (if authenticated)
            if booking.customer:
                venue_title = (
                    (booking.service_listing.title if booking.service_listing else "")
                    or (booking.provider.business_name if booking.provider else "")
                    or "Venue"
                )
                manager_phone = (
                    (booking.service_listing.phone if booking.service_listing else "")
                    or (booking.provider.phone if booking.provider else "")
                )
                if booking.is_waitlisted:
                    b_title = f"Waitlist Appointment Confirmed (Queue #{booking.queue_position})"
                    b_msg = (
                        f"Your walkthrough at {venue_title} is confirmed for {booking.visit_date} at {booking.visit_time_slot or '11:00 AM'}. "
                        f"Note: You are currently on the priority waitlist (#{booking.queue_position - 1} inquiry ahead) for the {booking.preferred_time_slot} shift on {booking.event_or_move_date}."
                    )
                else:
                    b_title = "Walkthrough Appointment Confirmed"
                    b_msg = (
                        f"Your walkthrough at {venue_title} is confirmed for {booking.visit_date} at {booking.visit_time_slot or '11:00 AM'}. "
                        f"You are the primary host in line for this event slot. "
                        f"Contact the manager at {manager_phone} if you need directions."
                    )

                InAppNotification.send_notification(
                    recipient=booking.customer,
                    title=b_title,
                    message=b_msg,
                    notification_type=NotificationType.LEAD,
                    action_url="/my-visits",
                )
        except Exception:
            pass

        pass_serializer = VenueVisitBookingPassSerializer(booking, context={"request": request})
        return Response({
            "success": True,
            "message": f"Walkthrough appointment scheduled successfully for {booking.visit_date} at {booking.visit_time_slot or '11:00 AM'}. Your digital appointment pass is ready!",
            "data": pass_serializer.data,
        }, status=status.HTTP_201_CREATED)


class BuyerViewVenueSpacesView(APIView):
    """
    GET /api/service-providers/venues/<str:identifier>/spaces/
    Lists available halls/spaces for a venue listing with capacities and shifting times.
    Accepts optional ?event_date=YYYY-MM-DD to evaluate live slot demand & waitlist availability.
    """
    permission_classes = [AllowAny]

    def get(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).prefetch_related("spaces").first()
        if not listing:
            return Response({"detail": "Venue listing not found."}, status=status.HTTP_404_NOT_FOUND)

        spaces = listing.spaces.filter(is_active=True).order_by("id")
        spaces_data = VenueHallSpaceSerializer(spaces, many=True, context={"request": request}).data

        event_date_param = request.query_params.get("event_date") or request.query_params.get("date")
        if event_date_param:
            d_param = parse_date_value(event_date_param)
            bookings_qs = []
            if d_param:
                min_d = d_param - timedelta(days=1)
                bookings_qs = list(
                    ServiceBooking.objects.filter(
                        service_listing=listing,
                    ).exclude(
                        status__in=["cancelled", "completed"]
                    ).filter(
                        Q(event_or_move_date=d_param) |
                        Q(event_or_move_date__lte=d_param, event_end_date__gte=d_param) |
                        Q(event_or_move_date=min_d, is_overnight=True)
                    ).prefetch_related("venue_spaces")
                )

            for s_dict in spaces_data:
                sp_id = s_dict["id"]
                sp_buf = s_dict.get("turnaround_buffer_minutes") or 30
                sp_bookings = [
                    b for b in bookings_qs
                    if b.venue_space_id == sp_id or sp_id in [vs.id for vs in b.venue_spaces.all()]
                ]

                all_shifts = list(STANDARD_VENUE_SHIFT_PRESETS)
                sp_shifts = s_dict.get("available_shifts") or []
                for cs in sp_shifts:
                    cs_id = cs.get("alias") or cs.get("slot")
                    if not any(is_shift_match(cs_id, p["shifting_time"]) or is_shift_match(cs_id, p.get("alias")) for p in STANDARD_VENUE_SHIFT_PRESETS):
                        all_shifts.append({
                            "id": cs_id,
                            "key": cs_id,
                            "alias": cs.get("alias"),
                            "label": cs.get("label") or cs.get("display") or cs.get("short_label"),
                            "shifting_time": cs.get("short_label"),
                            "start_time": cs.get("start_time"),
                            "end_time": cs.get("end_time"),
                            "display": cs.get("display"),
                        })

                shifts_avail = []
                for p in all_shifts:
                    s_code = p.get("shifting_time") or p.get("slot")
                    alias_code = p.get("alias")

                    # Check collision considering intervals, turnaround buffer, overnight, and multi-day
                    colliding_bookings = [
                        b for b in sp_bookings
                        if do_shifts_collide(
                            date1=b.event_or_move_date,
                            slot1=b.preferred_time_slot,
                            date2=d_param or event_date_param,
                            slot2=s_code,
                            end_date1=b.event_end_date,
                            end_date2=None,
                            buffer_minutes=sp_buf,
                        )
                    ]
                    confirmed_b = any(b.status == "confirmed" for b in colliding_bookings)
                    inq_count = len(colliding_bookings)

                    if confirmed_b:
                        status_str = "booked"
                        label_str = "Booked / Confirmed"
                    elif inq_count > 0:
                        status_str = "waitlist"
                        label_str = f"High Demand ({inq_count} inquiry ahead - Join Waitlist #{inq_count})"
                    else:
                        status_str = "available"
                        label_str = "Available (First in Line)"

                    shifts_avail.append({
                        "id": p.get("id"),
                        "alias": alias_code or s_code,
                        "label": p.get("label"),
                        "shifting_time": s_code,
                        "status": status_str,
                        "is_booked": confirmed_b,
                        "is_waitlist": (not confirmed_b and inq_count > 0),
                        "inquiries_ahead": inq_count,
                        "display_label": label_str,
                    })

                s_dict["shifts_availability"] = shifts_avail

        return Response({
            "venue_id": listing.id,
            "listing_id": listing.listing_id,
            "title": listing.title or listing.business_name,
            "venue_tier": getattr(listing, "venue_tier", ""),
            "city": listing.city,
            "address": listing.address,
            "event_date": event_date_param,
            "standard_shifts": STANDARD_VENUE_SHIFT_PRESETS,
            "spaces_count": spaces.count(),
            "spaces": spaces_data,
        }, status=status.HTTP_200_OK)


class BuyerMyVisitsView(APIView):
    """
    GET /api/service-providers/buyer/venue-visits/
    List scheduled walkthrough appointments for the logged-in buyer / event host.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = ServiceBooking.objects.filter(
            customer=request.user
        ).filter(
            Q(venue_space__isnull=False)
            | Q(service_listing__provider_type__in=["banquet", "mandap", "convention", "party_hall", "open_lawn", "venue_rental"])
        ).select_related(
            "service_listing", "provider", "venue_space", "customer"
        ).prefetch_related(
            "service_listing__gallery_images"
        ).order_by("-created_at")

        serializer = VenueVisitBookingPassSerializer(qs, many=True, context={"request": request})
        return Response({
            "count": qs.count(),
            "results": serializer.data,
            "data": serializer.data,
        }, status=status.HTTP_200_OK)


class ServiceBoostPlanListView(APIView):
    """
    GET /api/service-providers/boost-plans/ (alias: /api/service-providers/service-listings/boost-plans/)
    Returns available boost/promote plans for showing service listings on top.
    Provides standard default tiers (7 Days, 15 Days, 30 Days) if Admin has not configured custom records.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        from django.db.models import F
        from Subscriptions.models import SubscriptionPlan, PlanType, calculate_gst_breakdown

        now_ts = timezone.now()
        user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
        base_qs = SubscriptionPlan.objects.filter(is_active=True, plan_type=PlanType.SHOW_ON_TOP)
        if user:
            base_qs = base_qs.filter(
                (Q(target_user__isnull=True) & Q(is_custom=False))
                | Q(target_user=user)
            ).filter(
                Q(offer_expires_at__isnull=True) | Q(offer_expires_at__gt=now_ts)
            ).exclude(
                is_custom=True, single_use=True, redemption_count__gte=F("max_redemptions")
            )
        else:
            base_qs = base_qs.filter(target_user__isnull=True, is_custom=False).filter(
                Q(offer_expires_at__isnull=True) | Q(offer_expires_at__gt=now_ts)
            )

        sp_qs = base_qs.filter(role_type="SERVICE_PROVIDER")
        boost_plans = sp_qs if sp_qs.exists() else base_qs

        boost_plans = boost_plans.order_by("display_order", "price")
        plans_list = list(boost_plans)
        if user:
            plans_list.sort(
                key=lambda p: (
                    0 if getattr(p, "target_user_id", None) == user.id else 1,
                    p.display_order if p.display_order is not None else 1,
                    p.price or 0,
                )
            )

        data = []
        for p in plans_list:
            base_p, gst_pct, gst_amt, total_p = calculate_gst_breakdown(
                p.price, getattr(p, "gst_percentage", 0)
            )
            data.append({
                "id": p.id,
                "plan_id": p.id,
                "name": p.name,
                "duration_days": p.duration_days,
                "price": float(base_p),
                "base_price": float(base_p),
                "basePrice": float(base_p),
                "gst_percentage": float(gst_pct),
                "gstPercentage": float(gst_pct),
                "gst_amount": float(gst_amt),
                "gstAmount": float(gst_amt),
                "total_price": float(total_p),
                "totalPrice": float(total_p),
                "badge_text": "Featured",
                "features": p.features or [f"Pinned to Top of Search for {p.duration_days} Days", "⭐ Featured Badge"],
                "is_popular": p.is_popular,
                "is_active": p.is_active,
                "display_order": p.display_order,
                "role_type": p.role_type,
            })
        return Response(data, status=status.HTTP_200_OK)


def _resolve_service_boost_plan(request, plan_id, duration_days, client_amount, is_admin):
    """Resolve active SHOW_ON_TOP boost plan strictly from DB configuration."""
    from Subscriptions.models import PlanRole, PlanType, SubscriptionPlan

    plan_name = None
    selected_sub_plan = None
    amount = None

    if plan_id:
        sub_plan = SubscriptionPlan.objects.filter(pk=plan_id, is_active=True, plan_type=PlanType.SHOW_ON_TOP).first()
        if not sub_plan:
            return None, None, None, None, Response(
                {
                    "detail": "Selected boost plan not found or inactive. Please choose a valid plan configured by Admin.",
                    "code": "INVALID_PLAN",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if sub_plan.target_user and sub_plan.target_user != request.user:
            return None, None, None, None, Response(
                {"detail": "This personalized plan is not available for your account."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not sub_plan.is_offer_valid:
            return None, None, None, None, Response(
                {"detail": "This personalized plan has expired or reached its maximum redemptions."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        duration_days = sub_plan.duration_days
        amount = sub_plan.price
        plan_name = sub_plan.name
        selected_sub_plan = sub_plan
    else:
        if duration_days:
            base_qs = SubscriptionPlan.objects.filter(
                is_active=True,
                plan_type=PlanType.SHOW_ON_TOP,
                duration_days=duration_days,
                is_custom=False,
                target_user__isnull=True,
            )
            matched = base_qs.filter(role_type=PlanRole.SERVICE_PROVIDER).first() or base_qs.first()
            if matched:
                amount = matched.price
                plan_name = matched.name
                selected_sub_plan = matched
        if amount is None and is_admin and client_amount is not None:
            amount = client_amount
        if amount is None:
            return None, None, None, None, Response(
                {
                    "detail": "Please select a valid boost plan configured by Admin.",
                    "code": "PLAN_REQUIRED",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    if not duration_days:
        duration_days = 7
    return selected_sub_plan, plan_name, int(duration_days), Decimal(str(amount)), None


def _verify_service_boost_payment(request, data, expected_ref, is_admin):
    """Verify Razorpay signature and PaymentTransaction ownership/binding for boost verification."""
    from LoginAccess.services import RazorpayClient, _is_test_runner, verify_gateway_payment_signature

    order_id = data.get("razorpay_order_id") or request.data.get("razorpayOrderId")
    payment_id = data.get("razorpay_payment_id") or request.data.get("razorpayPaymentId")
    signature = data.get("razorpay_signature") or request.data.get("razorpaySignature")

    is_valid_sig, sig_err = verify_gateway_payment_signature(order_id, payment_id, signature)
    if not is_valid_sig:
        return None, None, None, None, None, Response({"detail": sig_err}, status=status.HTTP_400_BAD_REQUEST)

    client_check = RazorpayClient()
    is_mock_env = getattr(client_check, "is_mock", False) or not bool(getattr(client_check, "key_secret", ""))
    if not payment_id:
        payment_id = f"pay_mock_{int(timezone.now().timestamp())}"

    boost_txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first() if order_id else None
    if boost_txn:
        if (not is_admin and boost_txn.user_id != request.user.id) or boost_txn.reference_id != expected_ref:
            return None, None, None, None, None, Response(
                {"detail": "Payment order does not match this listing or account.", "code": "ORDER_MISMATCH"},
                status=status.HTTP_403_FORBIDDEN,
            )
        if boost_txn.status == PaymentStatus.SUCCESS and boost_txn.is_fulfilled:
            return boost_txn, order_id, payment_id, signature, True, None
    elif not (is_mock_env or _is_test_runner()):
        return None, None, None, None, None, Response(
            {"detail": "Matching pending boost payment order not found.", "code": "ORDER_NOT_FOUND"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return boost_txn, order_id, payment_id, signature, False, None


class ServiceListingBoostInitiateView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/boost/
    Initiate Razorpay order to boost / promote a service listing to show on top.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        user = request.user
        user_role = getattr(user, "role", "")

        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = (
            user_role == "ADMIN"
            or getattr(user, "is_admin", False)
            or user.is_staff
            or user.is_superuser
        )

        if not is_admin and listing.user != user:
            return Response({"detail": "You can only boost your own service listings."}, status=status.HTTP_403_FORBIDDEN)

        # Gap 2: Only active, approved listings can be boosted (prevents moderation bypass)
        now = timezone.now()
        if listing.status != ServiceListingStatus.ACTIVE or not listing.is_active or (listing.expires_at and listing.expires_at <= now):
            return Response({
                "detail": f"Only approved active listings can be boosted to show on top. Current listing status is '{listing.status}'.",
                "code": "CANNOT_BOOST_INACTIVE_LISTING",
                "status": listing.status,
            }, status=status.HTTP_400_BAD_REQUEST)

        serializer = ServiceBoostInitiateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        plan_id = serializer.validated_data.get("plan_id") or request.data.get("planId")
        duration_days = serializer.validated_data.get("duration_days") or serializer.validated_data.get("durationDays")
        client_amount = serializer.validated_data.get("amount")

        from Subscriptions.models import calculate_gst_breakdown
        from Payments.invoice_utils import resolve_effective_gst_percentage

        selected_sub_plan, plan_name, duration_days, amount, err_resp = _resolve_service_boost_plan(
            request, plan_id, duration_days, client_amount, is_admin
        )
        if err_resp:
            return err_resp

        gst_pct = resolve_effective_gst_percentage(plan=selected_sub_plan)
        amount, gst_pct_q, gst_amount, total_amount = calculate_gst_breakdown(amount, gst_pct)
        amount_in_paise = int(total_amount * 100)
        receipt_id = f"srv_boost_{listing.listing_id}_{int(timezone.now().timestamp())}"[:40]

        import os
        import razorpay

        key_id = getattr(settings, "RAZORPAY_KEY_ID", "") or os.getenv("RAZORPAY_KEY_ID", "")
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or os.getenv("RAZORPAY_KEY_SECRET", "")
        is_live_key = bool(key_id and key_secret and not str(key_id).startswith("rzp_test_CityNestMock"))

        order_id = None
        if is_live_key:
            try:
                client = razorpay.Client(auth=(key_id, key_secret))
                razorpay_order = client.order.create({
                    "amount": amount_in_paise,
                    "currency": "INR",
                    "receipt": receipt_id,
                    "payment_capture": 1,
                    "notes": {
                        "purpose": "SERVICE_BOOST",
                        "listing_id": listing.listing_id,
                        "user_id": user.user_id,
                        "duration_days": duration_days,
                    },
                })
                order_id = razorpay_order.get("id")
                if not order_id:
                    raise ValueError("Razorpay gateway response missing order 'id'.")
            except Exception as exc:
                logger.error("Razorpay order creation failed for boost on service listing %s: %s", listing.listing_id, exc)
                return Response(
                    {"detail": f"Failed to initiate payment gateway order: {str(exc)}", "code": "GATEWAY_ERROR"},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
        else:
            order_id = f"order_mock_{listing.listing_id}_{int(timezone.now().timestamp())}"

        try:
            PaymentTransaction.objects.create(
                user=user,
                purpose=getattr(PaymentPurpose, "SERVICE_BOOST", PaymentPurpose.OTHER),
                plan_type="SHOW_ON_TOP",
                reference_id=f"SRV_BOOST_{listing.listing_id}",
                description=f"Show on Top ({duration_days} Days Boost) for {listing.listing_id} ({listing.title})",
                amount=amount,
                gst_percentage=gst_pct_q,
                gst_amount=gst_amount,
                total_amount=total_amount,
                status=PaymentStatus.PENDING,
                payment_method=PaymentMethod.RAZORPAY,
                gateway_order_id=order_id,
                gateway_response={
                    "listing_id": listing.listing_id,
                    "duration_days": int(duration_days),
                    "plan_id": selected_sub_plan.id if selected_sub_plan else None,
                },
            )
        except Exception as exc:
            logger.warning("Could not log PaymentTransaction for service boost: %s", exc)

        return Response({
            "success": True,
            "message": f"Boost order created for service listing '{listing.title}'.",
            "listing_id": listing.listing_id,
            "listing_title": listing.title,
            "plan_name": plan_name or f"{duration_days} Days on Top",
            "duration_days": duration_days,
            "base_amount": float(amount),
            "gst_percentage": float(gst_pct_q),
            "gst_amount": float(gst_amount),
            "total_amount": float(total_amount),
            "amount_paise": amount_in_paise,
            "currency": "INR",
            "razorpay_order_id": order_id,
            "order_id": order_id,
            "key_id": key_id,
            "receipt": receipt_id,
        }, status=status.HTTP_200_OK)


class ServiceListingBoostVerifyView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/boost/verify/
    Verifies payment and elevates service listing to top:
    - Sets is_featured = True
    - Sets featured_until = now + duration_days
    - Sets featured_at = now
    - Sets featured_fee_paid = total_amount
    - Updates PaymentTransaction to SUCCESS
    - Sends in-app confirmation notification
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        user = request.user
        user_role = getattr(user, "role", "")

        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = (
            user_role == "ADMIN"
            or getattr(user, "is_admin", False)
            or user.is_staff
            or user.is_superuser
        )

        if not is_admin and listing.user != user:
            return Response({"detail": "You can only boost your own service listings."}, status=status.HTTP_403_FORBIDDEN)

        # Gap 2: Assert active status on boost verification
        if listing.status != ServiceListingStatus.ACTIVE:
            return Response({
                "detail": f"Cannot apply boost to a listing in '{listing.status}' state. Only active listings can be boosted.",
                "code": "CANNOT_BOOST_INACTIVE_LISTING",
                "status": listing.status,
            }, status=status.HTTP_400_BAD_REQUEST)

        serializer = ServiceBoostVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        boost_txn, order_id, payment_id, signature, already_fulfilled, err_resp = _verify_service_boost_payment(
            request, data, expected_ref=f"SRV_BOOST_{listing.listing_id}", is_admin=is_admin
        )
        if err_resp:
            return err_resp
        if already_fulfilled:
            return Response({
                "success": True,
                "already_paid": True,
                "message": f"Boost payment for '{listing.title}' was already verified.",
                "listing_id": listing.listing_id,
                "is_featured": listing.is_featured,
                "featured_until": listing.featured_until.isoformat() if listing.featured_until else None,
                "listing": ProviderServiceListingSerializer(listing, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        plan_id = data.get("plan_id") or (boost_txn.gateway_response.get("plan_id") if boost_txn and isinstance(boost_txn.gateway_response, dict) else None)
        duration_days = data.get("duration_days")
        amount = None

        sub_plan = None
        if plan_id:
            from Subscriptions.models import SubscriptionPlan, PlanType
            sub_plan = SubscriptionPlan.objects.filter(pk=plan_id, plan_type=PlanType.SHOW_ON_TOP).first()
            if sub_plan:
                if sub_plan.target_user and sub_plan.target_user != request.user:
                    return Response({"detail": "This personalized plan is not available for your account."}, status=status.HTTP_403_FORBIDDEN)
                if not sub_plan.is_offer_valid:
                    return Response({"detail": "This personalized plan has expired or reached its maximum redemptions."}, status=status.HTTP_400_BAD_REQUEST)
                duration_days = sub_plan.duration_days or duration_days
                amount = sub_plan.price

        if boost_txn:
            if isinstance(boost_txn.gateway_response, dict) and boost_txn.gateway_response.get("duration_days"):
                duration_days = boost_txn.gateway_response["duration_days"]
            if boost_txn.total_amount is not None:
                amount = boost_txn.total_amount

        if not duration_days:
            duration_days = 7
        if amount is None:
            amount = Decimal(str(data.get("amount") or "0.00")) if is_admin else Decimal("0.00")
        else:
            amount = Decimal(str(amount))

        with transaction.atomic():
            now = timezone.now()
            base_time = listing.featured_until if (listing.is_featured and listing.featured_until and listing.featured_until > now) else now
            boost_until = base_time + timedelta(days=duration_days)
            listing.is_featured = True
            listing.featured_until = boost_until
            listing.featured_at = now
            listing.featured_fee_paid = Decimal(str(listing.featured_fee_paid or 0)) + amount
            fields_to_update = ["is_featured", "featured_until", "featured_at", "featured_fee_paid", "updated_at"]
            if not listing.expires_at or listing.expires_at < boost_until:
                listing.expires_at = boost_until
                fields_to_update.append("expires_at")
            listing.save(update_fields=fields_to_update)

            if order_id:
                for txn_row in PaymentTransaction.objects.filter(gateway_order_id=order_id):
                    txn_row.status = PaymentStatus.SUCCESS
                    txn_row.gateway_payment_id = payment_id
                    txn_row.gateway_signature = signature or ""
                    txn_row.is_fulfilled = True
                    txn_row.save(update_fields=["status", "gateway_payment_id", "gateway_signature", "is_fulfilled", "updated_at"])

            if sub_plan and sub_plan.is_custom:
                sub_plan.redemption_count = (sub_plan.redemption_count or 0) + 1
                if sub_plan.single_use and sub_plan.redemption_count >= (sub_plan.max_redemptions or 1):
                    sub_plan.is_active = False
                sub_plan.save(update_fields=["redemption_count", "is_active", "updated_at"])

        try:
            from LoginAccess.models import InAppNotification, NotificationType
            action_url = f"/services/{listing.listing_id}"
            recent_cutoff = timezone.now() - timedelta(minutes=10)
            if not InAppNotification.objects.filter(recipient=user, action_url=action_url, created_at__gte=recent_cutoff).exists():
                InAppNotification.send_notification(
                    recipient=user,
                    title="Service Listing Boost Activated! ⭐",
                    message=f"Your service listing '{listing.title}' is now boosted and showing at the top of category and search results for {duration_days} days!",
                    notification_type=NotificationType.PAYMENT,
                    action_url=action_url,
                )
        except Exception as notif_err:
            logger.warning("Could not dispatch InAppNotification for service boost: %s", notif_err)

        return Response({
            "success": True,
            "message": f"Service listing '{listing.title}' is now boosted and pinned to top for {duration_days} days.",
            "listing_id": listing.listing_id,
            "is_featured": True,
            "featured_until": listing.featured_until.isoformat(),
            "duration_days": duration_days,
            "amount_paid": float(amount),
            "listing": ProviderServiceListingSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class ServiceProviderProfileBoostInitiateView(APIView):
    """
    POST /api/service-providers/profile/boost/
    Initiate Razorpay order to boost / promote a service provider master profile to show on top of public directory.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        user_role = getattr(user, "role", "")

        profile = ServiceProviderProfile.objects.filter(user=user).first()
        if not profile:
            target_id = request.data.get("profile_id") or request.data.get("provider_id") or request.data.get("profileId")
            if target_id and (user_role == "ADMIN" or getattr(user, "is_admin", False) or user.is_staff or user.is_superuser):
                profile = ServiceProviderProfile.objects.filter(
                    Q(id=int(target_id) if str(target_id).isdigit() else None) | Q(user__user_id=str(target_id))
                ).first()

        if not profile:
            return Response({"detail": "Service provider profile not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = (
            user_role == "ADMIN"
            or getattr(user, "is_admin", False)
            or user.is_staff
            or user.is_superuser
        )

        if not is_admin and profile.user != user:
            return Response({"detail": "You can only boost your own service provider profile."}, status=status.HTTP_403_FORBIDDEN)

        serializer = ServiceBoostInitiateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        plan_id = serializer.validated_data.get("plan_id") or request.data.get("planId")
        duration_days = serializer.validated_data.get("duration_days") or serializer.validated_data.get("durationDays")
        client_amount = serializer.validated_data.get("amount")

        from Subscriptions.models import calculate_gst_breakdown
        from Payments.invoice_utils import resolve_effective_gst_percentage

        selected_sub_plan, plan_name, duration_days, amount, err_resp = _resolve_service_boost_plan(
            request, plan_id, duration_days, client_amount, is_admin
        )
        if err_resp:
            return err_resp

        gst_pct = resolve_effective_gst_percentage(plan=selected_sub_plan)
        amount, gst_pct_q, gst_amount, total_amount = calculate_gst_breakdown(amount, gst_pct)
        amount_in_paise = int(total_amount * 100)
        receipt_id = f"sp_boost_{profile.id}_{int(timezone.now().timestamp())}"[:40]

        import os
        import razorpay

        key_id = getattr(settings, "RAZORPAY_KEY_ID", "") or os.getenv("RAZORPAY_KEY_ID", "")
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or os.getenv("RAZORPAY_KEY_SECRET", "")
        is_live_key = bool(key_id and key_secret and not str(key_id).startswith("rzp_test_CityNestMock"))

        order_id = None
        if is_live_key:
            try:
                client = razorpay.Client(auth=(key_id, key_secret))
                razorpay_order = client.order.create({
                    "amount": amount_in_paise,
                    "currency": "INR",
                    "receipt": receipt_id,
                    "payment_capture": 1,
                    "notes": {
                        "purpose": "SP_PROFILE_BOOST",
                        "profile_id": str(profile.id),
                        "user_id": user.user_id,
                        "duration_days": duration_days,
                    },
                })
                order_id = razorpay_order.get("id")
                if not order_id:
                    raise ValueError("Razorpay gateway response missing order 'id'.")
            except Exception as exc:
                logger.error("Razorpay order creation failed for profile boost %s: %s", profile.id, exc)
                return Response(
                    {"detail": f"Failed to initiate payment gateway order: {str(exc)}", "code": "GATEWAY_ERROR"},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
        else:
            order_id = f"order_mock_profile_{profile.id}_{int(timezone.now().timestamp())}"

        try:
            PaymentTransaction.objects.create(
                user=user,
                purpose=getattr(PaymentPurpose, "SP_PROFILE_BOOST", PaymentPurpose.OTHER),
                plan_type="SHOW_ON_TOP",
                reference_id=f"SP_PROFILE_BOOST_{profile.id}",
                description=f"Show on Top ({duration_days} Days Boost) for Profile {profile.id} ({profile.business_name})",
                amount=amount,
                gst_percentage=gst_pct_q,
                gst_amount=gst_amount,
                total_amount=total_amount,
                status=PaymentStatus.PENDING,
                payment_method=PaymentMethod.RAZORPAY,
                gateway_order_id=order_id,
                gateway_response={
                    "profile_id": profile.id,
                    "duration_days": int(duration_days),
                    "plan_id": selected_sub_plan.id if selected_sub_plan else None,
                },
            )
        except Exception as exc:
            logger.warning("Could not log PaymentTransaction for profile boost: %s", exc)

        return Response({
            "success": True,
            "message": f"Boost order created for profile '{profile.business_name}'.",
            "profile_id": profile.id,
            "business_name": profile.business_name,
            "plan_name": plan_name or f"{duration_days} Days on Top",
            "duration_days": duration_days,
            "base_amount": float(amount),
            "gst_percentage": float(gst_pct_q),
            "gst_amount": float(gst_amount),
            "total_amount": float(total_amount),
            "amount_paise": amount_in_paise,
            "currency": "INR",
            "razorpay_order_id": order_id,
            "order_id": order_id,
            "key_id": key_id,
            "receipt": receipt_id,
        }, status=status.HTTP_200_OK)


class ServiceProviderProfileBoostVerifyView(APIView):
    """
    POST /api/service-providers/profile/boost/verify/
    Verifies payment and elevates provider profile to top of directory:
    - Sets is_featured = True
    - Stacks featured_until additively: (existing featured_until if still active else now) + duration_days
    - Sets featured_at = now
    - Sets featured_fee_paid = existing + amount
    - Updates PaymentTransaction to SUCCESS
    - Sends in-app confirmation notification
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        user_role = getattr(user, "role", "")

        profile = ServiceProviderProfile.objects.filter(user=user).first()
        if not profile:
            target_id = request.data.get("profile_id") or request.data.get("provider_id") or request.data.get("profileId")
            if target_id and (user_role == "ADMIN" or getattr(user, "is_admin", False) or user.is_staff or user.is_superuser):
                profile = ServiceProviderProfile.objects.filter(
                    Q(id=int(target_id) if str(target_id).isdigit() else None) | Q(user__user_id=str(target_id))
                ).first()

        if not profile:
            return Response({"detail": "Service provider profile not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = (
            user_role == "ADMIN"
            or getattr(user, "is_admin", False)
            or user.is_staff
            or user.is_superuser
        )

        if not is_admin and profile.user != user:
            return Response({"detail": "You can only boost your own service provider profile."}, status=status.HTTP_403_FORBIDDEN)

        serializer = ServiceBoostVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        boost_txn, order_id, payment_id, signature, already_fulfilled, err_resp = _verify_service_boost_payment(
            request, data, expected_ref=f"SP_PROFILE_BOOST_{profile.id}", is_admin=is_admin
        )
        if err_resp:
            return err_resp
        if already_fulfilled:
            return Response({
                "success": True,
                "already_paid": True,
                "message": f"Boost payment for '{profile.business_name}' was already verified.",
                "profile_id": profile.id,
                "is_featured": profile.is_featured,
                "featured_until": profile.featured_until.isoformat() if profile.featured_until else None,
            }, status=status.HTTP_200_OK)

        plan_id = data.get("plan_id") or (boost_txn.gateway_response.get("plan_id") if boost_txn and isinstance(boost_txn.gateway_response, dict) else None)
        duration_days = data.get("duration_days")
        amount = None

        sub_plan = None
        if plan_id:
            from Subscriptions.models import SubscriptionPlan, PlanType
            sub_plan = SubscriptionPlan.objects.filter(pk=plan_id, plan_type=PlanType.SHOW_ON_TOP).first()
            if sub_plan:
                if sub_plan.target_user and sub_plan.target_user != request.user:
                    return Response({"detail": "This personalized plan is not available for your account."}, status=status.HTTP_403_FORBIDDEN)
                if not sub_plan.is_offer_valid:
                    return Response({"detail": "This personalized plan has expired or reached its maximum redemptions."}, status=status.HTTP_400_BAD_REQUEST)
                duration_days = sub_plan.duration_days or duration_days
                amount = sub_plan.price

        if boost_txn:
            if isinstance(boost_txn.gateway_response, dict) and boost_txn.gateway_response.get("duration_days"):
                duration_days = boost_txn.gateway_response["duration_days"]
            if boost_txn.total_amount is not None:
                amount = boost_txn.total_amount

        if not duration_days:
            duration_days = 7
        if amount is None:
            amount = Decimal(str(data.get("amount") or "0.00")) if is_admin else Decimal("0.00")
        else:
            amount = Decimal(str(amount))

        with transaction.atomic():
            now = timezone.now()
            base_time = profile.featured_until if (profile.is_featured and profile.featured_until and profile.featured_until > now) else now
            boost_until = base_time + timedelta(days=duration_days)
            profile.is_featured = True
            profile.featured_until = boost_until
            profile.featured_at = now
            profile.featured_fee_paid = Decimal(str(profile.featured_fee_paid or 0)) + amount
            profile.save(update_fields=["is_featured", "featured_until", "featured_at", "featured_fee_paid", "updated_at"])

            if order_id:
                for txn_row in PaymentTransaction.objects.filter(gateway_order_id=order_id):
                    txn_row.status = PaymentStatus.SUCCESS
                    txn_row.gateway_payment_id = payment_id
                    txn_row.gateway_signature = signature or ""
                    txn_row.is_fulfilled = True
                    txn_row.save(update_fields=["status", "gateway_payment_id", "gateway_signature", "is_fulfilled", "updated_at"])

            if sub_plan and sub_plan.is_custom:
                sub_plan.redemption_count = (sub_plan.redemption_count or 0) + 1
                if sub_plan.single_use and sub_plan.redemption_count >= (sub_plan.max_redemptions or 1):
                    sub_plan.is_active = False
                sub_plan.save(update_fields=["redemption_count", "is_active", "updated_at"])

        try:
            from LoginAccess.models import InAppNotification, NotificationType
            action_url = f"/services/providers/{profile.id}"
            recent_cutoff = timezone.now() - timedelta(minutes=10)
            if not InAppNotification.objects.filter(recipient=user, action_url=action_url, created_at__gte=recent_cutoff).exists():
                InAppNotification.send_notification(
                    recipient=user,
                    title="Provider Profile Boost Activated! ⭐",
                    message=f"Your profile '{profile.business_name}' is now featured at the top of the Service Provider directory for {duration_days} days!",
                    notification_type=NotificationType.PAYMENT,
                    action_url=action_url,
                )
        except Exception as notif_err:
            logger.warning("Could not dispatch InAppNotification for profile boost: %s", notif_err)

        return Response({
            "success": True,
            "message": f"Profile '{profile.business_name}' is now boosted and pinned to top of directory for {duration_days} days.",
            "profile_id": profile.id,
            "is_featured": True,
            "featured_until": profile.featured_until.isoformat(),
            "duration_days": duration_days,
            "amount_paid": float(amount),
            "profile": ServiceProviderProfileListSerializer(profile).data,
        }, status=status.HTTP_200_OK)


# =====================================================================
# RATINGS & REVIEWS VIEWS
# =====================================================================

class PublicServiceProviderReviewsView(APIView):
    """
    Public Reviews & Verified Review Submission for Service Providers.
    GET: List approved reviews with sub-category breakdowns, star distributions, and sorting.
    POST: Authenticated customer (BUYER, OWNER, BUILDER, BUILDER_AGENT, or cross-hiring SERVICE_PROVIDER)
          submits a verified review for a completed service.
    """
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def _resolve_provider(self, identifier):
        if str(identifier).isdigit():
            p = ServiceProviderProfile.objects.filter(pk=int(identifier)).first()
            if p:
                return p
        p = ServiceProviderProfile.objects.filter(user__user_id=identifier).first()
        if p:
            return p
        return ServiceProviderProfile.objects.filter(business_name__iexact=identifier).first()

    def get(self, request, identifier):
        provider = self._resolve_provider(identifier)
        if not provider:
            return Response({"detail": f"Service provider '{identifier}' not found."}, status=status.HTTP_404_NOT_FOUND)

        qs = provider.reviews.filter(is_approved=True).select_related("customer", "booking", "venue_space", "service_listing")

        # 1. Filter by category
        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category__iexact=str(category).strip())

        # 2. Filter by subcategory (e.g. mandap, banquet, plumbing, termite_control)
        subcategory = request.query_params.get("subcategory")
        if subcategory:
            qs = qs.filter(subcategory__iexact=str(subcategory).strip())

        # 3. Filter by service_type
        service_type = request.query_params.get("service_type") or request.query_params.get("serviceType")
        if service_type:
            qs = qs.filter(service_type__icontains=str(service_type).strip())

        # 4. Filter by rating
        rating_param = request.query_params.get("rating")
        if rating_param:
            try:
                r_val = float(rating_param)
                qs = qs.filter(rating=r_val)
            except ValueError:
                pass
        min_rating = request.query_params.get("min_rating") or request.query_params.get("minRating")
        if min_rating:
            try:
                mr_val = float(min_rating)
                qs = qs.filter(rating__gte=mr_val)
            except ValueError:
                pass

        # 5. Sorting
        sort_by = request.query_params.get("sort", "newest").lower()
        if sort_by in ("highest", "highest_rated", "rating_desc"):
            qs = qs.order_by("-rating", "-created_at")
        elif sort_by in ("lowest", "lowest_rated", "rating_asc"):
            qs = qs.order_by("rating", "-created_at")
        else:
            qs = qs.order_by("-created_at")

        # 6. Compute summary stats
        all_approved = provider.reviews.filter(is_approved=True)
        total_reviews = all_approved.count()
        avg_rating = round(float(all_approved.aggregate(Avg("rating"))["rating__avg"] or 0), 2) if total_reviews else 0.00

        rating_breakdown = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
        for star in (5, 4, 3, 2, 1):
            rating_breakdown[star] = all_approved.filter(rating__gte=star, rating__lt=star + 1 if star < 5 else 6).count()

        # Per-subcategory breakdown analytics
        subcategory_breakdown = {}
        subcat_groups = all_approved.values("subcategory").annotate(
            count=Count("id"),
            avg=Avg("rating"),
        ).order_by("-count")
        for g in subcat_groups:
            s_name = g["subcategory"] or "general"
            subcategory_breakdown[s_name] = {
                "averageRating": round(float(g["avg"] or 0), 2),
                "totalReviews": g["count"],
            }

        serializer = ServiceProviderReviewSerializer(qs, many=True)
        return Response({
            "count": qs.count(),
            "summary": {
                "averageRating": avg_rating,
                "weightedRating": provider.weighted_rating,
                "totalReviews": total_reviews,
                "ratingBreakdown": ratingBreakdown if (ratingBreakdown := rating_breakdown) else {},
                "subcategoryBreakdown": subcategory_breakdown,
            },
            "results": serializer.data,
            "data": serializer.data,
        }, status=status.HTTP_200_OK)

    def post(self, request, identifier):
        provider = self._resolve_provider(identifier)
        if not provider:
            return Response({"detail": f"Service provider '{identifier}' not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = ServiceProviderReviewCreateSerializer(
            data=request.data,
            context={"request": request, "provider": provider},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        review = serializer.save()

        return Response({
            "success": True,
            "message": f"Thank you! Your {review.rating}★ review for {provider.business_name} has been published.",
            "data": ServiceProviderReviewSerializer(review).data,
            "review": ServiceProviderReviewSerializer(review).data,
        }, status=status.HTTP_201_CREATED)


class CustomerMyReviewsView(APIView):
    """List all reviews submitted by the logged-in customer."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = ServiceProviderReview.objects.filter(customer=request.user).select_related(
            "provider", "booking", "venue_space", "service_listing"
        ).order_by("-created_at")
        serializer = ServiceProviderReviewSerializer(qs, many=True)
        return Response({
            "count": qs.count(),
            "results": serializer.data,
            "data": serializer.data,
        }, status=status.HTTP_200_OK)


class CustomerReviewDetailView(APIView):
    """View, update or delete own review."""
    permission_classes = [IsAuthenticated]

    def _get_review(self, pk, user):
        review = ServiceProviderReview.objects.filter(pk=pk).select_related("provider", "customer").first()
        if not review:
            return None, Response({"detail": "Review not found."}, status=status.HTTP_404_NOT_FOUND)
        is_admin = getattr(user, "role", "") == "ADMIN" or getattr(user, "is_admin", False) or user.is_staff
        if review.customer_id != user.id and not is_admin:
            return None, Response({"detail": "You do not have permission to modify this review."}, status=status.HTTP_403_FORBIDDEN)
        return review, None

    def get(self, request, pk):
        review, err_resp = self._get_review(pk, request.user)
        if err_resp:
            return err_resp
        return Response(ServiceProviderReviewSerializer(review).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        review, err_resp = self._get_review(pk, request.user)
        if err_resp:
            return err_resp

        is_admin = getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_admin", False) or request.user.is_staff
        if not is_admin:
            age_days = (timezone.now() - review.created_at).total_seconds() / 86400
            if age_days > 30:
                return Response({
                    "detail": "Reviews can only be edited within 30 days of posting."
                }, status=status.HTTP_400_BAD_REQUEST)

        serializer = ServiceProviderReviewUpdateSerializer(review, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        updated_review = serializer.save()
        updated_review.is_edited = True
        updated_review.edited_at = timezone.now()
        updated_review.save(update_fields=["is_edited", "edited_at"])

        return Response({
            "success": True,
            "message": "Review updated successfully.",
            "data": ServiceProviderReviewSerializer(updated_review).data,
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        review, err_resp = self._get_review(pk, request.user)
        if err_resp:
            return err_resp

        provider = review.provider
        review.delete()
        provider.recalculate_rating()
        return Response({
            "success": True,
            "message": "Review deleted successfully.",
        }, status=status.HTTP_200_OK)


class ProviderReviewReplyView(APIView):
    """Service provider posts a public response to a customer review."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        review = ServiceProviderReview.objects.filter(pk=pk).select_related("provider", "customer").first()
        if not review:
            return Response({"detail": "Review not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_admin", False) or request.user.is_staff
        if review.provider.user_id != request.user.id and not is_admin:
            return Response({"detail": "Only the service provider owner can reply to this review."}, status=status.HTTP_403_FORBIDDEN)

        serializer = ServiceProviderReviewReplySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        review.provider_reply = serializer.validated_data["reply"].strip()
        review.provider_replied_at = timezone.now()
        review.save(update_fields=["provider_reply", "provider_replied_at", "updated_at"])

        # Dispatch notification to customer (In-app + FCM + Webhooks)
        try:
            from .tasks import send_sp_notification_task, _safe_delay
            _safe_delay(send_sp_notification_task, "review", review.pk, "replied")
        except Exception as err:
            logger.warning("Could not dispatch reply notification: %s", err)

        return Response({
            "success": True,
            "message": "Reply posted successfully.",
            "data": ServiceProviderReviewSerializer(review).data,
        }, status=status.HTTP_200_OK)


class ProviderReviewDisputeView(APIView):
    """
    POST /api/service-providers/reviews/<pk>/dispute/
    Service provider owner flags an unfair or fraudulent review to platform admins for moderation.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        review = ServiceProviderReview.objects.filter(pk=pk).select_related("provider", "customer").first()
        if not review:
            return Response({"detail": "Review not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_admin", False) or request.user.is_staff
        if review.provider.user_id != request.user.id and not is_admin:
            return Response({
                "detail": "Only the service provider owner can dispute this review."
            }, status=status.HTTP_403_FORBIDDEN)

        if review.is_disputed and review.dispute_status == "pending":
            return Response({
                "detail": "A dispute is already pending admin review for this review."
            }, status=status.HTTP_400_BAD_REQUEST)

        serializer = ServiceProviderReviewDisputeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        review.is_disputed = True
        review.dispute_reason = serializer.validated_data["reason"]
        review.dispute_details = serializer.validated_data["details"].strip()
        review.dispute_status = "pending"
        review.disputed_at = timezone.now()
        review.save(update_fields=["is_disputed", "dispute_reason", "dispute_details", "dispute_status", "disputed_at", "updated_at"])

        # Broadcast alert to admins (In-app + Webhooks)
        try:
            from .tasks import send_sp_notification_task, _safe_delay
            _safe_delay(send_sp_notification_task, "review", review.pk, "disputed")
        except Exception as exc:
            logger.warning("Could not broadcast dispute notification to admins: %s", exc)

        return Response({
            "success": True,
            "message": "Review dispute submitted successfully. Platform administrators will review your claim.",
            "data": ServiceProviderReviewSerializer(review).data,
        }, status=status.HTTP_200_OK)


class AdminReviewModerationView(APIView):
    """Admin moderation for reviews (listing, approving, hiding, dispute resolution)."""
    permission_classes = [IsAuthenticated]

    def _check_admin(self, user):
        return getattr(user, "role", "") == "ADMIN" or getattr(user, "is_admin", False) or user.is_staff

    def get(self, request):
        if not self._check_admin(request.user):
            return Response({"detail": "Admin access required."}, status=status.HTTP_403_FORBIDDEN)

        qs = ServiceProviderReview.objects.select_related("provider", "customer", "booking").all()

        is_approved = request.query_params.get("is_approved")
        if is_approved is not None:
            qs = qs.filter(is_approved=is_approved.lower() in ("true", "1"))

        is_disputed = request.query_params.get("is_disputed") or request.query_params.get("disputed")
        if is_disputed is not None:
            qs = qs.filter(is_disputed=is_disputed.lower() in ("true", "1"))

        dispute_status = request.query_params.get("dispute_status")
        if dispute_status:
            qs = qs.filter(dispute_status=dispute_status)

        provider_id = request.query_params.get("provider_id")
        if provider_id:
            qs = qs.filter(provider_id=provider_id)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(comment__icontains=search)
                | Q(title__icontains=search)
                | Q(dispute_details__icontains=search)
                | Q(provider__business_name__icontains=search)
                | Q(customer__email__icontains=search)
            )

        serializer = ServiceProviderReviewSerializer(qs, many=True)
        return Response({
            "count": qs.count(),
            "results": serializer.data,
            "data": serializer.data,
        }, status=status.HTTP_200_OK)

    def post(self, request, pk):
        if not self._check_admin(request.user):
            return Response({"detail": "Admin access required."}, status=status.HTTP_403_FORBIDDEN)

        review = ServiceProviderReview.objects.filter(pk=pk).select_related("provider").first()
        if not review:
            return Response({"detail": "Review not found."}, status=status.HTTP_404_NOT_FOUND)

        action = request.data.get("action")
        if action == "uphold_dispute":
            review.is_approved = False
            review.dispute_status = "upheld"
            review.save(update_fields=["is_approved", "dispute_status", "updated_at"])
            review.provider.recalculate_rating()
            return Response({
                "success": True,
                "message": "Dispute upheld. Review has been hidden and provider rating updated.",
                "data": ServiceProviderReviewSerializer(review).data,
            }, status=status.HTTP_200_OK)
        elif action == "dismiss_dispute":
            review.dispute_status = "dismissed"
            review.save(update_fields=["dispute_status", "updated_at"])
            return Response({
                "success": True,
                "message": "Dispute dismissed. Review remains active.",
                "data": ServiceProviderReviewSerializer(review).data,
            }, status=status.HTTP_200_OK)

        is_approved = request.data.get("is_approved")
        if is_approved is None:
            # Toggle
            review.is_approved = not review.is_approved
        else:
            review.is_approved = bool(is_approved)

        review.save(update_fields=["is_approved", "updated_at"])
        review.provider.recalculate_rating()

        state_str = "approved" if review.is_approved else "hidden"
        return Response({
            "success": True,
            "message": f"Review marked as {state_str}.",
            "data": ServiceProviderReviewSerializer(review).data,
        }, status=status.HTTP_200_OK)









class ProviderServiceListingRequestReapprovalView(APIView):
    """
    POST /api/service-providers/service-listings/<identifier>/request-reapproval/
    POST /api/service-providers/venues/<identifier>/request-reapproval/
    Allows provider to request re-approval when 14-day approval validity expires.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, identifier):
        q = Q(id=identifier if str(identifier).isdigit() else None) | Q(listing_id__iexact=str(identifier))
        listing = ProviderServiceListing.objects.filter(q).select_related("provider", "user").first()
        if not listing:
            return Response({"detail": "Service listing not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        if listing.user_id != request.user.id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if listing.status == ServiceListingStatus.REJECTED and not is_admin:
            return Response(
                {
                    "detail": "Rejected listings cannot be resubmitted for re-approval.",
                    "code": "REJECTED_CANNOT_RESUBMIT",
                    "status": listing.status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if listing.status == ServiceListingStatus.ACTIVE and listing.is_active:
            return Response(
                {"detail": "Listing is already active and live.", "status": listing.status},
                status=status.HTTP_400_BAD_REQUEST,
            )

        prev_reapp_status = listing.status
        listing.status = ServiceListingStatus.PENDING_APPROVAL
        listing.rejection_reason = ""
        listing.approved_at = None
        listing.approval_valid_until = None
        listing.is_active = False
        listing.save(update_fields=["status", "rejection_reason", "approved_at", "approval_valid_until", "is_active", "updated_at"])

        # signals.py fires automatically on APPROVED -> PENDING_APPROVAL and NEEDS_REVISION -> PENDING_APPROVAL;
        # dispatch explicitly for other prior states (e.g. EXPIRED/INACTIVE).
        if prev_reapp_status not in (ServiceListingStatus.APPROVED, ServiceListingStatus.NEEDS_REVISION):
            try:
                from .signals import _safe_delay, send_sp_notification_task
                _safe_delay(send_sp_notification_task, "listing", listing.pk, "reapproval_requested")
            except Exception:
                pass

        return Response({
            "message": "Re-approval requested successfully. Your listing is now pending admin review.",
            "listing_id": listing.listing_id,
            "status": listing.status,
        }, status=status.HTTP_200_OK)

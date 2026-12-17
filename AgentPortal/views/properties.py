import logging
import random
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from Listings.validators import (
    validate_image_file,
    validate_document_file,
    validate_uploaded_files,
    sanitize_filename,
)

from Listings.models import (
    ListingVerificationStatus,
    PropertyListing,
    PropertyVerificationChecklist,
    PropertyVerificationPhoto,
)
from LoginAccess.models import Admin, InAppNotification, NotificationType, UserRoles
from AgentPortal.serializers import (
    AgentPropertyCardSerializer,
    AgentPropertyDetailSerializer,
    PropertyVerificationChecklistSerializer,
)

User = get_user_model()

logger = logging.getLogger(__name__)


def _is_citynest_field_agent_or_admin(user):
    if not user or not user.is_authenticated:
        return False
    return bool(
        getattr(user, "is_admin", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or str(getattr(user, "role", "")).upper() in ("CITY_NEST_AGENT", "ADMIN")
    )


def _resolve_agent_user(request):
    """
    Resolves active agent from request.
    Strictly verifies that caller is a CityNest Field Agent or Platform Admin.
    """
    user = getattr(request, "user", None)
    if user and user.is_authenticated and _is_citynest_field_agent_or_admin(user):
        return user
    return None


def _get_listing_or_404(listing_id):
    return (
        PropertyListing.objects.filter(listing_id=listing_id)
        .select_related("assigned_agent")
        .prefetch_related("media_files", "verification_checklist", "verification_checklist__verification_photos")
        .first()
    )


class AgentPropertyListView(APIView):
    """
    GET /api/agent/properties/
    Lists properties assigned to the logged-in CityNest Field Agent for verification.
    Access restricted strictly to CITY_NEST_AGENT and ADMIN.
    Supports optional ?page= and ?page_size= pagination.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response(
                {"detail": "Permission denied. This portal is for CityNest Field Verification Agents only."},
                status=status.HTTP_403_FORBIDDEN,
            )

        base_qs = PropertyListing.objects.filter(
            assigned_agent=agent
        ).select_related("assigned_agent").prefetch_related("media_files", "verification_checklist")

        summary = {
            "all": base_qs.count(),
            "pending": base_qs.filter(verification_status="pending").count(),
            "in_progress": base_qs.filter(verification_status="in_progress").count(),
            "verified": base_qs.filter(verification_status="verified").count(),
        }

        qs = base_qs

        status_filter = str(request.query_params.get("status", "all")).lower().strip()
        if status_filter in ("pending", "in_progress", "verified"):
            qs = qs.filter(verification_status=status_filter)

        search_query = request.query_params.get("search", "").strip()
        if search_query:
            qs = qs.filter(
                Q(listing_title__icontains=search_query)
                | Q(listing_id__icontains=search_query)
                | Q(locality__icontains=search_query)
                | Q(city__icontains=search_query)
                | Q(full_address__icontains=search_query)
            )

        page = request.query_params.get("page")
        if page:
            try:
                page_num = max(1, int(page))
                page_size = max(1, min(100, int(request.query_params.get("page_size", 20))))
                paginator = Paginator(qs, page_size)
                page_obj = paginator.get_page(page_num)
                serializer = AgentPropertyCardSerializer(page_obj.object_list, many=True, context={"request": request})
                return Response({
                    "summary": summary,
                    "count": paginator.count,
                    "total_pages": paginator.num_pages,
                    "current_page": page_num,
                    "page_size": page_size,
                    "has_next": page_obj.has_next(),
                    "has_previous": page_obj.has_previous(),
                    "results": serializer.data,
                }, status=status.HTTP_200_OK)
            except (ValueError, TypeError):
                pass

        serializer = AgentPropertyCardSerializer(qs, many=True, context={"request": request})
        return Response({
            "summary": summary,
            "count": qs.count(),
            "results": serializer.data,
        }, status=status.HTTP_200_OK)


class AgentPropertyDetailView(APIView):
    """
    GET /api/agent/properties/<listing_id>/
    Retrieves full details for a single property for the agent mobile app.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, listing_id):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response(
                {"detail": "Permission denied. This portal is for CityNest Field Verification Agents only."},
                status=status.HTTP_403_FORBIDDEN,
            )

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(agent, "is_admin", False) or getattr(agent, "role", "") == "ADMIN"
        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response({"detail": "This property is not assigned to you for verification."}, status=status.HTTP_403_FORBIDDEN)

        serializer = AgentPropertyDetailSerializer(listing, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class AgentStartChecklistView(APIView):
    """
    POST /api/agent/properties/<listing_id>/start-checklist/
    Transitions property verification status to 'in_progress' and initializes checklist.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response(
                {"detail": "Permission denied. This portal is for CityNest Field Verification Agents only."},
                status=status.HTTP_403_FORBIDDEN,
            )

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        if listing.moderation_status != "approved":
            return Response(
                {"detail": f"Cannot proceed with verification. Property moderation status is '{listing.moderation_status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_admin = getattr(agent, "is_admin", False) or getattr(agent, "role", "") == "ADMIN"
        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response({"detail": "This property is not assigned to you for verification."}, status=status.HTTP_403_FORBIDDEN)

        listing.verification_status = ListingVerificationStatus.IN_PROGRESS
        listing.save(update_fields=["verification_status", "updated_at"])

        # Sync active InspectionSlot status to in_progress
        try:
            from Inspection.models import InspectionSlot, InspectionStatus
            active_slot = InspectionSlot.objects.filter(
                listing_id=listing.listing_id,
            ).exclude(
                status__in=[InspectionStatus.CANCELLED, InspectionStatus.COMPLETED]
            ).order_by("-created_at").first()
            if active_slot and active_slot.status != InspectionStatus.IN_PROGRESS:
                active_slot.status = InspectionStatus.IN_PROGRESS
                active_slot.save(update_fields=["status", "updated_at"])
        except Exception as slot_exc:
            logger.warning("Could not transition InspectionSlot to in_progress: %s", slot_exc)

        # Notify Owner that Inspector has arrived on-site
        from LoginAccess.models import Admin, InAppNotification, NotificationType
        owner = Admin.objects.filter(user_id=listing.user).first()
        if owner:
            try:
                agent_name = getattr(agent, "name", "CityNest Inspector")
                InAppNotification.send_notification(
                    recipient=owner,
                    title="Inspector On-Site 📍",
                    message=f"Field Agent {agent_name} has arrived at '{listing.listing_title}' and started the physical verification checklist.",
                    notification_type=NotificationType.PROPERTY,
                    action_url=f"/owner/properties/{listing.listing_id}",
                )
            except Exception as notif_err:
                logger.warning("Could not dispatch inspector on-site notification: %s", notif_err)

        checklist, _ = PropertyVerificationChecklist.objects.get_or_create(
            listing=listing,
            defaults={"agent": agent},
        )
        if not checklist.agent and agent:
            checklist.agent = agent
            checklist.save(update_fields=["agent"])

        return Response({
            "success": True,
            "message": "Checklist started successfully. Property is now In Progress.",
            "verification_status": "in_progress",
            "checklist": PropertyVerificationChecklistSerializer(checklist, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class AgentSaveChecklistView(APIView):
    """
    POST /api/agent/properties/<listing_id>/checklist/save/
    Saves verification checklist form data (PDF documents, checkboxes, photos).
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response(
                {"detail": "Permission denied. This portal is for CityNest Field Verification Agents only."},
                status=status.HTTP_403_FORBIDDEN,
            )

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(agent, "is_admin", False) or getattr(agent, "role", "") == "ADMIN"
        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response({"detail": "This property is not assigned to you for verification."}, status=status.HTTP_403_FORBIDDEN)

        # Validate uploaded files before touching DB
        if "ownership_document" in request.FILES:
            try:
                validate_document_file(request.FILES["ownership_document"])
            except DjangoValidationError as err:
                return Response({"ownership_document": list(err.messages)}, status=status.HTTP_400_BAD_REQUEST)

        if "owner_id_document" in request.FILES:
            try:
                validate_document_file(request.FILES["owner_id_document"])
            except DjangoValidationError as err:
                return Response({"owner_id_document": list(err.messages)}, status=status.HTTP_400_BAD_REQUEST)

        photos = request.FILES.getlist("photos") or request.FILES.getlist("property_photos")
        if len(photos) > 15:
            return Response({"photos": ["Maximum 15 photos can be uploaded in a single submission."]}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_uploaded_files(photos, file_type="image")
        except DjangoValidationError as err:
            return Response({"photos": list(err.messages)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            agent = _resolve_agent_user(request)
            checklist, _ = PropertyVerificationChecklist.objects.get_or_create(
                listing=listing,
                defaults={"agent": agent},
            )

            # Section 1: Ownership Verification
            if "ownership_doc_type" in request.data:
                checklist.ownership_doc_type = request.data["ownership_doc_type"]
            if "ownership_document" in request.FILES:
                checklist.ownership_document = request.FILES["ownership_document"]
            if "ownership_verified" in request.data:
                v = request.data["ownership_verified"]
                checklist.ownership_verified = str(v).lower() in ("true", "1", "yes")

            # Section 2: Owner ID Verification
            if "owner_id_doc_type" in request.data:
                checklist.owner_id_doc_type = request.data["owner_id_doc_type"]
            if "owner_id_document" in request.FILES:
                checklist.owner_id_document = request.FILES["owner_id_document"]
            if "owner_id_verified" in request.data:
                v = request.data["owner_id_verified"]
                checklist.owner_id_verified = str(v).lower() in ("true", "1", "yes")

            # Section 3: Property Photos
            if "photos_verified" in request.data:
                v = request.data["photos_verified"]
                checklist.photos_verified = str(v).lower() in ("true", "1", "yes")

            if "notes" in request.data:
                checklist.notes = request.data["notes"]

            checklist.save()

            # Handle uploaded verification photos
            for photo in photos:
                PropertyVerificationPhoto.objects.create(
                    checklist=checklist,
                    image=photo,
                )

        return Response({
            "success": True,
            "message": "Checklist saved successfully.",
            "checklist": PropertyVerificationChecklistSerializer(checklist, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class AgentSendOwnerOTPView(APIView):
    """
    POST /api/agent/properties/<listing_id>/send-otp/
    Generates and dispatches a 6-digit OTP to the property owner.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response(
                {"detail": "Permission denied. This portal is for CityNest Field Verification Agents only."},
                status=status.HTTP_403_FORBIDDEN,
            )

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        if listing.moderation_status != "approved":
            return Response(
                {"detail": f"Cannot send verification OTP. Property moderation status is '{listing.moderation_status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_admin = getattr(agent, "is_admin", False) or getattr(agent, "role", "") == "ADMIN"
        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response({"detail": "This property is not assigned to you for verification."}, status=status.HTTP_403_FORBIDDEN)

        checklist, _ = PropertyVerificationChecklist.objects.get_or_create(
            listing=listing,
            defaults={"agent": agent},
        )

        owner = User.objects.filter(user_id=listing.user).first()
        owner_mobile = getattr(owner, "mobile_number", "") or "9876543210"
        masked_mobile = f"{owner_mobile[:2]}{'*' * max(0, len(owner_mobile) - 4)}{owner_mobile[-2:]}" if len(owner_mobile) >= 4 else owner_mobile

        otp = str(random.randint(100000, 999999))
        checklist.otp = otp
        checklist.otp_expiry = timezone.now() + timezone.timedelta(minutes=15)
        checklist.otp_verified = False
        checklist.save(update_fields=["otp", "otp_expiry", "otp_verified", "updated_at"])

        # Reset failed verification attempt counter
        cache.delete(f"prop_otp_attempts_{checklist.id}")

        logger.info("[PROPERTY_VERIFICATION_OTP] OTP sent for property %s to owner %s", listing.listing_id, masked_mobile)

        if owner:
            try:
                InAppNotification.send_notification(
                    recipient=owner,
                    title="Property Verification OTP 🔐",
                    message=f"Your CityNest physical verification OTP for '{listing.listing_title}' is: {otp} (valid for 15 mins). Please share this OTP with Agent {agent.name if agent else 'Agent'} in-person ONLY after the property walkthrough is complete.",
                    notification_type=NotificationType.APPROVAL,
                    action_url=f"/owner/properties/{listing.listing_id}",
                )
            except Exception as exc:
                logger.exception("Failed sending owner OTP in-app notification: %s", exc)

            if getattr(owner, "email", None):
                try:
                    from LoginAccess.services import send_email_otp
                    send_email_otp(owner.email, otp, purpose=f"Property Verification ({listing.listing_id})")
                except Exception as exc:
                    logger.warning("Failed sending owner OTP email: %s", exc)

            if owner_mobile:
                try:
                    from LoginAccess.services import send_mobile_otp
                    send_mobile_otp(owner_mobile, otp)
                except Exception as exc:
                    logger.warning("Failed sending owner OTP mobile: %s", exc)

        # Secure response: Never leak plain-text OTP to the agent
        return Response({
            "success": True,
            "message": f"6-digit OTP sent successfully to property owner ({masked_mobile}).",
            "owner_mobile": masked_mobile,
        }, status=status.HTTP_200_OK)


class AgentVerifyOwnerOTPView(APIView):
    """
    POST /api/agent/properties/<listing_id>/verify-otp/
    Validates the 6-digit OTP. On match, sets property verification_status to 'verified'!
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response(
                {"detail": "Permission denied. This portal is for CityNest Field Verification Agents only."},
                status=status.HTTP_403_FORBIDDEN,
            )

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        if listing.moderation_status != "approved":
            return Response(
                {"detail": f"Cannot verify property. Property moderation status is '{listing.moderation_status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_admin = getattr(agent, "is_admin", False) or getattr(agent, "role", "") == "ADMIN"
        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response({"detail": "This property is not assigned to you for verification."}, status=status.HTTP_403_FORBIDDEN)

        checklist = getattr(listing, "verification_checklist", None)
        if not checklist:
            try:
                checklist = PropertyVerificationChecklist.objects.get(listing=listing)
            except PropertyVerificationChecklist.DoesNotExist:
                return Response({"detail": "Checklist has not been started for this property."}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Enforce verification attempt rate-limiting (max 5 failed attempts per OTP)
        cache_key = f"prop_otp_attempts_{checklist.id}"
        attempts = cache.get(cache_key, 0)
        if attempts >= 5:
            return Response({
                "detail": "Maximum OTP verification attempts exceeded (5/5). Please request a new OTP from the owner."
            }, status=status.HTTP_429_TOO_MANY_REQUESTS)

        submitted_otp = str(request.data.get("otp", "")).strip()
        if not submitted_otp:
            return Response({"detail": "Please provide the 6-digit OTP."}, status=status.HTTP_400_BAD_REQUEST)

        if not checklist.otp:
            return Response({"detail": "No OTP was requested for this property. Please click 'Send OTP' first."}, status=status.HTTP_400_BAD_REQUEST)

        if checklist.otp_expiry and checklist.otp_expiry < timezone.now():
            return Response({"detail": "OTP has expired. Please request a new OTP."}, status=status.HTTP_400_BAD_REQUEST)

        if checklist.otp != submitted_otp:
            cache.set(cache_key, attempts + 1, timeout=900)
            remaining = 5 - (attempts + 1)
            return Response({
                "detail": f"Invalid 6-digit OTP. {remaining} attempt(s) remaining."
            }, status=status.HTTP_400_BAD_REQUEST)

        # 2. Enforce physical verification checklist prerequisites
        missing_sections = []
        if not checklist.ownership_verified or not checklist.ownership_document:
            missing_sections.append("Ownership document verification (file upload & verified checkbox)")
        if not checklist.owner_id_verified or not checklist.owner_id_document:
            missing_sections.append("Owner ID document verification (file upload & verified checkbox)")
        if not checklist.photos_verified or not checklist.verification_photos.exists():
            missing_sections.append("Physical property photos verification (uploaded photos & verified checkbox)")

        if missing_sections:
            return Response({
                "detail": "Verification checklist is incomplete. The following sections must be completed before verifying:",
                "missing_sections": missing_sections,
            }, status=status.HTTP_400_BAD_REQUEST)

        # Clear rate-limit attempts on success
        cache.delete(cache_key)

        now = timezone.now()
        checklist.otp_verified = True
        checklist.verified_at = now
        checklist.save(update_fields=["otp_verified", "verified_at", "updated_at"])

        listing.verification_status = ListingVerificationStatus.VERIFIED
        listing.approved_at = now  # Reset approval window so 14-day validity starts from OTP verification!
        listing.save(update_fields=["verification_status", "approved_at", "updated_at"])

        # Mark active inspection slots as completed
        try:
            from Inspection.models import InspectionSlot, InspectionStatus
            InspectionSlot.objects.filter(listing_id=listing.listing_id).exclude(
                status__in=[InspectionStatus.CANCELLED, InspectionStatus.COMPLETED]
            ).update(
                status=InspectionStatus.COMPLETED,
                remarks="Physical on-site inspection completed and OTP confirmed."
            )
        except Exception as slot_err:
            logger.warning("Could not mark inspection slots as completed: %s", slot_err)

        owner = User.objects.filter(user_id=listing.user).first()
        agent_name = getattr(agent, "name", "Agent")

        # 3. Automatically award verification commission/incentive to agent
        try:
            from AgentCommission.models import CommissionDeal, DealStatus
            CommissionDeal.objects.get_or_create(
                agent=agent,
                listing_id=listing.listing_id,
                category="Inspection",
                defaults={
                    "property_title": f"Verified: {listing.listing_title}",
                    "city": listing.city,
                    "client_name": getattr(owner, "name", "Property Owner"),
                    "client_mobile": getattr(owner, "mobile_number", "") or "0000000000",
                    "deal_value": Decimal("0.00"),
                    "commission_rate": Decimal("100.00"),
                    "total_commission": Decimal("500.00"),
                    "agent_payout": Decimal("500.00"),
                    "platform_revenue": Decimal("0.00"),
                    "status": DealStatus.APPROVED,
                }
            )
        except Exception as comm_err:
            logger.warning("Could not auto-create verification commission deal: %s", comm_err)

        try:
            if owner:
                if listing.requires_payment and listing.payment_status not in ("paid", "not_required"):
                    if listing.is_plan_overridden:
                        owner_msg = f"Physical on-site verification for '{listing.listing_title}' has been successfully completed by {agent_name}. Admin has applied a special plan offer! Complete your listing payment to publish your verified badge listing."
                    else:
                        owner_msg = f"Physical on-site verification for '{listing.listing_title}' has been successfully completed by {agent_name}. Complete your listing payment to publish your verified badge listing."
                    action_url = f"/owner/properties/{listing.listing_id}/payment-page"
                else:
                    from Listings.views import _activate_free_or_quota_listing_after_verification
                    activated = _activate_free_or_quota_listing_after_verification(listing)
                    if activated:
                        owner_msg = f"Physical on-site verification for '{listing.listing_title}' has been successfully completed by {agent_name}. Your property is now published and LIVE on CityNest with the verified badge!"
                        action_url = f"/properties/{listing.listing_id}"
                    else:
                        owner_msg = f"Physical on-site verification for '{listing.listing_title}' has been successfully completed by {agent_name}. Your previous subscription quota has expired; please complete plan payment to publish your verified listing."
                        action_url = f"/owner/properties/{listing.listing_id}/payment-page"

                InAppNotification.send_notification(
                    recipient=owner,
                    title="Property Verified Successfully! 🎉",
                    message=owner_msg,
                    notification_type=NotificationType.APPROVAL,
                    action_url=action_url,
                )
            InAppNotification.broadcast_to_admins(
                title="Property Verified by Agent",
                message=f"Property '{listing.listing_title}' ({listing.listing_id}) has been physically verified by Agent {agent_name}.",
                notification_type=NotificationType.APPROVAL,
                action_url=f"/admin/listings/{listing.listing_id}",
            )
        except Exception as exc:
            logger.exception("Failed sending verification success notifications: %s", exc)

        return Response({
            "success": True,
            "message": "Property verified successfully! 6-digit OTP confirmed.",
            "verification_status": "verified",
            "verified_at": now.isoformat(),
            "listing": AgentPropertyDetailSerializer(listing, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


class AgentRejectVerificationView(APIView):
    """
    POST /api/agent/properties/<str:listing_id>/reject-verification/
    Agent or Admin records physical on-site inspection failure.
    Records failure reason, resets request_verified_tag to False so owner can proceed with standard listing,
    and dispatches alerts to owner and admin.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response({"detail": "Permission denied. Only field agents and admins can perform this action."}, status=status.HTTP_403_FORBIDDEN)

        is_admin = getattr(agent, "role", "") == "ADMIN" or getattr(agent, "is_admin", False) or getattr(agent, "is_superuser", False)

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response({"detail": "This property is not assigned to you for verification."}, status=status.HTTP_403_FORBIDDEN)

        reason = (request.data.get("reason") or request.data.get("rejection_reason") or "").strip()
        if not reason:
            return Response({"reason": "A specific reason explaining why verification was rejected is required."}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        with transaction.atomic():
            # Update checklist if exists
            from Listings.models import PropertyVerificationChecklist
            checklist = PropertyVerificationChecklist.objects.filter(listing=listing).first()
            if checklist:
                checklist.notes = f"Rejected: {reason}"
                checklist.save(update_fields=["notes", "updated_at"])

            # Cancel slot and fire inspection cancellation signals
            from Inspection.models import InspectionSlot, InspectionStatus
            active_slots = list(
                InspectionSlot.objects.filter(listing_id=listing.listing_id).exclude(
                    status__in=[InspectionStatus.CANCELLED, InspectionStatus.COMPLETED]
                )
            )
            for s in active_slots:
                s.status = InspectionStatus.CANCELLED
                s.remarks = f"Rejected: {reason}"
                s.save(update_fields=["status", "remarks", "updated_at"])

            listing.verification_status = ListingVerificationStatus.UNVERIFIED
            listing.request_verified_tag = False
            listing.rejection_reason = f"Verification rejected by agent: {reason}"
            listing.approved_at = now
            listing.save(update_fields=["verification_status", "request_verified_tag", "rejection_reason", "approved_at", "updated_at"])

        owner = User.objects.filter(user_id=listing.user).first()
        if not owner and str(listing.user).isdigit():
            owner = User.objects.filter(pk=int(listing.user)).first()
        agent_name = getattr(agent, "name", "Field Agent")

        try:
            if owner:
                if not listing.requires_payment or listing.payment_status in ("paid", "not_required"):
                    from Listings.views import _activate_free_or_quota_listing_after_verification
                    activated = _activate_free_or_quota_listing_after_verification(listing)
                    if activated:
                        owner_msg = f"Physical on-site verification for '{listing.listing_title}' was not approved by {agent_name}. Reason: {reason}. Your listing is now published and LIVE on CityNest as a standard listing."
                        action_url = f"/properties/{listing.listing_id}"
                    else:
                        owner_msg = f"Physical on-site verification for '{listing.listing_title}' was not approved by {agent_name}. Reason: {reason}. Your previous subscription quota has expired; please complete plan payment to publish your listing."
                        action_url = f"/owner/properties/{listing.listing_id}/payment-page"
                else:
                    owner_msg = f"Physical on-site verification for '{listing.listing_title}' was not approved by {agent_name}. Reason: {reason}. You can still complete payment for your subscription plan to publish this property as a standard unverified listing."
                    action_url = f"/owner/properties/{listing.listing_id}/payment-page" if (listing.selected_plan or listing.is_plan_overridden) else f"/owner/properties/{listing.listing_id}/choose-plan"

                InAppNotification.send_notification(
                    recipient=owner,
                    title="Property Verification Not Approved ⚠️",
                    message=owner_msg,
                    notification_type=NotificationType.PROPERTY,
                    action_url=action_url,
                )
            InAppNotification.broadcast_to_admins(
                title="Property Verification Rejected by Agent",
                message=f"Agent {agent_name} rejected verification for '{listing.listing_title}' ({listing.listing_id}). Reason: {reason}.",
                notification_type=NotificationType.PROPERTY,
                action_url=f"/admin/listings/{listing.listing_id}",
            )
        except Exception as notif_err:
            logger.warning("Could not dispatch reject verification notification: %s", notif_err)

        return Response({
            "success": True,
            "message": "Physical verification rejected and recorded successfully.",
            "listing_id": listing.listing_id,
            "verification_status": "unverified",
            "rejection_reason": reason,
        }, status=status.HTTP_200_OK)


class AgentRecordMissedVisitView(APIView):
    """
    POST /api/agent/properties/<str:listing_id>/missed-visit/
    Agent records that on-site visit could not take place due to owner absence, locked premises, or unreachable contact.
    Does NOT cancel or strip the verified badge request or fee!
    Cancels the current slot, resets slot booking and assigned agent, sets verification_status to 'pending',
    and prompts the owner to select a new inspection date/time slot.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        agent = _resolve_agent_user(request)
        is_admin = getattr(agent, "role", "") == "ADMIN" or getattr(agent, "is_admin", False)
        if not (is_admin or getattr(agent, "role", "") == "CITY_NEST_AGENT"):
            return Response(
                {"detail": "Permission denied. Only field agents and admins can perform this action."},
                status=status.HTTP_403_FORBIDDEN,
            )

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response(
                {"detail": "This property is not assigned to you for verification."},
                status=status.HTTP_403_FORBIDDEN,
            )

        reason = (request.data.get("reason") or request.data.get("missed_reason") or "").strip()
        if not reason:
            return Response(
                {"reason": "A specific reason explaining why the visit could not be completed (e.g. owner absent, premises locked) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            from Inspection.models import InspectionSlot, InspectionStatus
            active_slots = list(
                InspectionSlot.objects.filter(listing_id=listing.listing_id).exclude(
                    status__in=[InspectionStatus.CANCELLED, InspectionStatus.COMPLETED]
                )
            )
            for s in active_slots:
                s.status = InspectionStatus.CANCELLED
                s.remarks = f"Missed visit: {reason}"
                s.save(update_fields=["status", "remarks", "updated_at"])

            listing.slot_booking_datetime = None
            listing.assigned_agent = None
            listing.verification_status = "pending"
            listing.save(update_fields=["slot_booking_datetime", "assigned_agent", "verification_status", "updated_at"])

        owner = User.objects.filter(user_id=listing.user).first()
        if not owner and str(listing.user).isdigit():
            owner = User.objects.filter(pk=int(listing.user)).first()
        agent_name = getattr(agent, "name", "Field Agent")

        try:
            if owner:
                InAppNotification.send_notification(
                    recipient=owner,
                    title="Inspection Visit Missed — Please Reschedule 📅",
                    message=f"Field Agent {agent_name} visited your property '{listing.listing_title}' but was unable to complete inspection ({reason}). Your verified badge request is safe! Please select a new inspection slot.",
                    notification_type=NotificationType.PROPERTY,
                    action_url=f"/owner/properties/{listing.listing_id}/book-inspection-slot",
                )
        except Exception as notif_err:
            logger.warning("Could not dispatch missed visit notification: %s", notif_err)

        return Response({
            "success": True,
            "message": "Missed visit recorded successfully. Inspection slot reset for owner to reschedule.",
            "listing_id": listing.listing_id,
            "request_verified_tag": True,
            "verification_status": "pending",
            "slot_booking_datetime": None,
            "book_slot_url": f"/api/listings/properties/{listing.listing_id}/book-inspection-slot/",
        }, status=status.HTTP_200_OK)


class AgentDeleteChecklistPhotoView(APIView):
    """
    DELETE /api/agent/properties/<listing_id>/photos/<int:photo_id>/
    Allows an agent or admin to delete an individual verification photo from the checklist.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, listing_id, photo_id):
        agent = _resolve_agent_user(request)
        if not agent:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        listing = _get_listing_or_404(listing_id)
        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(agent, "is_admin", False) or getattr(agent, "role", "") == "ADMIN"
        if not is_admin and listing.assigned_agent_id != agent.id:
            return Response({"detail": "This property is not assigned to you for verification."}, status=status.HTTP_403_FORBIDDEN)

        checklist = getattr(listing, "verification_checklist", None)
        if not checklist:
            return Response({"detail": "Checklist not found."}, status=status.HTTP_404_NOT_FOUND)

        photo = PropertyVerificationPhoto.objects.filter(checklist=checklist, id=photo_id).first()
        if not photo:
            return Response({"detail": "Photo not found."}, status=status.HTTP_404_NOT_FOUND)

        if photo.image:
            photo.image.delete(save=False)
        photo.delete()

        return Response({
            "success": True,
            "message": "Verification photo deleted successfully.",
        }, status=status.HTTP_200_OK)

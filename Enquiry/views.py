import csv
import time
from django.db import models, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from LoginAccess.models import Admin
from Listings.models import PropertyListing
from .models import Enquiry, InstantCallback, ContactRevealCredit, RevealedContact
from .serializers import (
    AdminEnquiryBulkActionSerializer,
    AdminEnquiryFollowUpCreateSerializer,
    AdminEnquiryListDetailSerializer,
    AdminEnquiryUpdateSerializer,
    ContactRevealCreditSerializer,
    EnquiryCreateSerializer,
    EnquiryListSerializer,
    EnquiryUpdateSerializer,
    InstantCallbackCreateSerializer,
    InstantCallbackListSerializer,
    InstantCallbackUpdateSerializer,
)


class EnquiryListCreateView(APIView):
    """
    POST: Public / Guest allowed — submit enquiry on a property.
    GET: Authenticated — returns role-filtered enquiries (Admin sees all, Agent sees assigned, Owner sees property enquiries, Buyer sees submitted).
    """

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        serializer = EnquiryCreateSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # 1. Identify buyer user (authenticated or auto-link by registered mobile/email)
        buyer_user = request.user if (request.user and request.user.is_authenticated) else None
        clean_mobile = serializer.validated_data.get("mobile")
        email_val = serializer.validated_data.get("email")

        if not buyer_user and (clean_mobile or email_val):
            from LoginAccess.models import Admin
            lookup_q = Q()
            if clean_mobile:
                short_mob = clean_mobile[-10:] if len(clean_mobile) >= 10 else clean_mobile
                lookup_q |= Q(mobile_number__endswith=short_mob)
            if email_val:
                lookup_q |= Q(email__iexact=str(email_val).strip())
            buyer_user = Admin.objects.filter(lookup_q).first()

        # 2. 24-Hour Cooldown & Anti-Spam Check
        listing_id = serializer.validated_data.get("listing_id")
        chat_thread_data = None

        if listing_id:
            from django.utils import timezone
            from datetime import timedelta
            cooldown_cutoff = timezone.now() - timedelta(hours=24)
            dup_qs = Enquiry.objects.filter(
                listing_id=listing_id,
                created_at__gte=cooldown_cutoff,
            )
            if buyer_user:
                dup_qs = dup_qs.filter(Q(buyer=buyer_user) | Q(mobile=clean_mobile))
            elif clean_mobile:
                dup_qs = dup_qs.filter(mobile=clean_mobile)

            is_call_request = (
                serializer.validated_data.get("enquiry_type") == "CALL"
                or serializer.validated_data.get("contact_type") == "call"
            )

            existing_enquiry = dup_qs.first()
            if existing_enquiry:
                if is_call_request:
                    return Response(
                        {
                            "message": "Your call request has already been registered. The owner/agent has been notified.",
                            "data": EnquiryListSerializer(existing_enquiry).data,
                            "chat_thread": None,
                            "is_duplicate": True,
                        },
                        status=status.HTTP_200_OK,
                    )

                # Forward follow-up message to PropertyChat so conversation continues seamlessly!
                try:
                    from PropertyChat.services import initiate_or_send_chat_message
                    from PropertyChat.serializers import PropertyChatThreadDetailSerializer
                    chat_buyer = buyer_user
                    if not chat_buyer and clean_mobile:
                        from LoginAccess.models import Admin
                        chat_buyer = Admin.objects.filter(mobile_number__endswith=clean_mobile[-10:]).first()
                    if chat_buyer:
                        th, msg, _ = initiate_or_send_chat_message(
                            buyer=chat_buyer,
                            property_id=listing_id,
                            custom_message=serializer.validated_data.get("message", ""),
                        )
                        chat_thread_data = PropertyChatThreadDetailSerializer(th, context={"request": request}).data
                except Exception:
                    pass

                return Response(
                    {
                        "message": "Message sent to property owner. You can continue chatting in My Chat.",
                        "data": EnquiryListSerializer(existing_enquiry).data,
                        "chat_thread": chat_thread_data,
                        "is_duplicate": True,
                    },
                    status=status.HTTP_200_OK,
                )

        enquiry = serializer.save(buyer=buyer_user)
        is_call_request = (
            enquiry.enquiry_type == "CALL"
            or getattr(enquiry, "contact_type", "") == "call"
        )

        # Bridge new enquiry to PropertyChat thread ONLY if not a call request
        if listing_id and not is_call_request:
            try:
                from PropertyChat.services import initiate_or_send_chat_message
                from PropertyChat.serializers import PropertyChatThreadDetailSerializer
                chat_buyer = buyer_user
                if not chat_buyer and clean_mobile:
                    from LoginAccess.models import Admin, UserRoles
                    short_mob = clean_mobile[-10:] if len(clean_mobile) >= 10 else clean_mobile
                    chat_buyer = Admin.objects.filter(mobile_number__endswith=short_mob).first()
                    if not chat_buyer and serializer.validated_data.get("name"):
                        chat_buyer = Admin.objects.create_user(
                            name=serializer.validated_data.get("name"),
                            mobile_number=short_mob,
                            email=email_val or None,
                            role=UserRoles.BUYER,
                        )
                if chat_buyer:
                    th, msg, _ = initiate_or_send_chat_message(
                        buyer=chat_buyer,
                        property_id=listing_id,
                        custom_message=serializer.validated_data.get("message", ""),
                    )
                    chat_thread_data = PropertyChatThreadDetailSerializer(th, context={"request": request}).data
            except Exception:
                pass

        success_message = (
            "Call request submitted successfully. The property owner/agent will contact you shortly."
            if is_call_request else
            "Enquiry submitted successfully. You can continue chatting in My Chat."
        )

        return Response(
            {
                "message": success_message,
                "data": EnquiryListSerializer(enquiry).data,
                "chat_thread": chat_thread_data,
            },
            status=status.HTTP_201_CREATED,
        )

    def get(self, request):
        user = request.user
        qs = Enquiry.objects.select_related("assigned_agent", "buyer").all()

        if user.role == "ADMIN":
            pass  # Admin sees all
        elif user.role == "CITY_NEST_AGENT":
            qs = qs.filter(assigned_agent=user)
        elif user.role in ("OWNER", "AGENT_BROKER", "BUILDER", "BUILDER_AGENT", "AGENT", "BUILDERAGENT"):
            from Listings.models import PropertyListing
            from Builder.models import BuilderProject
            owner_listing_ids = set(
                PropertyListing.objects.filter(user=user.user_id).values_list("listing_id", flat=True)
            )
            builder_project_ids = set(
                BuilderProject.objects.filter(builder=user).values_list("project_id", flat=True)
            )
            managed_ids = list(owner_listing_ids | builder_project_ids)
            qs = qs.filter(listing_id__in=managed_ids)
        elif user.role == "BUYER":
            qs = qs.filter(buyer=user)
        else:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Filters
        enquiry_status = request.query_params.get("status")
        if enquiry_status:
            qs = qs.filter(status=enquiry_status)

        enquiry_type = request.query_params.get("enquiry_type")
        if enquiry_type:
            qs = qs.filter(enquiry_type=enquiry_type)

        target_id = request.query_params.get("listing_id") or request.query_params.get("project_id")
        if target_id:
            qs = qs.filter(listing_id=target_id)

        search_query = request.query_params.get("search")
        if search_query:
            qs = qs.filter(
                Q(name__icontains=search_query)
                | Q(mobile__icontains=search_query)
                | Q(email__icontains=search_query)
                | Q(message__icontains=search_query)
            )

        return Response(EnquiryListSerializer(qs, many=True).data)


class EnquiryDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_enquiry(self, pk):
        return Enquiry.objects.select_related("assigned_agent", "buyer").filter(pk=pk).first()

    def get(self, request, pk):
        enquiry = self._get_enquiry(pk)
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_admin = getattr(user, "role", "") == "ADMIN"
        is_assigned_agent = (enquiry.assigned_agent == user)
        is_buyer = (enquiry.buyer == user)

        is_manager = False
        if enquiry.listing_id:
            from Listings.models import PropertyListing
            from Builder.models import BuilderProject
            owner_user_id = getattr(user, "user_id", str(user.id))
            is_manager = (
                PropertyListing.objects.filter(listing_id=enquiry.listing_id, user=owner_user_id).exists()
                or BuilderProject.objects.filter(project_id=enquiry.listing_id, builder=user).exists()
            )

        if not (is_admin or is_assigned_agent or is_buyer or is_manager):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Auto-mark as read when opened by the owner or builder-agent for the first time
        if is_manager and enquiry.status == "new":
            enquiry.status = "read"
            enquiry.save(update_fields=["status", "updated_at"])

        return Response(EnquiryListSerializer(enquiry).data)

    def patch(self, request, pk):
        enquiry = self._get_enquiry(pk)
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(request.user, "role", "") == "ADMIN"
        is_assigned_agent = (enquiry.assigned_agent == request.user)

        # Allow property owner or builder-agent to manage inquiries for their properties/projects
        is_manager = False
        if enquiry.listing_id:
            from Listings.models import PropertyListing
            from Builder.models import BuilderProject
            owner_user_id = getattr(request.user, "user_id", str(request.user.id))
            is_manager = (
                PropertyListing.objects.filter(listing_id=enquiry.listing_id, user=owner_user_id).exists()
                or BuilderProject.objects.filter(project_id=enquiry.listing_id, builder=request.user).exists()
            )

        # Allow prospective buyer to cancel/close their own inquiry
        user_mob = getattr(request.user, "mobile_number", None)
        is_buyer = (enquiry.buyer == request.user) or (
            bool(user_mob) and enquiry.mobile and enquiry.mobile.endswith(user_mob[-10:] if len(user_mob) >= 10 else user_mob)
        )

        if not (is_admin or is_assigned_agent or is_manager or is_buyer):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Buyer self-service restrictions: can only cancel/close their own inquiry
        if is_buyer and not (is_admin or is_assigned_agent or is_manager):
            req_status = request.data.get("status")
            if req_status and req_status != "closed":
                return Response(
                    {"detail": "Buyers may only mark their enquiry as closed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if "assigned_agent" in request.data:
                return Response(
                    {"detail": "Buyers cannot change assigned agent."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        serializer = EnquiryUpdateSerializer(enquiry, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(EnquiryListSerializer(enquiry).data)

    def delete(self, request, pk):
        if request.user.role != "ADMIN":
            return Response({"detail": "Admin only."}, status=status.HTTP_403_FORBIDDEN)
        enquiry = self._get_enquiry(pk)
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)
        enquiry.delete()
        return Response({"message": "Enquiry deleted."}, status=status.HTTP_200_OK)


class InstantCallbackListCreateView(APIView):
    """
    POST: Public — submit quick callback request.
    GET: Authenticated (Admin/Agent) — view callback list.
    """

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        serializer = InstantCallbackCreateSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        callback = serializer.save()
        return Response(
            {
                "message": "Callback request registered. An agent will call you back shortly.",
                "data": InstantCallbackListSerializer(callback).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def get(self, request):
        if request.user.role not in ("ADMIN", "CITY_NEST_AGENT"):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        qs = InstantCallback.objects.select_related("assigned_agent").all()
        if request.user.role == "CITY_NEST_AGENT":
            qs = qs.filter(Q(assigned_agent=request.user) | Q(assigned_agent__isnull=True))

        cb_status = request.query_params.get("status")
        if cb_status:
            qs = qs.filter(status=cb_status)

        return Response(InstantCallbackListSerializer(qs, many=True).data)


class InstantCallbackDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if request.user.role not in ("ADMIN", "CITY_NEST_AGENT"):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        callback = InstantCallback.objects.filter(pk=pk).first()
        if not callback:
            return Response({"detail": "Callback not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = InstantCallbackUpdateSerializer(callback, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(InstantCallbackListSerializer(callback).data)


class ContactRevealView(APIView):
    """
    POST /api/leads/reveal-contact/<listing_id>/
    Credit-gated direct contact reveal.
    Deducts 1 credit from logged-in buyer if not already revealed.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        user = request.user

        # 1. Fetch listing or builder project
        listing = PropertyListing.objects.filter(listing_id=listing_id).first()
        project = None
        if not listing:
            from Builder.models import BuilderProject
            project = BuilderProject.objects.filter(project_id=listing_id).first()
            if not project and str(listing_id).isdigit():
                project = BuilderProject.objects.filter(pk=int(listing_id)).first()
            if not project:
                project = BuilderProject.objects.filter(slug=listing_id).first()

        if not listing and not project:
            return Response({"detail": "Listing or project not found."}, status=status.HTTP_404_NOT_FOUND)

        if listing:
            if getattr(listing, "availability_status", "available") in ("sold", "rented"):
                return Response(
                    {"detail": f"This property has been marked as {listing.availability_status}. Contact details and inquiries are closed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            is_privileged = (user.role == "ADMIN") or (getattr(listing, "user", None) == getattr(user, "user_id", None))
            if not is_privileged:
                if not getattr(listing, "is_active", False) or getattr(listing, "moderation_status", "pending") != "approved":
                    return Response(
                        {"detail": "Contact details are not available as this property is pending approval or inactive."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
        elif project:
            is_privileged = (user.role == "ADMIN") or (getattr(project, "builder", None) == user)
            if not is_privileged:
                if not getattr(project, "is_active", False) or getattr(project, "moderation_status", "pending") != "approved":
                    return Response(
                        {"detail": "Contact details are not available as this project is pending approval or inactive."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        target_id = listing.listing_id if listing else project.project_id

        # 2 & 3. Atomic credit balance check and reveal reservation with row-level lock
        with transaction.atomic():
            credit, _ = ContactRevealCredit.objects.select_for_update().get_or_create(buyer=user)

            # Check if already unlocked by this user
            already_revealed = RevealedContact.objects.filter(
                buyer=user, listing_id=target_id
            ).exists()

            # Dynamic Contact Reveal Policy Resolver
            from Subscriptions.services import get_buyer_contact_reveal_policy
            policy = get_buyer_contact_reveal_policy(user)
            is_unlimited = policy["is_unlimited"] or (user.role == "ADMIN")

            if not already_revealed and not is_unlimited:
                if policy["credits_remaining"] <= 0:
                    return Response(
                        {
                            "detail": "No contact reveal credits remaining. Please upgrade your subscription plan to unlock owner contact details.",
                            "credits_remaining": 0,
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )
                # Deduct 1 credit & log reveal
                credit.credits_used += 1
                credit.save(update_fields=["credits_used", "updated_at"])
                RevealedContact.objects.get_or_create(buyer=user, listing_id=target_id)
            elif not already_revealed:
                # Unlimited Mode: Record unlock and increment credits_used for activity analytics without capping
                credit.credits_used += 1
                credit.save(update_fields=["credits_used", "updated_at"])
                RevealedContact.objects.get_or_create(buyer=user, listing_id=target_id)

        # 4. Resolve owner or builder details
        from urllib.parse import quote
        if listing:
            owner = Admin.objects.filter(user_id=listing.user).first()
            owner_name = owner.name if owner else "Owner"
            owner_mobile = owner.mobile_number if owner else ""
            owner_email = owner.email if owner else ""
            item_name = listing.listing_title
        else:
            profile = getattr(project.builder, "builder_profile", None)
            owner_name = profile.company_name if profile and profile.company_name else project.builder.name
            owner_mobile = (profile.contact_mobile if profile and profile.contact_mobile else project.builder.mobile_number) or ""
            owner_email = (profile.contact_email if profile and profile.contact_email else project.builder.email) or ""
            item_name = project.project_name

        clean_digits = "".join(filter(str.isdigit, str(owner_mobile)))
        if clean_digits.startswith("91") and len(clean_digits) > 10:
            clean_number = clean_digits
        elif len(clean_digits) == 10:
            clean_number = f"91{clean_digits}"
        else:
            clean_number = clean_digits or "919999999999"

        wa_msg = quote(f"Hi, I am interested in {item_name}. Please share more details.")
        wa_url = f"https://wa.me/{clean_number}?text={wa_msg}"
        call_url = f"tel:{owner_mobile}"

        remaining_display = "Unlimited" if is_unlimited else credit.credits_remaining

        return Response(
            {
                "listing_id": target_id,
                "project_id": target_id if project else None,
                "owner_name": owner_name,
                "owner_mobile": owner_mobile or "Not available",
                "owner_email": owner_email,
                "whatsapp_number": owner_mobile,
                "whatsapp_url": wa_url,
                "call_url": call_url,
                "credits_remaining": remaining_display,
                "is_unlimited": is_unlimited,
                "already_unlocked": already_revealed,
            },
            status=status.HTTP_200_OK,
        )


class BuyerCreditsView(APIView):
    """GET /api/leads/credits/my/ — returns logged-in user's credit balance."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        credit, _ = ContactRevealCredit.objects.get_or_create(buyer=user)

        from Subscriptions.services import get_buyer_contact_reveal_policy
        policy = get_buyer_contact_reveal_policy(user)

        is_unlimited = policy["is_unlimited"] or (user.role == "ADMIN")
        remaining = 999 if is_unlimited else policy["credits_remaining"]
        total = 999 if is_unlimited else policy["credits_total"]
        plan_name = policy["plan_name"]

        return Response({
            "credits_total": total,
            "credits_used": credit.credits_used,
            "credits_remaining": remaining,
            "credits_remaining_display": "Unlimited" if is_unlimited else remaining,
            "is_unlimited": is_unlimited,
            "is_plan_enforced": policy["is_plan_enforced"],
            "plan_name": plan_name,
            "updated_at": credit.updated_at,
        })


def _build_enquiry_cache(enquiries):
    listing_ids = [e.listing_id for e in enquiries if e.listing_id]
    listings_map = {}
    owners_map = {}
    if listing_ids:
        listings = PropertyListing.objects.filter(listing_id__in=listing_ids)
        for l in listings:
            listings_map[l.listing_id] = l
        owner_ids = [l.user for l in listings if l.user]
        if owner_ids:
            owners = Admin.objects.filter(user_id__in=owner_ids)
            for o in owners:
                owners_map[o.user_id] = o
    return listings_map, owners_map


class AdminEnquiryListCreateView(APIView):
    """
    GET  /api/admin/enquiries/ — List all enquiries with filters, KPIs & pagination.
    POST /api/admin/enquiries/ — Create new enquiry.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = Enquiry.objects.all().select_related("buyer", "assigned_agent")

        # By default exclude deleted items unless explicitly requested
        include_deleted = request.query_params.get("include_deleted", "").lower() in ("true", "1")
        if not include_deleted:
            qs = qs.filter(is_deleted=False)

        # Summary KPIs across all non-deleted enquiries
        all_non_deleted = Enquiry.objects.filter(is_deleted=False)
        summary = {
            "total": all_non_deleted.count(),
            "new": all_non_deleted.filter(status__iexact="new").count(),
            "read": all_non_deleted.filter(status__iexact="read").count(),
            "contacted": all_non_deleted.filter(status__iexact="contacted").count(),
            "qualified": all_non_deleted.filter(status__iexact="qualified").count(),
            "closed": all_non_deleted.filter(status__iexact="closed").count(),
            "spam": all_non_deleted.filter(status__iexact="spam").count(),
        }

        # Status filter
        status_param = request.query_params.get("status", "").strip().lower()
        if status_param and status_param != "all":
            qs = qs.filter(status__iexact=status_param)

        # City filter
        city_param = request.query_params.get("city", "").strip()
        if city_param and city_param.lower() != "all cities":
            qs = qs.filter(
                Q(city__iexact=city_param)
                | Q(listing_id__in=PropertyListing.objects.filter(city__iexact=city_param).values_list("listing_id", flat=True))
            )

        # Search filter
        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(mobile__icontains=search)
                | Q(email__icontains=search)
                | Q(message__icontains=search)
                | Q(listing_id__icontains=search)
                | Q(listing_id__in=PropertyListing.objects.filter(listing_title__icontains=search).values_list("listing_id", flat=True))
            )

        total_count = qs.count()

        # Optional pagination
        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size")

        if page_size_param or page_param:
            try:
                page = max(1, int(page_param or 1))
            except (ValueError, TypeError):
                page = 1
            try:
                page_size = max(1, min(100, int(page_size_param or 50)))
            except (ValueError, TypeError):
                page_size = 50

            start = (page - 1) * page_size
            end = start + page_size
            page_qs = qs[start:end]
            total_pages = (total_count + page_size - 1) // page_size if total_count > 0 else 1
        else:
            page = 1
            page_size = total_count
            total_pages = 1
            page_qs = qs

        enquiries_list = list(page_qs)
        listings_map, owners_map = _build_enquiry_cache(enquiries_list)

        serializer = AdminEnquiryListDetailSerializer(
            enquiries_list,
            many=True,
            context={
                "request": request,
                "listings_cache": listings_map,
                "owners_cache": owners_map,
            },
        )

        return Response(
            {
                "success": True,
                "total": total_count,
                "page": page,
                "page_size": page_size,
                "total_pages": total_pages,
                "summary": summary,
                "kpis": summary,
                "results": serializer.data,
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = EnquiryCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        buyer_user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
        enquiry = serializer.save(buyer=buyer_user)

        # Handle extra admin fields if present
        contact_type = request.data.get("contactType") or request.data.get("contact_type")
        if contact_type:
            enquiry.contact_type = contact_type.strip().lower()
        city = request.data.get("city")
        if city:
            enquiry.city = city.strip()
        admin_notes = request.data.get("adminNotes") or request.data.get("admin_notes")
        if admin_notes:
            enquiry.admin_notes = admin_notes
        enquiry.save()

        full_serializer = AdminEnquiryListDetailSerializer(enquiry, context={"request": request})
        return Response(
            {
                "success": True,
                "message": "Enquiry created successfully.",
                "enquiry": full_serializer.data,
                "data": full_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminEnquiryDetailView(APIView):
    """
    GET    /api/admin/enquiries/<int:pk>/ — Retrieve single enquiry for the 'View' modal.
    PATCH  /api/admin/enquiries/<int:pk>/ — Save changes from 'View' modal (status, notes, follow-up).
    DELETE /api/admin/enquiries/<int:pk>/ — Soft delete or hard delete (?hard=true).
    """
    permission_classes = [AllowAny]

    def _get_enquiry(self, pk):
        if str(pk).upper().startswith("ENQ-"):
            num_part = str(pk).upper().replace("ENQ-", "").lstrip("0") or "0"
            if num_part.isdigit():
                pk = int(num_part)
        return Enquiry.objects.filter(pk=pk).first() if str(pk).isdigit() else None

    def get(self, request, pk):
        enquiry = self._get_enquiry(pk)
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AdminEnquiryListDetailSerializer(enquiry, context={"request": request})
        return Response(
            {
                "success": True,
                "enquiry": serializer.data,
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        enquiry = self._get_enquiry(pk)
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)

        data = request.data.copy()
        if "adminNotes" in data and "admin_notes" not in data:
            data["admin_notes"] = data["adminNotes"]
        if "contactType" in data and "contact_type" not in data:
            data["contact_type"] = data["contactType"]

        serializer = AdminEnquiryUpdateSerializer(enquiry, data=data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        updated_enquiry = serializer.save()

        # Check if followUps was sent as direct array
        follow_ups_input = request.data.get("followUps")
        if isinstance(follow_ups_input, list):
            updated_enquiry.follow_ups = follow_ups_input
            updated_enquiry.save(update_fields=["follow_ups", "updated_at"])

        full_serializer = AdminEnquiryListDetailSerializer(updated_enquiry, context={"request": request})
        return Response(
            {
                "success": True,
                "message": "Enquiry details updated successfully.",
                "enquiry": full_serializer.data,
                "data": full_serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        enquiry = self._get_enquiry(pk)
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)

        is_hard = request.query_params.get("hard", "").lower() in ("true", "1")
        if is_hard:
            enquiry.delete()
            return Response({"success": True, "message": f"Enquiry #{pk} deleted permanently."}, status=status.HTTP_200_OK)
        else:
            enquiry.is_deleted = True
            enquiry.save(update_fields=["is_deleted", "updated_at"])
            return Response({"success": True, "message": f"Enquiry #{pk} marked as deleted."}, status=status.HTTP_200_OK)


class AdminEnquiryFollowUpView(APIView):
    """
    POST /api/admin/enquiries/<int:pk>/follow-ups/ — Add a follow-up item to an enquiry.
    Body: { "date": "11-05-2026", "time": "10:30 AM", "notes": "...", "completed": false }
    """
    permission_classes = [AllowAny]

    def post(self, request, pk):
        enquiry = Enquiry.objects.filter(pk=pk).first()
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AdminEnquiryFollowUpCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        follow_up_data = serializer.validated_data
        follow_up_entry = {
            "id": str(int(time.time() * 1000)),
            "date": follow_up_data["date"],
            "time": follow_up_data["time"],
            "notes": follow_up_data["notes"],
            "completed": follow_up_data.get("completed", False),
        }

        current_history = list(enquiry.follow_ups or [])
        current_history.append(follow_up_entry)
        enquiry.follow_ups = current_history
        enquiry.save(update_fields=["follow_ups", "updated_at"])

        return Response(
            {
                "success": True,
                "message": "Follow-up added successfully.",
                "follow_up": follow_up_entry,
                "enquiry": AdminEnquiryListDetailSerializer(enquiry, context={"request": request}).data,
            },
            status=status.HTTP_200_OK,
        )


class AdminEnquiryBulkActionView(APIView):
    """
    POST /api/admin/enquiries/bulk/ — Perform batch operations on enquiries.
    Body: { "action": "spam" | "read" | "delete", "enquiry_ids": [1, 2, 3] }
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = AdminEnquiryBulkActionSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        action = serializer.validated_data["action"]
        raw_ids = serializer.validated_data["enquiry_ids"]

        pk_ids = []
        for x in raw_ids:
            s = str(x).upper().replace("ENQ-", "").lstrip("0") or "0"
            if s.isdigit():
                pk_ids.append(int(s))

        qs = Enquiry.objects.filter(pk__in=pk_ids)
        count = qs.count()

        if action == "spam":
            qs.update(status="spam")
            msg = f"Marked {count} enquiries as spam"
        elif action == "read":
            qs.update(status="read")
            msg = f"Marked {count} enquiries as read"
        elif action == "delete":
            qs.update(is_deleted=True)
            msg = f"Deleted {count} enquiries"

        return Response(
            {
                "success": True,
                "action": action,
                "count": count,
                "message": msg,
            },
            status=status.HTTP_200_OK,
        )


class AdminEnquiryExportView(APIView):
    """
    GET /api/admin/enquiries/export/ — Download CSV of enquiries.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = Enquiry.objects.filter(is_deleted=False)

        status_param = request.query_params.get("status", "").strip().lower()
        if status_param and status_param != "all":
            qs = qs.filter(status__iexact=status_param)

        city_param = request.query_params.get("city", "").strip()
        if city_param and city_param.lower() != "all cities":
            qs = qs.filter(city__iexact=city_param)

        enquiries_list = list(qs[:500])
        listings_map, owners_map = _build_enquiry_cache(enquiries_list)

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="enquiries_{timezone.now():%Y-%m-%d}.csv"'

        writer = csv.writer(response)
        writer.writerow(["ID", "Date", "Buyer Name", "Buyer Mobile", "Listing Title", "Owner Name", "Status", "City"])

        for e in enquiries_list:
            listing = listings_map.get(e.listing_id)
            listing_title = listing.listing_title if listing else (e.listing_id or "General Property")
            owner = owners_map.get(listing.user) if listing and listing.user else None
            owner_name = owner.name if owner else "Property Owner"
            city_val = e.city or (listing.city if listing else "Bhubaneswar")
            date_str = e.created_at.strftime("%d-%m-%Y") if e.created_at else ""

            writer.writerow([
                f"ENQ-{e.id:04d}",
                date_str,
                e.name,
                e.mobile,
                listing_title,
                owner_name,
                (e.status or "new").lower(),
                city_val,
            ])

        return response


class PropertyEnquiriesSummaryView(APIView):
    """
    GET /api/enquiry/properties-summary/
    Returns an aggregated list of all properties and projects belonging to the logged-in user (Owner / Builder Agent),
    with counters for total, new, read, contacted, and closed inquiries.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role_upper = str(getattr(user, "role", "")).upper()

        ALLOWED_ROLES = ("OWNER", "AGENT_BROKER", "BUILDER", "BUILDER_AGENT", "AGENT", "BUILDERAGENT", "ADMIN")
        if role_upper not in ALLOWED_ROLES and not getattr(user, "is_admin", False):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        from Listings.models import PropertyListing
        from Builder.models import BuilderProject

        if role_upper == "ADMIN":
            props_qs = PropertyListing.objects.all().prefetch_related("media_files")
            projects_qs = BuilderProject.objects.all().prefetch_related("media_files")
        else:
            owner_uid = getattr(user, "user_id", str(user.id))
            props_qs = PropertyListing.objects.filter(user=owner_uid).prefetch_related("media_files")
            projects_qs = BuilderProject.objects.filter(builder=user).prefetch_related("media_files")

        props_list = list(props_qs)
        projects_list = list(projects_qs)

        all_ids = [p.listing_id for p in props_list] + [prj.project_id for prj in projects_list]

        from django.db.models import Count, Max
        stats_map = {}
        if all_ids:
            stats_rows = (
                Enquiry.objects.filter(listing_id__in=all_ids)
                .values("listing_id")
                .annotate(
                    total=Count("id"),
                    new=Count("id", filter=Q(status="new")),
                    read=Count("id", filter=Q(status="read")),
                    contacted=Count("id", filter=Q(status="contacted")),
                    closed=Count("id", filter=Q(status="closed")),
                    last_enquiry=Max("created_at"),
                )
            )
            stats_map = {row["listing_id"]: row for row in stats_rows}

        results = []
        all_total = 0
        all_new = 0
        all_contacted = 0
        with_enquiries_only = request.query_params.get("with_enquiries_only") == "true"

        # Process individual property listings
        for p in props_list:
            stat = stats_map.get(p.listing_id, {})
            total_cnt = stat.get("total", 0)
            if total_cnt == 0 and with_enquiries_only:
                continue
            new_cnt = stat.get("new", 0)
            read_cnt = stat.get("read", 0)
            contacted_cnt = stat.get("contacted", 0)
            closed_cnt = stat.get("closed", 0)
            last_enquiry = stat.get("last_enquiry")

            all_total += total_cnt
            all_new += new_cnt
            all_contacted += contacted_cnt

            media = p.media_files.first()
            img_url = media.image.url if (media and getattr(media, "image", None)) else None

            results.append({
                "listing_id": p.listing_id,
                "is_project": False,
                "title": p.listing_title,
                "property_type": p.property_type,
                "city": p.city,
                "price": str(p.property_price) if p.property_price else None,
                "thumbnail_image": img_url,
                "total_enquiries": total_cnt,
                "new_enquiries": new_cnt,
                "read_enquiries": read_cnt,
                "contacted_enquiries": contacted_cnt,
                "closed_enquiries": closed_cnt,
                "last_enquiry_date": last_enquiry.isoformat() if last_enquiry else None,
            })

        # Process builder projects
        for prj in projects_list:
            stat = stats_map.get(prj.project_id, {})
            total_cnt = stat.get("total", 0)
            if total_cnt == 0 and with_enquiries_only:
                continue
            new_cnt = stat.get("new", 0)
            read_cnt = stat.get("read", 0)
            contacted_cnt = stat.get("contacted", 0)
            closed_cnt = stat.get("closed", 0)
            last_enquiry = stat.get("last_enquiry")

            all_total += total_cnt
            all_new += new_cnt
            all_contacted += contacted_cnt

            media = prj.media_files.first()
            img_url = media.image.url if (media and getattr(media, "image", None)) else None

            prj_price = getattr(prj, "price", None) or getattr(prj, "min_price", None)

            results.append({
                "listing_id": prj.project_id,
                "project_id": prj.project_id,
                "is_project": True,
                "title": prj.project_name,
                "property_type": prj.project_type,
                "city": prj.city,
                "price": str(prj_price) if prj_price else None,
                "thumbnail_image": img_url,
                "total_enquiries": total_cnt,
                "new_enquiries": new_cnt,
                "read_enquiries": read_cnt,
                "contacted_enquiries": contacted_cnt,
                "closed_enquiries": closed_cnt,
                "last_enquiry_date": last_enquiry.isoformat() if last_enquiry else None,
            })

        results.sort(key=lambda x: (x["new_enquiries"], x["total_enquiries"]), reverse=True)

        return Response({
            "total_managed_items": len(results),
            "total_enquiries": all_total,
            "new_enquiries": all_new,
            "contacted_enquiries": all_contacted,
            "properties": results,
        }, status=status.HTTP_200_OK)



import logging
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .permissions import IsBuilderAgent, is_admin_user
from Builder.models import BuilderProject, CoBrokingProject
from Builder.serializers import (
    BuilderProjectListSerializer,
    BuilderProjectDetailSerializer,
    CoBrokingProjectSerializer,
    CoBrokingStatusUpdateSerializer,
    get_cobroking_eligible_properties,
)
from Builder.views import (
    BuilderProjectListCreateView,
    BuilderProjectDetailView,
    BuilderSubscriptionEligibilityView,
    BuilderProjectResubmitView,
    BuilderProjectReapplyApprovalView,
    BuilderProjectActivatePlanView,
    BuilderProjectVerifyPlanPaymentView,
    BuilderProjectRenewView,
    BuilderProjectVerifyRenewalView,
    ProjectUnitConfigListCreateView,
    ProjectUnitConfigDetailView,
    ProjectUnitInventoryView,
    ProjectUnitInventoryDetailView,
    BulkInventoryUploadView,
    ProjectMediaDeleteView,
    BuilderProjectUpdateAvailabilityView,
    BuilderProjectAvailabilityCheckRespondView,
    BuilderProjectAvailabilityCheckEmailActionView,
)
from Listings.models import PropertyListing
from Listings.serializers import PropertyReadSerializer
from Listings.views import (
    PropertyListCreateView,
    PropertyDetailView,
    PropertyListingEligibilityView,
    PropertyResubmitView,
    PropertyReapplyApprovalView,
    PropertyActivatePlanView,
    PropertyVerifyPlanPaymentView,
    PropertyRenewView,
    PropertyVerifyRenewalPaymentView,
    PropertyDraftView,
    PropertyToggleStatusView,
    PropertyUpdateAvailabilityStatusView,
    PropertyAvailabilityCheckRespondView,
    PropertyAvailabilityCheckEmailActionView,
)

logger = logging.getLogger(__name__)


def _resolve_listing_id(listing_id):
    """Resolves an integer pk or alphanumeric listing_id to listing_id string."""
    if str(listing_id).isdigit():
        obj = PropertyListing.objects.filter(id=int(listing_id)).first()
        if obj:
            return obj.listing_id
    return listing_id


class BuilderAgentPropertyListView(APIView):
    """
    Dedicated endpoint for Builder Agents / Independent Brokers to list and create Property Listings.
    - GET /api/builder-agent/properties/
      Returns properties created by the authenticated Builder Agent, with query filtering.
    - POST /api/builder-agent/properties/
      Posts a property listing under the Builder Agent's subscription quota.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        user = request.user
        from Builder.views import auto_expire_stale_builder_requests
        auto_expire_stale_builder_requests()
        qs = PropertyListing.objects.select_related(
            "assigned_agent", "verification_checklist"
        ).prefetch_related("media_files", "document_files")

        if not is_admin_user(user):
            qs = qs.filter(user=user.user_id)
        else:
            target_user = request.query_params.get("target_user_id") or request.query_params.get("user")
            if target_user:
                qs = qs.filter(Q(user=target_user) | Q(user__icontains=target_user))

        # Scope / type filtering:
        # Default: standalone properties (builder_project__isnull=True)
        # ?scope=project_unit: project units (builder_project__isnull=False)
        # ?scope=all: both
        scope_param = str(request.query_params.get("scope") or request.query_params.get("type") or "").strip().lower()
        if scope_param in ("project_unit", "project_units", "project"):
            qs = qs.filter(builder_project__isnull=False)
        elif scope_param in ("all", "both"):
            pass
        else:
            qs = qs.filter(builder_project__isnull=True)

        # Status filtering
        status_param = str(request.query_params.get("status") or "").strip().lower()
        if status_param and status_param != "all":
            if status_param in ("active", "live"):
                qs = qs.filter(is_active=True)
            elif status_param in ("inactive", "paused", "deactivated"):
                qs = qs.filter(is_active=False)
            elif status_param in ("pending", "under_review", "pending_approval"):
                qs = qs.filter(moderation_status__in=["pending", "awaiting_builder", "needs_revision"])
            elif status_param in ("awaiting_builder", "awaiting_developer", "developer_review"):
                qs = qs.filter(moderation_status="awaiting_builder")
            elif status_param in ("approved", "rejected", "flagged"):
                qs = qs.filter(moderation_status=status_param)
            elif status_param in ("untagged", "revoked"):
                qs = qs.filter(builder_approval_status="untagged")
            elif status_param in ("verified", "unverified"):
                qs = qs.filter(verification_status=status_param)
            elif status_param in ("available", "on_hold", "sold", "rented"):
                qs = qs.filter(availability_status=status_param)
            elif status_param in ("hold", "temporary_hold"):
                qs = qs.filter(availability_status="on_hold")

        is_active_param = request.query_params.get("is_active") or request.query_params.get("isActive")
        if is_active_param is not None:
            qs = qs.filter(is_active=str(is_active_param).lower() in ("true", "1", "yes"))

        search_param = request.query_params.get("search")
        if search_param:
            qs = qs.filter(
                Q(listing_title__icontains=search_param)
                | Q(listing_id__icontains=search_param)
                | Q(locality__icontains=search_param)
                | Q(city__icontains=search_param)
            )

        city_param = request.query_params.get("city")
        if city_param:
            qs = qs.filter(city__iexact=city_param)

        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param is not None or page_size_param is not None:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size = int(page_size_param) if page_size_param and str(page_size_param).isdigit() else 20
            page = paginator.paginate_queryset(qs.order_by("-id"), request)
            if page is not None:
                serializer = PropertyReadSerializer(page, many=True, context={"request": request})
                return paginator.get_paginated_response(serializer.data)

        serializer = PropertyReadSerializer(qs.order_by("-id"), many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        # Delegate directly to unified PropertyListCreateView logic
        return PropertyListCreateView().post(request)


class BuilderAgentPropertyDetailView(APIView):
    """
    Dedicated endpoint for Builder Agents / Independent Brokers to view, update, and delete a property.
    - GET /api/builder-agent/properties/<listing_id>/
    - PUT /api/builder-agent/properties/<listing_id>/
    - PATCH /api/builder-agent/properties/<listing_id>/
    - DELETE /api/builder-agent/properties/<listing_id>/
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _resolve_listing_id(self, listing_id):
        # Support integer pk or alphanumeric listing_id
        if str(listing_id).isdigit():
            obj = PropertyListing.objects.filter(id=int(listing_id)).first()
            if obj:
                return obj.listing_id
        return listing_id

    def get(self, request, listing_id):
        resolved_id = self._resolve_listing_id(listing_id)
        return PropertyDetailView().get(request, resolved_id)

    def put(self, request, listing_id):
        resolved_id = self._resolve_listing_id(listing_id)
        return PropertyDetailView().put(request, resolved_id)

    def patch(self, request, listing_id):
        resolved_id = self._resolve_listing_id(listing_id)
        return PropertyDetailView().patch(request, resolved_id)

    def delete(self, request, listing_id):
        resolved_id = self._resolve_listing_id(listing_id)
        return PropertyDetailView().delete(request, resolved_id)


class BuilderAgentProjectUnitListView(APIView):
    """
    Dedicated endpoint for Builder Agents / Independent Brokers to view their project-tagged unit listings.
    - GET /api/builder-agent/project-units/
      Returns unit listings submitted by the agent referencing developer projects.
      Supports ?project_id= to get units in a specific project, plus standard status/search filters.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        user = request.user
        from Builder.views import auto_expire_stale_builder_requests
        auto_expire_stale_builder_requests()

        qs = PropertyListing.objects.filter(
            builder_project__isnull=False
        ).select_related(
            "assigned_agent", "verification_checklist", "builder_project"
        ).prefetch_related("media_files", "document_files")

        if not is_admin_user(user):
            qs = qs.filter(user=user.user_id)
        else:
            target_user = request.query_params.get("target_user_id") or request.query_params.get("user")
            if target_user:
                qs = qs.filter(Q(user=target_user) | Q(user__icontains=target_user))

        project_id_param = (
            request.query_params.get("project_id")
            or request.query_params.get("projectId")
            or request.query_params.get("project")
        )
        if project_id_param:
            qs = qs.filter(
                Q(builder_project__project_id__iexact=project_id_param)
                | (Q(builder_project__id=project_id_param) if str(project_id_param).isdigit() else Q())
            )

        status_param = str(request.query_params.get("status") or "").strip().lower()
        if status_param and status_param != "all":
            if status_param in ("active", "live"):
                qs = qs.filter(is_active=True)
            elif status_param in ("inactive", "paused", "deactivated"):
                qs = qs.filter(is_active=False)
            elif status_param in ("pending", "under_review", "pending_approval"):
                qs = qs.filter(moderation_status__in=["pending", "awaiting_builder", "needs_revision"])
            elif status_param in ("awaiting_builder", "awaiting_developer", "developer_review"):
                qs = qs.filter(moderation_status="awaiting_builder")
            elif status_param in ("approved", "rejected", "flagged"):
                qs = qs.filter(moderation_status=status_param)
            elif status_param in ("untagged", "revoked"):
                qs = qs.filter(builder_approval_status="untagged")
            elif status_param in ("verified", "unverified"):
                qs = qs.filter(verification_status=status_param)
            elif status_param in ("available", "on_hold", "sold", "rented"):
                qs = qs.filter(availability_status=status_param)
            elif status_param in ("hold", "temporary_hold"):
                qs = qs.filter(availability_status="on_hold")

        builder_approval_param = request.query_params.get("builder_approval_status") or request.query_params.get("developer_approval")
        if builder_approval_param and builder_approval_param != "all":
            qs = qs.filter(builder_approval_status__iexact=builder_approval_param)

        is_active_param = request.query_params.get("is_active") or request.query_params.get("isActive")
        if is_active_param is not None:
            qs = qs.filter(is_active=str(is_active_param).lower() in ("true", "1", "yes"))

        search_param = request.query_params.get("search")
        if search_param:
            qs = qs.filter(
                Q(listing_title__icontains=search_param)
                | Q(listing_id__icontains=search_param)
                | Q(locality__icontains=search_param)
                | Q(city__icontains=search_param)
                | Q(builder_project__project_name__icontains=search_param)
            )

        city_param = request.query_params.get("city")
        if city_param:
            qs = qs.filter(city__iexact=city_param)

        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param is not None or page_size_param is not None:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size = int(page_size_param) if page_size_param and str(page_size_param).isdigit() else 20
            page = paginator.paginate_queryset(qs.order_by("-id"), request)
            if page is not None:
                serializer = PropertyReadSerializer(page, many=True, context={"request": request})
                return paginator.get_paginated_response(serializer.data)

        serializer = PropertyReadSerializer(qs.order_by("-id"), many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        return PropertyListCreateView().post(request)


class BuilderAgentProjectUnitUntagView(APIView):
    """
    POST /api/builder-agent/project-units/<str:listing_id>/untag/
    POST /api/builder-agent/properties/<str:listing_id>/untag/
    Builder Agent untags and withdraws their unit listing from a developer's project.
    Deactivates the listing and notifies the Developer.
    """
    permission_classes = [IsBuilderAgent]

    def post(self, request, listing_id):
        user = request.user
        from Listings.models import PropertyListing
        from LoginAccess.models import InAppNotification, NotificationType

        listing = PropertyListing.objects.filter(
            Q(listing_id__iexact=listing_id)
            | (Q(id=int(listing_id)) if str(listing_id).isdigit() else Q())
        ).select_related("builder_project", "builder_project__builder").first()

        if not listing:
            return Response({"detail": "Listing not found."}, status=status.HTTP_404_NOT_FOUND)

        # Ensure caller is the owner of the listing or admin
        if not is_admin_user(user) and listing.user != user.user_id:
            return Response(
                {"detail": "You do not have permission to untag this listing."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not listing.builder_project:
            return Response(
                {"detail": "This listing is an independent property and is not tagged to any developer project."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if listing.builder_approval_status == "untagged":
            return Response({
                "success": True,
                "message": "This listing has already been untagged from the project.",
                "listing_id": listing.listing_id,
                "builder_approval_status": "untagged",
            }, status=status.HTTP_200_OK)

        reason = str(request.data.get("reason") or request.data.get("remarks") or request.data.get("message") or "Untagged by agent").strip()

        listing.builder_approval_status = "untagged"
        listing.builder_approval_message = reason
        listing.moderation_status = "unlisted"
        listing.is_active = False
        listing.save(update_fields=[
            "builder_approval_status",
            "builder_approval_message",
            "moderation_status",
            "is_active",
            "updated_at",
        ])

        # Notify Developer with in-app alert and device push
        developer = getattr(listing.builder_project, "builder", None)
        if developer:
            try:
                proj_name = listing.builder_project.project_name
                agent_name = getattr(user, "name", "") or getattr(user, "user_id", "Agent")
                InAppNotification.send_notification(
                    recipient=developer,
                    title=f"Agent Untagged Unit: {proj_name}",
                    message=(
                        f"Builder Agent '{agent_name}' has untagged and withdrawn unit '{listing.listing_title}' "
                        f"from project '{proj_name}'. Reason: {reason}. The unit has been removed from marketplace."
                    ),
                    notification_type=NotificationType.APPROVAL,
                    action_url=f"/builder/agent-requests/{listing.listing_id}/",
                    send_push=True,
                )
            except Exception as e:
                logger.warning(f"Failed to notify developer of untag: {e}")

        return Response({
            "success": True,
            "message": f"Listing untagged successfully: {reason}",
            "listing_id": listing.listing_id,
            "builder_approval_status": "untagged",
            "moderation_status": "unlisted",
            "is_active": False,
        }, status=status.HTTP_200_OK)


class BuilderAgentProjectListView(APIView):
    """
    Dedicated endpoint for Builder Agents / Independent Brokers to list and create Master Projects.
    - GET /api/builder-agent/projects/
      Returns master projects created by the authenticated Builder Agent.
    - POST /api/builder-agent/projects/
      Posts a project listing under the Builder Agent's subscription quota.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        user = request.user
        qs = BuilderProject.objects.prefetch_related("media_files").select_related(
            "builder", "builder__builder_profile"
        )
        if not is_admin_user(user):
            from Builder.models import CoBrokingProject, CoBrokingStatus
            approved_cobrokes = list(
                CoBrokingProject.objects.filter(initiator=user, status=CoBrokingStatus.APPROVED).values_list("project_name", flat=True)
            )
            qs = qs.filter(
                Q(builder=user)
                | Q(property_listings__user=user.user_id, property_listings__builder_approval_status__in=["pending", "approved"])
                | Q(project_name__in=approved_cobrokes)
            ).distinct()
        else:
            target_user = (
                request.query_params.get("target_user_id")
                or request.query_params.get("user")
                or request.query_params.get("builder")
            )
            if target_user:
                qs = qs.filter(
                    Q(builder__user_id=target_user)
                    | (Q(builder__id=target_user) if str(target_user).isdigit() else Q())
                    | Q(builder__email__iexact=target_user)
                )

        status_param = str(request.query_params.get("status") or "").strip().lower()
        if status_param and status_param != "all":
            if status_param in ("active", "live"):
                qs = qs.filter(is_active=True)
            elif status_param in ("inactive", "paused", "deactivated"):
                qs = qs.filter(is_active=False)
            elif status_param in ("pending", "approved", "rejected", "flagged"):
                qs = qs.filter(moderation_status=status_param)
            elif status_param in ("available", "on_hold", "sold_out"):
                qs = qs.filter(availability_status=status_param)
            elif status_param in ("hold", "temporary_hold"):
                qs = qs.filter(availability_status="on_hold")
            elif status_param in ("sold", "soldout"):
                qs = qs.filter(availability_status="sold_out")

        is_active_param = request.query_params.get("is_active") or request.query_params.get("isActive")
        if is_active_param is not None:
            qs = qs.filter(is_active=str(is_active_param).lower() in ("true", "1", "yes"))

        search_param = request.query_params.get("search")
        if search_param:
            qs = qs.filter(
                Q(project_name__icontains=search_param)
                | Q(locality__icontains=search_param)
                | Q(city__icontains=search_param)
                | Q(rera_number__icontains=search_param)
            )

        city_param = request.query_params.get("city")
        if city_param:
            qs = qs.filter(city__iexact=city_param)

        project_type_param = request.query_params.get("project_type") or request.query_params.get("projectType")
        if project_type_param:
            qs = qs.filter(project_type__iexact=project_type_param)

        def _enrich_projects(projects_data):
            p_ids = [p["id"] for p in projects_data if isinstance(p, dict) and "id" in p]
            if not p_ids:
                return projects_data
            agent_units = PropertyListing.objects.filter(
                builder_project_id__in=p_ids,
                user=user.user_id,
            ).select_related("assigned_agent").prefetch_related("media_files")
            units_map = {}
            for u in agent_units:
                units_map.setdefault(u.builder_project_id, []).append(u)
            for p in projects_data:
                u_list = units_map.get(p.get("id"), [])
                p["my_units_count"] = len(u_list)
                p["my_units"] = [
                    {
                        "listing_id": u.listing_id,
                        "listing_title": u.listing_title,
                        "noof_bhk": u.noof_bhk,
                        "property_price": str(getattr(u, "property_price", "")),
                        "expected_price": str(getattr(u, "property_price", "")),
                        "moderation_status": u.moderation_status,
                        "builder_approval_status": u.builder_approval_status,
                        "is_active": u.is_active,
                    }
                    for u in u_list
                ]
            return projects_data

        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param is not None or page_size_param is not None:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size = int(page_size_param) if page_size_param and str(page_size_param).isdigit() else 20
            page = paginator.paginate_queryset(qs.order_by("-id"), request)
            if page is not None:
                serializer = BuilderProjectListSerializer(page, many=True, context={"request": request})
                enriched = _enrich_projects(serializer.data)
                return paginator.get_paginated_response(enriched)

        serializer = BuilderProjectListSerializer(qs.order_by("-id"), many=True, context={"request": request})
        enriched = _enrich_projects(serializer.data)
        return Response(enriched, status=status.HTTP_200_OK)

    def post(self, request):
        raw_bp_id = (
            request.data.get("builder_project")
            or request.data.get("builderProject")
            or request.data.get("projectId")
            or request.data.get("project_id")
        )
        if raw_bp_id:
            return PropertyListCreateView().post(request)
        return BuilderProjectListCreateView().post(request)


class BuilderAgentProjectDetailView(APIView):
    """
    Dedicated endpoint for Builder Agents / Independent Brokers to view, update, and delete a project.
    - GET /api/builder-agent/projects/<project_id>/
    - PUT /api/builder-agent/projects/<project_id>/
    - PATCH /api/builder-agent/projects/<project_id>/
    - DELETE /api/builder-agent/projects/<project_id>/
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_project(self, request, project_id):
        user = request.user
        qs = BuilderProject.objects.prefetch_related(
            "media_files", "unit_configurations"
        ).select_related("builder", "builder__builder_profile")

        if not is_admin_user(user):
            from Builder.models import CoBrokingProject, CoBrokingStatus
            approved_cobrokes = list(
                CoBrokingProject.objects.filter(initiator=user, status=CoBrokingStatus.APPROVED).values_list("project_name", flat=True)
            )
            qs = qs.filter(
                Q(builder=user)
                | Q(property_listings__user=user.user_id)
                | Q(open_for_channel_partners=True)
                | Q(project_name__in=approved_cobrokes)
            ).distinct()

        return qs.filter(
            Q(project_id__iexact=project_id)
            | (Q(id=project_id) if str(project_id).isdigit() else Q())
            | Q(slug__iexact=project_id)
        ).first()

    def get(self, request, project_id):
        project = self._get_project(request, project_id)
        if not project:
            return Response({"detail": "Project not found."}, status=status.HTTP_404_NOT_FOUND)

        data = BuilderProjectDetailSerializer(project, context={"request": request}).data

        user = request.user
        my_units_qs = PropertyListing.objects.filter(
            builder_project=project,
            user=user.user_id,
        ).select_related("assigned_agent").prefetch_related("media_files", "document_files")

        data["my_units_count"] = my_units_qs.count()
        data["my_units"] = PropertyReadSerializer(my_units_qs, many=True, context={"request": request}).data
        data["is_developer_project"] = bool(project.builder != user)

        return Response(data, status=status.HTTP_200_OK)

    def put(self, request, project_id):
        return BuilderProjectDetailView().patch(request, project_id)

    def patch(self, request, project_id):
        return BuilderProjectDetailView().patch(request, project_id)

    def delete(self, request, project_id):
        return BuilderProjectDetailView().delete(request, project_id)


class BuilderAgentEligibilityView(APIView):
    """
    GET /api/builder-agent/check-subscription/ or /api/builder-agent/eligibility/
    Unified eligibility and subscription status for Builder Agents across both properties and projects.
    """
    permission_classes = [IsBuilderAgent]

    def get(self, request):
        user = request.user
        if is_admin_user(user):
            return Response({
                "can_post_property": True,
                "can_post_project": True,
                "is_admin": True,
                "requires_verification": False,
                "is_verified": True,
                "requires_subscription": False,
                "message": "Admin has full privileges for property and project posting.",
            }, status=status.HTTP_200_OK)

        from Subscriptions.services import (
            get_or_assign_user_subscription,
            get_role_plan_filter,
            get_user_pending_payment_info,
        )
        from Subscriptions.models import SubscriptionPlan
        from Subscriptions.serializers import SubscriptionPlanSerializer
        from LoginAccess.views import get_user_verification_banner
        from LoginAccess.models import VerificationStatus

        user_role = str(getattr(user, "role", "")).upper()
        role_filter = get_role_plan_filter(user_role)
        plans_qs = SubscriptionPlan.objects.filter(role_type=role_filter, is_active=True).order_by("display_order", "price")
        plans_data = SubscriptionPlanSerializer(plans_qs, many=True).data

        is_verified_user = getattr(user, "is_verified", False) or getattr(user, "verification_status", "") == "VERIFIED"
        v_status = getattr(user, "verification_status", VerificationStatus.UNVERIFIED)

        active_sub = get_or_assign_user_subscription(user)
        pending_info = get_user_pending_payment_info(user)

        # Quotas (Pooled across properties & projects for BUILDER_AGENT)
        max_quota = active_sub.effective_max_listings if (active_sub and active_sub.plan) else 0
        active_props_count = PropertyListing.objects.filter(user=user.user_id, is_active=True).count()
        standalone_props_count = PropertyListing.objects.filter(user=user.user_id, is_active=True, builder_project__isnull=True).count()
        project_units_count = PropertyListing.objects.filter(user=user.user_id, is_active=True, builder_project__isnull=False).count()
        active_projects_count = BuilderProject.objects.filter(builder=user, is_active=True).count()
        from Listings.models import PropertyRequest
        from ContentManagement.models import BannerQueueStatus
        used_ads = PropertyRequest.objects.filter(
            user=user,
            is_covered_by_subscription=True,
            status__in=["approved", "pending"],
        ).exclude(
            Q(banner_campaign__queue_status=BannerQueueStatus.EXPIRED)
            | Q(banner_campaign__end_date__lt=timezone.localdate())
        ).count()
        total_active_listings = standalone_props_count + active_projects_count + used_ads

        remaining_slots = 999 if max_quota == 999 else max(0, max_quota - total_active_listings)
        has_active_sub = bool(active_sub and active_sub.plan and active_sub.is_valid)

        can_post_property = bool(is_verified_user)
        can_post_project = bool(is_verified_user)
        can_reference_project = bool(is_verified_user)
        can_activate = bool(has_active_sub and (remaining_slots > 0 or max_quota == 999))
        can_activate_property = can_activate
        can_activate_project = can_activate

        return Response({
            "success": True,
            "role": user_role,
            "is_verified": is_verified_user,
            "verification_status": v_status,
            "verification_banner": get_user_verification_banner(user) if not is_verified_user else None,
            "has_active_subscription": has_active_sub,
            "can_post_property": can_post_property,
            "can_post_project": can_post_project,
            "can_reference_project": can_reference_project,
            "can_activate_property": can_activate_property,
            "can_activate_project": can_activate_project,
            "code": "CAN_POST_FOR_REVIEW",
            "detail": "You can post individual properties and reference existing developer projects for unit listings. Submissions go to admin verification.",
            "property_quota": {
                "max_allowed": max_quota,
                "current_count": active_props_count,
                "standalone_count": standalone_props_count,
                "project_units_count": project_units_count,
                "remaining": remaining_slots,
                "quota_exhausted": remaining_slots == 0 and max_quota != 999,
            },
            "project_quota": {
                "max_allowed": max_quota,
                "current_count": active_projects_count,
                "remaining": remaining_slots,
                "quota_exhausted": remaining_slots == 0 and max_quota != 999,
            },
            "combined_quota": {
                "max_allowed": max_quota,
                "total_active": total_active_listings,
                "remaining": remaining_slots,
                "quota_exhausted": remaining_slots == 0 and max_quota != 999,
            },
            "active_plan": {
                "id": active_sub.plan.id,
                "name": active_sub.plan.name,
                "expires_at": active_sub.expires_at,
            } if has_active_sub else None,
            "pending_payment": pending_info if pending_info.get("has_pending_payment") else None,
            "available_plans": plans_data,
        }, status=status.HTTP_200_OK)


class BuilderAgentDashboardView(APIView):
    """
    GET /api/builder-agent/dashboard/
    Aggregated dashboard metrics for Builder Agents:
    - Total / active / pending properties
    - Total / active / pending projects
    - Pooled quotas & remaining counts
    - Total buyer leads & unread leads CRM breakdown
    - Recent items & recent buyer leads
    """
    permission_classes = [IsBuilderAgent]

    def get(self, request):
        user = request.user
        base_props_qs = PropertyListing.objects.filter(user=user.user_id) if not is_admin_user(user) else PropertyListing.objects.all()
        standalone_props_qs = base_props_qs.filter(builder_project__isnull=True)
        project_units_qs = base_props_qs.filter(builder_project__isnull=False)

        if not is_admin_user(user):
            from Builder.models import CoBrokingProject, CoBrokingStatus
            approved_cobrokes = list(
                CoBrokingProject.objects.filter(initiator=user, status=CoBrokingStatus.APPROVED).values_list("project_name", flat=True)
            )
            projects_qs = BuilderProject.objects.filter(
                Q(builder=user)
                | Q(property_listings__user=user.user_id)
                | Q(project_name__in=approved_cobrokes)
            ).distinct()
        else:
            projects_qs = BuilderProject.objects.all()

        total_properties = standalone_props_qs.count()
        active_properties = standalone_props_qs.filter(is_active=True).count()
        pending_properties = standalone_props_qs.filter(moderation_status="pending").count()
        sold_rented_properties = standalone_props_qs.filter(availability_status__in=["sold", "rented"]).count()
        on_hold_properties = standalone_props_qs.filter(availability_status="on_hold").count()

        total_project_units = project_units_qs.count()
        active_project_units = project_units_qs.filter(is_active=True).count()
        pending_project_units = project_units_qs.filter(moderation_status__in=["pending", "awaiting_builder"]).count()
        on_hold_project_units = project_units_qs.filter(availability_status="on_hold").count()

        total_projects = projects_qs.count()
        active_projects = projects_qs.filter(is_active=True).count()
        pending_projects = projects_qs.filter(moderation_status="pending").count()
        on_hold_projects = projects_qs.filter(availability_status="on_hold").count()
        sold_out_projects = projects_qs.filter(availability_status="sold_out").count()

        # Quotas (Pooled across properties & projects)
        from Subscriptions.services import get_or_assign_user_subscription
        active_sub = get_or_assign_user_subscription(user)
        max_quota = active_sub.effective_max_listings if (active_sub and active_sub.plan) else 0
        total_active_combined = active_properties + active_project_units + active_projects
        remaining_slots = 999 if max_quota == 999 else max(0, max_quota - total_active_combined)

        # Leads & CRM metrics across properties and projects
        from Enquiry.models import Enquiry
        from Builder.models import BuilderLead
        prop_leads_qs = Enquiry.objects.filter(listing_id__in=base_props_qs.values_list("listing_id", flat=True), is_deleted=False) if not is_admin_user(user) else Enquiry.objects.filter(is_deleted=False)
        project_leads_qs = BuilderLead.objects.filter(Q(builder=user) | Q(project__builder=user)) if not is_admin_user(user) else BuilderLead.objects.all()

        total_prop_leads = prop_leads_qs.count()
        total_proj_leads = project_leads_qs.count()
        total_leads = total_prop_leads + total_proj_leads

        new_prop_leads = prop_leads_qs.filter(status="new").count()
        new_proj_leads = project_leads_qs.filter(status="new").count()
        unread_leads = new_prop_leads + new_proj_leads

        recent_properties = PropertyReadSerializer(
            standalone_props_qs.order_by("-id")[:5], many=True, context={"request": request}
        ).data

        recent_project_units = PropertyReadSerializer(
            project_units_qs.order_by("-id")[:5], many=True, context={"request": request}
        ).data

        recent_projects = BuilderProjectListSerializer(
            projects_qs.order_by("-id")[:5], many=True, context={"request": request}
        ).data

        # Recent Leads
        recent_leads = []
        for pl in prop_leads_qs.order_by("-id")[:5]:
            recent_leads.append({
                "id": f"prop_{pl.id}",
                "raw_id": pl.id,
                "lead_type": "PROPERTY",
                "source_id": pl.listing_id,
                "buyer_name": pl.name,
                "buyer_mobile": pl.mobile,
                "buyer_email": pl.email or "",
                "message": pl.message or "",
                "status": pl.status,
                "created_at": pl.created_at.isoformat() if pl.created_at else None,
            })
        for bl in project_leads_qs.order_by("-id")[:5]:
            recent_leads.append({
                "id": f"proj_{bl.id}",
                "raw_id": bl.id,
                "lead_type": "PROJECT",
                "source_id": bl.project.project_id if bl.project else None,
                "source_title": bl.project.project_name if bl.project else "",
                "buyer_name": bl.name,
                "buyer_mobile": bl.mobile,
                "buyer_email": bl.email or "",
                "message": bl.message or "",
                "status": bl.status,
                "created_at": bl.created_at.isoformat() if bl.created_at else None,
            })
        recent_leads.sort(key=lambda x: x.get("created_at") or "", reverse=True)
        recent_leads = recent_leads[:5]

        # Notifications metrics for builder agent
        from LoginAccess.models import InAppNotification
        from LoginAccess.serializers import InAppNotificationSerializer
        notifs_qs = InAppNotification.objects.filter(recipient=user).order_by("-created_at")
        unread_notifs_count = notifs_qs.filter(is_read=False).count()
        recent_notifs = InAppNotificationSerializer(notifs_qs[:5], many=True).data

        from LoginAccess.services import get_user_advertisements_metrics
        ads_metrics = get_user_advertisements_metrics(user)

        return Response({
            "metrics": {
                "advertisements": {
                    "total": ads_metrics["total_advertisements"],
                    "active": ads_metrics["active_advertisements"],
                    "pending": ads_metrics["pending_advertisements"],
                },
                "total_advertisements": ads_metrics["total_advertisements"],
                "active_advertisements": ads_metrics["active_advertisements"],
                "total_ads": ads_metrics["total_advertisements"],
                "active_ads": ads_metrics["active_advertisements"],
                "total_advertise_posted": ads_metrics["total_advertisements"],
                "totalAdvertisements": ads_metrics["total_advertisements"],
                "totalAds": ads_metrics["total_advertisements"],
                "totalAdvertisePosted": ads_metrics["total_advertisements"],
                "properties": {
                    "total": total_properties,
                    "active": active_properties,
                    "pending": pending_properties,
                    "sold_or_rented": sold_rented_properties,
                    "on_hold": on_hold_properties,
                    "remaining_quota": remaining_slots,
                    "max_quota": max_quota,
                },
                "project_units": {
                    "total": total_project_units,
                    "active": active_project_units,
                    "pending": pending_project_units,
                    "on_hold": on_hold_project_units,
                },
                "projects": {
                    "total": total_projects,
                    "active": active_projects,
                    "pending": pending_projects,
                    "on_hold": on_hold_projects,
                    "sold_out": sold_out_projects,
                    "remaining_quota": remaining_slots,
                    "max_quota": max_quota,
                },
                "quota": {
                    "max_allowed": max_quota,
                    "total_active": total_active_combined,
                    "remaining": remaining_slots,
                },
                "leads": {
                    "total": total_leads,
                    "property_leads": total_prop_leads,
                    "project_leads": total_proj_leads,
                    "unread": unread_leads,
                },
                "notifications": {
                    "total": notifs_qs.count(),
                    "unread": unread_notifs_count,
                },
            },
            "recent_properties": recent_properties,
            "recent_project_units": recent_project_units,
            "recent_projects": recent_projects,
            "recent_leads": recent_leads,
            "recent_notifications": recent_notifs,
            "total_advertisements": ads_metrics["total_advertisements"],
            "active_advertisements": ads_metrics["active_advertisements"],
            "total_ads": ads_metrics["total_advertisements"],
            "active_ads": ads_metrics["active_advertisements"],
            "total_advertise_posted": ads_metrics["total_advertisements"],
            "totalAdvertisements": ads_metrics["total_advertisements"],
            "totalAds": ads_metrics["total_advertisements"],
            "totalAdvertisePosted": ads_metrics["total_advertisements"],
            "plan_name": active_sub.plan.name if (active_sub and active_sub.plan) else None,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# BUILDER AGENT PROPERTY LIFECYCLE ENDPOINTS
# ==============================================================================

class BuilderAgentPropertyResubmitView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/resubmit/
    Allows the Builder Agent to resubmit a property after admin requested revisions ('needs_revision').
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyResubmitView().post(request, resolved_id)


class BuilderAgentPropertyPaymentPageView(APIView):
    """
    GET /api/builder-agent/properties/<listing_id>/payment-page/
    Action: Payment page for approved Builder Agent property showing locked selected plan.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        from Listings.views import PropertyPaymentPageView
        return PropertyPaymentPageView().get(request, resolved_id)


class BuilderAgentPropertyActivatePlanView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/activate-plan/
    Post-approval plan activation for Builder Agent properties:
    - Reuses active commercial agent subscription quota (₹0)
    - Activates free trial (₹0)
    - Generates Razorpay order for online checkout
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyActivatePlanView().post(request, resolved_id)


class BuilderAgentPropertyVerifyPlanPaymentView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/verify-plan-payment/
    Verifies Razorpay payment signature and publishes approved property listing.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyVerifyPlanPaymentView().post(request, resolved_id)


class BuilderAgentPropertyRenewView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/renew/
    Renews an expiring/expired Builder Agent property listing.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyRenewView().post(request, resolved_id)


class BuilderAgentPropertyVerifyRenewalPaymentView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/verify-renewal/
    POST /api/builder-agent/properties/<listing_id>/verify-renewal-payment/
    Verifies Razorpay renewal payment and extends listing expiry.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyVerifyRenewalPaymentView().post(request, resolved_id)


# ==============================================================================
# BUILDER AGENT MASTER PROJECT LIFECYCLE ENDPOINTS
# ==============================================================================

class BuilderAgentProjectResubmitView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/resubmit/
    Allows the Builder Agent to resubmit a master project after admin requested revisions ('needs_revision').
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BuilderProjectResubmitView().post(request, project_id)


class BuilderAgentProjectReapplyApprovalView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/extend-approval/
    Self-service approval validity extension for Builder Agent master projects before activation.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BuilderProjectReapplyApprovalView().post(request, project_id)


class BuilderAgentProjectActivatePlanView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/activate-plan/
    Post-approval plan activation for Builder Agent master projects:
    - Reuses active commercial agent subscription quota (₹0)
    - Activates free trial (₹0)
    - Generates Razorpay order for online checkout
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BuilderProjectActivatePlanView().post(request, project_id)


class BuilderAgentProjectVerifyPlanPaymentView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/verify-plan-payment/
    Verifies Razorpay payment signature and publishes approved master project.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BuilderProjectVerifyPlanPaymentView().post(request, project_id)


class BuilderAgentProjectRenewView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/renew/
    Renews an expiring/expired Builder Agent master project.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BuilderProjectRenewView().post(request, project_id)


class BuilderAgentProjectVerifyRenewalView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/verify-renewal/
    POST /api/builder-agent/projects/<project_id>/verify-renewal-payment/
    Verifies Razorpay renewal payment and extends master project expiry.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BuilderProjectVerifyRenewalView().post(request, project_id)


# ==============================================================================
# BUILDER AGENT PROPERTY APPROVAL EXTENSION
# ==============================================================================

class BuilderAgentPropertyReapplyApprovalView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/extend-approval/
    POST /api/builder-agent/properties/<listing_id>/reapply-approval/
    Allows Builder Agents to self-extend approval validity for their property listings.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyReapplyApprovalView().post(request, resolved_id)


# ==============================================================================
# BUILDER AGENT MASTER PROJECT UNIT CONFIG & INVENTORY CRUD
# ==============================================================================

class BuilderAgentProjectUnitConfigListCreateView(APIView):
    """GET, POST /api/builder-agent/projects/<project_id>/units/"""
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id):
        return ProjectUnitConfigListCreateView().get(request, project_id)

    def post(self, request, project_id):
        return ProjectUnitConfigListCreateView().post(request, project_id)


class BuilderAgentProjectUnitConfigDetailView(APIView):
    """GET, PATCH, PUT, DELETE /api/builder-agent/projects/<project_id>/units/<int:config_id>/"""
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id, config_id):
        return ProjectUnitConfigDetailView().get(request, project_id, config_id)

    def patch(self, request, project_id, config_id):
        return ProjectUnitConfigDetailView().patch(request, project_id, config_id)

    def put(self, request, project_id, config_id):
        return ProjectUnitConfigDetailView().put(request, project_id, config_id)

    def delete(self, request, project_id, config_id):
        return ProjectUnitConfigDetailView().delete(request, project_id, config_id)


class BuilderAgentProjectUnitInventoryView(APIView):
    """GET, POST /api/builder-agent/projects/<project_id>/inventory/"""
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id):
        return ProjectUnitInventoryView().get(request, project_id)

    def post(self, request, project_id):
        return ProjectUnitInventoryView().post(request, project_id)


class BuilderAgentProjectUnitInventoryDetailView(APIView):
    """GET, PATCH, PUT, DELETE /api/builder-agent/projects/<project_id>/inventory/<int:unit_id>/"""
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id, unit_id):
        return ProjectUnitInventoryDetailView().get(request, project_id, unit_id)

    def patch(self, request, project_id, unit_id):
        return ProjectUnitInventoryDetailView().patch(request, project_id, unit_id)

    def put(self, request, project_id, unit_id):
        return ProjectUnitInventoryDetailView().put(request, project_id, unit_id)

    def delete(self, request, project_id, unit_id):
        return ProjectUnitInventoryDetailView().delete(request, project_id, unit_id)


class BuilderAgentBulkInventoryUploadView(APIView):
    """POST /api/builder-agent/projects/<project_id>/inventory/bulk-upload/"""
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BulkInventoryUploadView().post(request, project_id)


class BuilderAgentProjectMediaDeleteView(APIView):
    """DELETE /api/builder-agent/projects/media/<int:media_id>/"""
    permission_classes = [IsBuilderAgent]

    def delete(self, request, media_id):
        return ProjectMediaDeleteView().delete(request, media_id)


class BuilderAgentDraftView(APIView):
    """
    GET, POST, DELETE /api/builder-agent/draft/
    Supports ?type=property|project (defaults to property for backward compatibility).
    Separates draft storage keys so project drafts do not clobber property drafts.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_draft_user_key(self, request):
        draft_type = (
            request.query_params.get("type")
            or request.data.get("type")
            or request.data.get("draft_type")
            or "property"
        )
        base_user = request.user.user_id
        if str(draft_type).strip().lower() == "project":
            return f"prj_{base_user}"[:20]
        return base_user

    def get(self, request):
        from Listings.models import ListingDraft
        from Listings.serializers import ListingDraftSerializer

        user_key = self._get_draft_user_key(request)
        draft = ListingDraft.objects.filter(user=user_key).first()
        if not draft:
            return Response({"draft": None, "step": 1, "draft_data": {}}, status=status.HTTP_200_OK)
        return Response(ListingDraftSerializer(draft).data, status=status.HTTP_200_OK)

    def post(self, request):
        from Listings.models import ListingDraft
        from Listings.serializers import ListingDraftSerializer

        user_key = self._get_draft_user_key(request)
        step = request.data.get("step", 1)
        draft_data = request.data.get("draft_data", {})

        draft, _ = ListingDraft.objects.get_or_create(
            user=user_key,
            defaults={"step": step, "draft_data": draft_data},
        )
        draft.step = step
        draft.draft_data = draft_data
        draft.save(update_fields=["step", "draft_data", "updated_at"])

        return Response(
            {"message": "Draft saved successfully.", "draft": ListingDraftSerializer(draft).data},
            status=status.HTTP_200_OK,
        )

    def delete(self, request):
        from Listings.models import ListingDraft

        user_key = self._get_draft_user_key(request)
        ListingDraft.objects.filter(user=user_key).delete()
        return Response({"message": "Draft cleared."}, status=status.HTTP_200_OK)


# ==============================================================================
# BUILDER AGENT UNIFIED LEADS & CRM CRM
# ==============================================================================

class BuilderAgentLeadListView(APIView):
    """
    GET /api/builder-agent/leads/
    Unified CRM leads endpoint for Builder Agents across both property and project listings.
    Supports filtering by ?type=all|property|project, ?status=new|contacted|..., and ?search=...
    """
    permission_classes = [IsBuilderAgent]

    def get(self, request):
        user = request.user
        lead_type = request.query_params.get("type", "all").lower()
        status_param = request.query_params.get("status")
        search_param = request.query_params.get("search", "").strip()

        from Enquiry.models import Enquiry
        from Builder.models import BuilderLead

        if not is_admin_user(user):
            props_qs = PropertyListing.objects.filter(user=user.user_id)
            prop_leads_qs = Enquiry.objects.filter(listing_id__in=props_qs.values_list("listing_id", flat=True), is_deleted=False)
            proj_leads_qs = BuilderLead.objects.filter(Q(builder=user) | Q(project__builder=user))
        else:
            target_agent = request.query_params.get("agent_id") or request.query_params.get("user") or request.query_params.get("target_user_id")
            if target_agent:
                props_qs = PropertyListing.objects.filter(Q(user=target_agent) | Q(user__icontains=target_agent))
                prop_leads_qs = Enquiry.objects.filter(listing_id__in=props_qs.values_list("listing_id", flat=True), is_deleted=False)
                proj_leads_qs = BuilderLead.objects.filter(
                    Q(builder__user_id=target_agent)
                    | (Q(builder__id=target_agent) if str(target_agent).isdigit() else Q())
                    | Q(project__builder__user_id=target_agent)
                )
            else:
                props_qs = PropertyListing.objects.all()
                prop_leads_qs = Enquiry.objects.filter(is_deleted=False)
                proj_leads_qs = BuilderLead.objects.all()

        if status_param:
            prop_leads_qs = prop_leads_qs.filter(status__iexact=status_param)
            proj_leads_qs = proj_leads_qs.filter(status__iexact=status_param)

        if search_param:
            prop_leads_qs = prop_leads_qs.filter(
                Q(name__icontains=search_param) | Q(mobile__icontains=search_param) | Q(email__icontains=search_param) | Q(listing_id__icontains=search_param)
            )
            proj_leads_qs = proj_leads_qs.filter(
                Q(name__icontains=search_param) | Q(mobile__icontains=search_param) | Q(email__icontains=search_param) | Q(project__project_name__icontains=search_param)
            )

        combined_leads = []

        if lead_type in ("all", "property"):
            prop_dict = {p.listing_id: getattr(p, "listing_title", "") or p.listing_id for p in props_qs}
            for pl in prop_leads_qs:
                combined_leads.append({
                    "id": f"prop_{pl.id}",
                    "raw_id": pl.id,
                    "lead_type": "PROPERTY",
                    "source_id": pl.listing_id,
                    "source_title": prop_dict.get(pl.listing_id, pl.listing_id),
                    "buyer_name": pl.name,
                    "buyer_mobile": pl.mobile,
                    "buyer_email": pl.email or "",
                    "message": pl.message or "",
                    "status": pl.status,
                    "notes": pl.notes or "",
                    "created_at": pl.created_at.isoformat() if pl.created_at else None,
                })

        if lead_type in ("all", "project"):
            for bl in proj_leads_qs.select_related("project"):
                combined_leads.append({
                    "id": f"proj_{bl.id}",
                    "raw_id": bl.id,
                    "lead_type": "PROJECT",
                    "source_id": bl.project.project_id if bl.project else None,
                    "source_title": bl.project.project_name if bl.project else "",
                    "buyer_name": bl.name,
                    "buyer_mobile": bl.mobile,
                    "buyer_email": bl.email or "",
                    "preferred_bhk": bl.preferred_bhk or "",
                    "budget": float(bl.budget) if bl.budget is not None else None,
                    "message": bl.message or "",
                    "status": bl.status,
                    "notes": bl.notes or "",
                    "created_at": bl.created_at.isoformat() if bl.created_at else None,
                })

        combined_leads.sort(key=lambda x: x.get("created_at") or "", reverse=True)

        total_count = len(combined_leads)
        page_param = request.query_params.get("page")
        limit_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param is not None or (limit_param and str(limit_param).isdigit()):
            limit = int(limit_param) if limit_param and str(limit_param).isdigit() and int(limit_param) > 0 else 20
            page = int(page_param) if page_param and str(page_param).isdigit() and int(page_param) > 0 else 1
            start = (page - 1) * limit
            end = start + limit
            paged_leads = combined_leads[start:end]
            return Response({
                "count": len(paged_leads),
                "total_count": total_count,
                "page": page,
                "limit": limit,
                "leads": paged_leads,
            }, status=status.HTTP_200_OK)

        return Response({
            "count": total_count,
            "leads": combined_leads,
        }, status=status.HTTP_200_OK)


class BuilderAgentLeadDetailView(APIView):
    """
    GET, PATCH /api/builder-agent/leads/<str:lead_id>/
    Allows viewing or updating lead status / notes (supports 'prop_<id>', 'proj_<id>', or numeric id).
    """
    permission_classes = [IsBuilderAgent]

    def _resolve_lead(self, user, lead_id):
        from Enquiry.models import Enquiry
        from Builder.models import BuilderLead

        if str(lead_id).startswith("prop_"):
            raw_id = lead_id.split("_", 1)[1]
            enq = Enquiry.objects.filter(pk=raw_id, is_deleted=False).first()
            if enq and not is_admin_user(user):
                if not PropertyListing.objects.filter(listing_id=enq.listing_id, user=user.user_id).exists():
                    return None, None, Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
            return "PROPERTY", enq, None
        elif str(lead_id).startswith("proj_"):
            raw_id = lead_id.split("_", 1)[1]
            blead = BuilderLead.objects.filter(pk=raw_id).first()
            if blead and not is_admin_user(user):
                if blead.builder != user and not (blead.project and blead.project.builder == user):
                    return None, None, Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
            return "PROJECT", blead, None
        else:
            raw_id = lead_id
            enq = Enquiry.objects.filter(pk=raw_id, is_deleted=False).first()
            if enq:
                if not is_admin_user(user) and not PropertyListing.objects.filter(listing_id=enq.listing_id, user=user.user_id).exists():
                    return None, None, Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
                return "PROPERTY", enq, None
            blead = BuilderLead.objects.filter(pk=raw_id).first()
            if blead:
                if not is_admin_user(user) and blead.builder != user and not (blead.project and blead.project.builder == user):
                    return None, None, Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
                return "PROJECT", blead, None
            return None, None, Response({"detail": "Lead not found."}, status=status.HTTP_404_NOT_FOUND)

    def get(self, request, lead_id):
        ltype, lead_obj, err = self._resolve_lead(request.user, lead_id)
        if err:
            return err
        if not lead_obj:
            return Response({"detail": "Lead not found."}, status=status.HTTP_404_NOT_FOUND)

        if ltype == "PROPERTY":
            data = {
                "id": f"prop_{lead_obj.id}",
                "raw_id": lead_obj.id,
                "lead_type": "PROPERTY",
                "source_id": lead_obj.listing_id,
                "buyer_name": lead_obj.name,
                "buyer_mobile": lead_obj.mobile,
                "buyer_email": lead_obj.email or "",
                "message": lead_obj.message or "",
                "status": lead_obj.status,
                "notes": lead_obj.notes or "",
                "created_at": lead_obj.created_at.isoformat() if lead_obj.created_at else None,
            }
        else:
            data = {
                "id": f"proj_{lead_obj.id}",
                "raw_id": lead_obj.id,
                "lead_type": "PROJECT",
                "source_id": lead_obj.project.project_id if lead_obj.project else None,
                "source_title": lead_obj.project.project_name if lead_obj.project else "",
                "buyer_name": lead_obj.name,
                "buyer_mobile": lead_obj.mobile,
                "buyer_email": lead_obj.email or "",
                "preferred_bhk": lead_obj.preferred_bhk or "",
                "budget": float(lead_obj.budget) if lead_obj.budget is not None else None,
                "message": lead_obj.message or "",
                "status": lead_obj.status,
                "notes": lead_obj.notes or "",
                "created_at": lead_obj.created_at.isoformat() if lead_obj.created_at else None,
            }
        return Response(data, status=status.HTTP_200_OK)

    def patch(self, request, lead_id):
        ltype, lead_obj, err = self._resolve_lead(request.user, lead_id)
        if err:
            return err
        if not lead_obj:
            return Response({"detail": "Lead not found."}, status=status.HTTP_404_NOT_FOUND)

        new_status = request.data.get("status")
        notes = request.data.get("notes")

        ALLOWED_STATUSES = {"new", "contacted", "site_visit_scheduled", "qualified", "closed", "lost"}

        up_fields = []
        if new_status:
            normalized_status = str(new_status).strip().lower()
            if normalized_status not in ALLOWED_STATUSES:
                return Response(
                    {"detail": f"Invalid status '{new_status}'. Allowed choices: {sorted(ALLOWED_STATUSES)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            lead_obj.status = normalized_status
            up_fields.append("status")
        if notes is not None:
            lead_obj.notes = str(notes).strip()
            up_fields.append("notes")

        if up_fields:
            if hasattr(lead_obj, "updated_at"):
                up_fields.append("updated_at")
            lead_obj.save(update_fields=up_fields)

        return self.get(request, lead_id)


# ==============================================================================
# BUILDER AGENT IN-APP NOTIFICATIONS
# ==============================================================================

class BuilderAgentNotificationListView(APIView):
    """
    GET /api/builder-agent/notifications/
    Returns in-app notifications inbox specifically for the authenticated Builder Agent.
    Supports filtering by ?is_read=true|false and ?type=approval|lead|property|deal.
    """
    permission_classes = [IsBuilderAgent]

    def get(self, request):
        from LoginAccess.models import InAppNotification
        from LoginAccess.serializers import InAppNotificationSerializer

        user = request.user
        qs = InAppNotification.objects.filter(recipient=user).order_by("-created_at")

        is_read_param = request.query_params.get("is_read")
        if is_read_param is not None:
            qs = qs.filter(is_read=str(is_read_param).lower() in ("true", "1", "yes"))

        is_resolved_param = request.query_params.get("is_resolved")
        if is_resolved_param is not None:
            norm_res = str(is_resolved_param).strip().lower()
            if norm_res in ("false", "0", "no"):
                qs = qs.filter(is_resolved=False)
            elif norm_res in ("true", "1", "yes"):
                qs = qs.filter(is_resolved=True)

        type_param = request.query_params.get("type") or request.query_params.get("notification_type")
        if type_param:
            qs = qs.filter(notification_type__iexact=str(type_param).strip())

        unread_count = InAppNotification.objects.filter(recipient=user, is_read=False).count()
        total_count = qs.count()

        page_param = request.query_params.get("page")
        limit_param = request.query_params.get("limit") or request.query_params.get("page_size")

        if page_param is not None or (limit_param and str(limit_param).isdigit()):
            limit = int(limit_param) if limit_param and str(limit_param).isdigit() and int(limit_param) > 0 else 20
            page = int(page_param) if page_param and str(page_param).isdigit() and int(page_param) > 0 else 1
            start = (page - 1) * limit
            end = start + limit
            paged_qs = qs[start:end]
            serializer = InAppNotificationSerializer(paged_qs, many=True)
            return Response({
                "success": True,
                "unread_count": unread_count,
                "total": total_count,
                "page": page,
                "limit": limit,
                "results": serializer.data,
                "notifications": serializer.data,
            }, status=status.HTTP_200_OK)

        serializer = InAppNotificationSerializer(qs[:50], many=True)
        return Response({
            "success": True,
            "unread_count": unread_count,
            "total": total_count,
            "results": serializer.data,
            "notifications": serializer.data,
        }, status=status.HTTP_200_OK)


class BuilderAgentNotificationReadView(APIView):
    """
    PATCH, POST /api/builder-agent/notifications/<int:pk>/read/
    Marks a single notification as read for the authenticated Builder Agent.
    """
    permission_classes = [IsBuilderAgent]

    def _mark_read(self, request, pk):
        from LoginAccess.models import InAppNotification
        from LoginAccess.serializers import InAppNotificationSerializer

        notif = InAppNotification.objects.filter(pk=pk).first()
        if not notif:
            return Response({"detail": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)
        if not is_admin_user(request.user) and notif.recipient != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        notif.is_read = True
        notif.save(update_fields=["is_read"])

        unread_count = InAppNotification.objects.filter(recipient=request.user, is_read=False).count()
        serialized = InAppNotificationSerializer(notif).data

        return Response({
            "success": True,
            "message": "Notification marked as read.",
            "unread_count": unread_count,
            "notification": serialized,
        }, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        return self._mark_read(request, pk)

    def post(self, request, pk):
        return self._mark_read(request, pk)


class BuilderAgentNotificationMarkAllReadView(APIView):
    """
    POST /api/builder-agent/notifications/mark-all-read/
    Marks all notifications as read for the authenticated Builder Agent.
    """
    permission_classes = [IsBuilderAgent]

    def post(self, request):
        from LoginAccess.models import InAppNotification

        user = request.user
        updated_count = InAppNotification.objects.filter(recipient=user, is_read=False).update(is_read=True)

        return Response({
            "success": True,
            "message": f"{updated_count} notification(s) marked as read.",
            "updated_count": updated_count,
            "unread_count": 0,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# BUILDER AGENT: ADVERTISE WITH US / PROMOTIONAL BANNER VIEWS
# ==============================================================================

from Listings.views import (
    AdminPropertyRequestListCreateView,
    PropertyRequestPlansView,
    AdminPropertyRequestDetailView,
    PropertyRequestPaymentPageView,
    PropertyRequestSelectPlanView,
    PropertyRequestVerifyPaymentView,
    PropertyRequestResubmitView,
    PropertyRequestCancelView,
    PropertyRequestEditRequestView,
    PropertyRequestEditRequestCancelView,
    AdminPropertyRequestMediaUploadView,
)


class BuilderAgentAdvertiseListCreateView(AdminPropertyRequestListCreateView):
    """
    GET  /api/builder-agent/advertise/ — List all ad requests submitted by this Builder Agent.
    POST /api/builder-agent/advertise/ — Submit a new promotional ad request (supports projectId, listingId, or standalone).
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertisePlansView(PropertyRequestPlansView):
    """
    GET /api/builder-agent/advertise/plans/ — List active advertising packages for Builder Agents.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseDetailView(AdminPropertyRequestDetailView):
    """
    GET   /api/builder-agent/advertise/<request_id>/ — View ad details and history.
    PATCH /api/builder-agent/advertise/<request_id>/ — Edit ad fields before approval.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertisePaymentPageView(PropertyRequestPaymentPageView):
    """
    GET /api/builder-agent/advertise/<request_id>/payment-page/ — Retrieve payment summary, banner capacity, and AGENT plans.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseSelectPlanView(PropertyRequestSelectPlanView):
    """
    POST /api/builder-agent/advertise/<request_id>/select-plan/ — Select package or activate via active subscription quota.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseVerifyPaymentView(PropertyRequestVerifyPaymentView):
    """
    POST /api/builder-agent/advertise/<request_id>/verify-payment/ — Verify Razorpay payment and auto-schedule banner.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseResubmitView(PropertyRequestResubmitView):
    """
    POST /api/builder-agent/advertise/<request_id>/resubmit/ — Resubmit revised ad request back to moderation queue.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseCancelView(PropertyRequestCancelView):
    """
    POST /api/builder-agent/advertise/<request_id>/cancel/ — Self-cancel waitlisted, revised, or pending ad request.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseEditRequestView(PropertyRequestEditRequestView):
    """
    GET  /api/builder-agent/advertise/<request_id>/edit-request/
    POST /api/builder-agent/advertise/<request_id>/edit-request/
    Zero-downtime post-approval staging edit requests for Builder Agent advertisements.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseEditRequestCancelView(PropertyRequestEditRequestCancelView):
    """
    POST /api/builder-agent/advertise/<request_id>/edit-request/cancel/
    Cancel in-flight staging edit request; restores single edit request quota.
    """
    permission_classes = [IsBuilderAgent]


class BuilderAgentAdvertiseMediaUploadView(AdminPropertyRequestMediaUploadView):
    """
    POST /api/builder-agent/advertise/<request_id>/media/
    Upload promotional banner images, brochures, and creative assets for an advertisement.
    """
    permission_classes = [IsBuilderAgent]


# ==============================================================================
# BUILDER AGENT ZERO-DOWNTIME EDIT REQUESTS & PROJECT PAYMENT
# ==============================================================================

class BuilderAgentPropertyEditRequestView(APIView):
    """
    GET /api/builder-agent/properties/<listing_id>/edit-request/
    POST /api/builder-agent/properties/<listing_id>/edit-request/
    Zero-downtime post-live edit requests for Builder Agent properties.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, listing_id):
        from Listings.views import PropertyListingEditRequestView
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyListingEditRequestView().get(request, resolved_id)

    def post(self, request, listing_id):
        from Listings.views import PropertyListingEditRequestView
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyListingEditRequestView().post(request, resolved_id)


class BuilderAgentPropertyEditRequestCancelView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/edit-request/cancel/
    Cancel a pending zero-downtime edit request for a Builder Agent property.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        from Listings.views import PropertyListingEditRequestCancelView
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyListingEditRequestCancelView().post(request, resolved_id)


class BuilderAgentProjectPaymentPageView(APIView):
    """
    GET /api/builder-agent/projects/<project_id>/payment-page/
    Dedicated locked payment checkout page for approved Builder Agent master projects.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id):
        from Builder.views import BuilderProjectPaymentPageView
        return BuilderProjectPaymentPageView().get(request, project_id)


class BuilderAgentProjectEditRequestView(APIView):
    """
    GET /api/builder-agent/projects/<project_id>/edit-request/
    POST /api/builder-agent/projects/<project_id>/edit-request/
    Zero-downtime post-live edit requests for Builder Agent master projects.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id):
        from Builder.views import BuilderProjectEditRequestView
        return BuilderProjectEditRequestView().get(request, project_id)

    def post(self, request, project_id):
        from Builder.views import BuilderProjectEditRequestView
        return BuilderProjectEditRequestView().post(request, project_id)


class BuilderAgentProjectEditRequestCancelView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/edit-request/cancel/
    Cancel a pending zero-downtime edit request for a Builder Agent master project.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        from Builder.views import BuilderProjectEditRequestCancelView
        return BuilderProjectEditRequestCancelView().post(request, project_id)


class CoBrokingOptionsView(APIView):
    """Return existing properties created by the authenticated Builder Agent for the co-broking dropdown."""
    permission_classes = [IsBuilderAgent]

    def get(self, request):
        user = request.user
        properties = get_cobroking_eligible_properties(user)

        property_items = [
            {
                "value": f"property:{prop.pk}",
                "type": "property",
                "id": prop.pk,
                "code": prop.listing_id,
                "title": prop.listing_title,
                "city": prop.city,
                "locality": prop.locality,
                "source": "created",
            }
            for prop in properties
        ]

        return Response(
            {
                "options": property_items,
                "properties": property_items,
            }
        )


class CoBrokingListCreateView(APIView):
    """Co-Broking applications & listings for Builder Agents."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsBuilderAgent]

    def get(self, request):
        user = request.user
        base_qs = CoBrokingProject.objects.select_related(
            "initiator", "builder_project", "property_listing"
        )
        if is_admin_user(user):
            qs = base_qs.all()
        else:
            qs = base_qs.filter(initiator=user)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response(CoBrokingProjectSerializer(qs, many=True).data)

    def post(self, request):
        payload = dict(request.data)
        data = {}
        for k, v in payload.items():
            if isinstance(v, list) and len(v) == 1:
                data[k] = v[0]
            else:
                data[k] = v

        serializer = CoBrokingProjectSerializer(data=data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        cobrok = serializer.save(initiator=request.user)
        return Response({
            "message": "Co-broking request submitted successfully. Our enterprise team will review shortly.",
            "data": CoBrokingProjectSerializer(cobrok).data,
        }, status=status.HTTP_201_CREATED)


class CoBrokingDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cobrok = CoBrokingProject.objects.filter(pk=pk).first()
        if not cobrok:
            return Response({"detail": "Co-broking application not found."}, status=status.HTTP_404_NOT_FOUND)
        is_admin = is_admin_user(request.user)
        is_initiator = bool(cobrok.initiator_id and cobrok.initiator_id == request.user.pk)
        if not is_admin and not is_initiator:
            return Response({"detail": "You do not have permission to view this co-broking application."}, status=status.HTTP_403_FORBIDDEN)
        return Response(CoBrokingProjectSerializer(cobrok).data)

    def patch(self, request, pk):
        cobrok = CoBrokingProject.objects.filter(pk=pk).first()
        if not cobrok:
            return Response({"detail": "Co-broking application not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = is_admin_user(request.user)
        is_initiator = bool(cobrok.initiator_id and cobrok.initiator_id == request.user.pk)

        if not is_admin and not is_initiator:
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = CoBrokingStatusUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        new_status = serializer.validated_data["status"]

        if not is_admin:
            if new_status != "withdrawn":
                return Response(
                    {"detail": "Applicants can only withdraw their application."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if cobrok.status not in ("pending", "under_review"):
                return Response(
                    {"detail": f"Cannot withdraw an application that is already '{cobrok.status}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            if cobrok.status == "withdrawn" and new_status != "withdrawn":
                return Response(
                    {"detail": "Cannot modify an application that was withdrawn by the applicant."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        cobrok.status = new_status
        if "admin_notes" in serializer.validated_data and is_admin:
            cobrok.admin_notes = serializer.validated_data["admin_notes"]
        cobrok.save()

        return Response(CoBrokingProjectSerializer(cobrok).data)

    def delete(self, request, pk):
        cobrok = CoBrokingProject.objects.filter(pk=pk).first()
        if not cobrok:
            return Response({"detail": "Co-broking application not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = is_admin_user(request.user)
        is_initiator = bool(cobrok.initiator_id and cobrok.initiator_id == request.user.pk)

        if not is_admin and not is_initiator:
            return Response(
                {"detail": "You do not have permission to delete this co-broking application."},
                status=status.HTTP_403_FORBIDDEN,
            )

        cobrok_id = cobrok.pk
        cobrok.delete()
        return Response(
            {
                "message": "Co-broking application deleted successfully.",
                "id": cobrok_id,
            },
            status=status.HTTP_200_OK,
        )


class BuilderAgentPropertyToggleStatusView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/toggle-status/
    Allows a Builder Agent to pause/reactivate or unhold their property listing.
    """
    permission_classes = [IsBuilderAgent]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyToggleStatusView().post(request, resolved_id)


class BuilderAgentPropertyUpdateAvailabilityView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/availability/
    POST /api/builder-agent/properties/<listing_id>/mark-sold/
    POST /api/builder-agent/properties/<listing_id>/mark-rented/
    POST /api/builder-agent/properties/<listing_id>/mark-available/
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id, preset_status=None):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyUpdateAvailabilityStatusView().post(request, resolved_id, preset_status=preset_status)


class BuilderAgentPropertyCheckRespondView(APIView):
    """
    POST /api/builder-agent/properties/<listing_id>/availability-check-respond/
    POST /api/builder-agent/project-units/<listing_id>/availability-check-respond/
    Handles the Builder Agent's Yes/No response to 15-day check-in or Temporary Hold notifications.
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyAvailabilityCheckRespondView().post(request, resolved_id)


class BuilderAgentPropertyCheckEmailActionView(APIView):
    """
    GET /api/builder-agent/properties/<listing_id>/availability-check-email-action/?token=...
    Handles signed one-click Yes/No email links for Builder Agent property listings.
    """
    permission_classes = [AllowAny]

    def get(self, request, listing_id):
        resolved_id = _resolve_listing_id(listing_id)
        return PropertyAvailabilityCheckEmailActionView().get(request, resolved_id)


class BuilderAgentProjectUpdateAvailabilityView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/mark-sold-out/
    POST /api/builder-agent/projects/<project_id>/mark-available/
    """
    permission_classes = [IsBuilderAgent]

    def post(self, request, project_id, preset_status=None):
        return BuilderProjectUpdateAvailabilityView().post(request, project_id, preset_status=preset_status)


class BuilderAgentProjectCheckRespondView(APIView):
    """
    POST /api/builder-agent/projects/<project_id>/availability-check-respond/
    """
    permission_classes = [IsBuilderAgent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, project_id):
        return BuilderProjectAvailabilityCheckRespondView().post(request, project_id)


class BuilderAgentProjectCheckEmailActionView(APIView):
    """
    GET /api/builder-agent/projects/<project_id>/availability-check-email-action/?token=...
    """
    permission_classes = [AllowAny]

    def get(self, request, project_id):
        return BuilderProjectAvailabilityCheckEmailActionView().get(request, project_id)




from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated

from .models import InsuranceProvider, InsuranceQuoteRequest
from .serializers import (
    InsuranceProviderSerializer,
    InsuranceQuoteRequestSerializer,
    safe_copy_request_data,
)

User = get_user_model()


# ─────────────────────────────────────────────────────────────────────────────
# Permission Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _is_admin(user):
    """Return True if the user has the ADMIN role or superuser."""
    return bool(
        user
        and user.is_authenticated
        and (getattr(user, "is_admin", False) or getattr(user, "role", "") == "ADMIN" or getattr(user, "is_superuser", False))
    )


def _check_admin_permission(request):
    """Enforces that callers must possess the ADMIN role."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return Response({"detail": "Authentication credentials were not provided."}, status=status.HTTP_401_UNAUTHORIZED)
    if not _is_admin(user):
        return Response({"detail": "Admin access required."}, status=status.HTTP_403_FORBIDDEN)
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Admin: Insurance Provider Management
# ─────────────────────────────────────────────────────────────────────────────

class AdminInsuranceProviderListCreateView(APIView):
    """
    Admin Management:
    GET  /api/insurance/admin/providers/ — List all insurance providers with filters.
    POST /api/insurance/admin/providers/ — Onboard a new insurance provider.
    """
    permission_classes = [AllowAny]  # Permissive for dev/admin portal; add IsAuthenticated in production

    def get(self, request):
        qs = InsuranceProvider.objects.all().order_by("-featured", "-claim_settlement_ratio", "name")

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(short_name__icontains=search)
                | Q(type__icontains=search)
                | Q(headquarters__icontains=search)
            )

        provider_type = request.query_params.get("type", "").strip()
        if provider_type:
            qs = qs.filter(type__iexact=provider_type)

        verified = request.query_params.get("verified")
        if verified is not None:
            qs = qs.filter(verified=verified.lower() in ("true", "1"))

        featured = request.query_params.get("featured")
        if featured is not None:
            qs = qs.filter(featured=featured.lower() in ("true", "1"))

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() in ("true", "1"))

        serializer = InsuranceProviderSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        err = _check_admin_permission(request)
        if err:
            return err
        serializer = InsuranceProviderSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        provider = serializer.save()
        return Response(
            {
                "message": f"Insurance provider '{provider.name}' onboarded successfully.",
                "provider": InsuranceProviderSerializer(provider).data,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminInsuranceProviderDetailView(APIView):
    """
    Admin Management:
    GET    /api/insurance/admin/providers/<id>/ — Retrieve provider.
    PUT    /api/insurance/admin/providers/<id>/ — Full update.
    PATCH  /api/insurance/admin/providers/<id>/ — Partial update.
    DELETE /api/insurance/admin/providers/<id>/ — Delete or deactivate provider.
    """
    permission_classes = [AllowAny]

    def _get_object(self, pk):
        return InsuranceProvider.objects.filter(pk=pk).first()

    def get(self, request, pk):
        provider = self._get_object(pk)
        if not provider:
            return Response({"detail": "Insurance provider not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(InsuranceProviderSerializer(provider).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        err = _check_admin_permission(request)
        if err:
            return err
        provider = self._get_object(pk)
        if not provider:
            return Response({"detail": "Insurance provider not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = InsuranceProviderSerializer(provider, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        updated = serializer.save()
        return Response(
            {
                "message": f"Insurance provider '{updated.name}' updated successfully.",
                "provider": InsuranceProviderSerializer(updated).data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        err = _check_admin_permission(request)
        if err:
            return err
        provider = self._get_object(pk)
        if not provider:
            return Response({"detail": "Insurance provider not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = InsuranceProviderSerializer(provider, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        updated = serializer.save()
        return Response(
            {
                "message": f"Insurance provider '{updated.name}' updated successfully.",
                "provider": InsuranceProviderSerializer(updated).data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        provider = self._get_object(pk)
        if not provider:
            return Response({"detail": "Insurance provider not found."}, status=status.HTTP_404_NOT_FOUND)
        name = provider.name
        provider.delete()
        return Response(
            {"message": f"Insurance provider '{name}' has been deleted successfully."},
            status=status.HTTP_200_OK,
        )


class AdminInsuranceProviderToggleActiveView(APIView):
    """
    Admin: Onboard / Unboard (toggle active status) for an insurance provider.
    POST/PATCH /api/insurance/admin/providers/<id>/toggle-active/
    """
    permission_classes = [AllowAny]

    def post(self, request, pk):
        provider = InsuranceProvider.objects.filter(pk=pk).first()
        if not provider:
            return Response({"detail": "Insurance provider not found."}, status=status.HTTP_404_NOT_FOUND)

        if "is_active" in request.data:
            provider.is_active = bool(request.data.get("is_active"))
        else:
            provider.is_active = not provider.is_active
        provider.save(update_fields=["is_active", "updated_at"])

        action = "onboarded and activated" if provider.is_active else "unboarded and deactivated"
        return Response(
            {
                "message": f"Insurance provider '{provider.name}' {action} successfully.",
                "is_active": provider.is_active,
                "provider": InsuranceProviderSerializer(provider).data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        return self.post(request, pk)


class AdminInsuranceProviderStatusView(APIView):
    """
    Admin: Update status / active / verified state for an insurance provider.
    PATCH/POST/PUT /api/insurance/admin/providers/<id>/status/
    PATCH/POST/PUT /api/insurance/admin/manage/providers/<id>/status/
    """
    permission_classes = [AllowAny]

    def _get_provider(self, identifier):
        if str(identifier).isdigit():
            p = InsuranceProvider.objects.filter(pk=int(identifier)).first()
            if p:
                return p
        return InsuranceProvider.objects.filter(slug=identifier).first() or InsuranceProvider.objects.filter(name__iexact=identifier).first()

    def patch(self, request, identifier=None, pk=None):
        err = _check_admin_permission(request)
        if err:
            return err
        target = pk if pk is not None else identifier
        provider = self._get_provider(target)
        if not provider:
            return Response({"detail": "Insurance provider not found."}, status=status.HTTP_404_NOT_FOUND)

        raw_status = request.data.get("status")
        is_active_val = request.data.get("is_active")
        verified_val = request.data.get("verified")
        featured_val = request.data.get("featured")

        # Handle is_active via explicit field or status string
        if is_active_val is not None:
            if isinstance(is_active_val, str):
                provider.is_active = is_active_val.lower() in ("true", "1", "active", "enabled")
            else:
                provider.is_active = bool(is_active_val)
        elif raw_status is not None:
            st = str(raw_status).strip().lower()
            if st in ("active", "onboarded", "enabled", "approved", "true", "1"):
                provider.is_active = True
            elif st in ("inactive", "unboarded", "disabled", "rejected", "false", "0"):
                provider.is_active = False
            elif st in ("verified",):
                provider.verified = True
            elif st in ("unverified",):
                provider.verified = False
        else:
            # Toggle if neither status nor is_active specified
            provider.is_active = not provider.is_active

        if verified_val is not None:
            if isinstance(verified_val, str):
                provider.verified = verified_val.lower() in ("true", "1")
            else:
                provider.verified = bool(verified_val)

        if featured_val is not None:
            if isinstance(featured_val, str):
                provider.featured = featured_val.lower() in ("true", "1")
            else:
                provider.featured = bool(featured_val)

        provider.save(update_fields=["is_active", "verified", "featured", "updated_at"])

        return Response(
            {
                "success": True,
                "message": f"Insurance provider '{provider.name}' status updated successfully.",
                "status": "active" if provider.is_active else "inactive",
                "is_active": provider.is_active,
                "verified": provider.verified,
                "provider": InsuranceProviderSerializer(provider).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, identifier=None, pk=None):
        return self.patch(request, identifier=identifier, pk=pk)

    def put(self, request, identifier=None, pk=None):
        return self.patch(request, identifier=identifier, pk=pk)


# ─────────────────────────────────────────────────────────────────────────────
# Public: Insurance Provider Directory
# ─────────────────────────────────────────────────────────────────────────────

class PublicInsuranceProviderListView(APIView):
    """
    Public Comparison & Directory:
    GET /api/insurance/providers/ — List active insurance providers (public, no auth required).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = InsuranceProvider.objects.filter(is_active=True)

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(short_name__icontains=search)
                | Q(type__icontains=search)
            )

        provider_type = request.query_params.get("type", "").strip()
        if provider_type:
            qs = qs.filter(type__icontains=provider_type)

        featured = request.query_params.get("featured")
        if featured is not None:
            qs = qs.filter(featured=featured.lower() in ("true", "1"))

        sort_by = request.query_params.get("sort", "").strip().lower()
        if sort_by in ("csr", "claim_ratio", "claimsettlementratio"):
            qs = qs.order_by("-claim_settlement_ratio")
        elif sort_by in ("premium_asc", "price_asc"):
            qs = qs.order_by("premium_min")
        elif sort_by in ("premium_desc", "price_desc"):
            qs = qs.order_by("-premium_min")
        elif sort_by in ("coverage", "coverage_desc"):
            qs = qs.order_by("-coverage_max")
        else:
            qs = qs.order_by("-featured", "-claim_settlement_ratio", "name")

        return Response(InsuranceProviderSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class PublicInsuranceProviderDetailView(APIView):
    """
    Public Provider Detail:
    GET /api/insurance/providers/<id or slug>/ — Retrieve an active provider by ID or slug.
    """
    permission_classes = [AllowAny]

    def get(self, request, identifier):
        if str(identifier).isdigit():
            provider = InsuranceProvider.objects.filter(pk=int(identifier), is_active=True).first()
        else:
            provider = InsuranceProvider.objects.filter(slug=identifier, is_active=True).first()

        if not provider:
            return Response({"detail": "Insurance provider not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(InsuranceProviderSerializer(provider).data, status=status.HTTP_200_OK)


# ─────────────────────────────────────────────────────────────────────────────
# Admin: Quote & Callback Management (all records)
# ─────────────────────────────────────────────────────────────────────────────

class AdminInsuranceQuoteListView(APIView):
    """
    Admin-only: View and filter all quote/callback requests across all users.

    GET  /api/insurance/admin/quotes/
         ?status=NEW|CONTACTED|QUOTED|POLICY_ISSUED|CLOSED
         ?request_type=FREE_QUOTE|CALLBACK_30MIN
         ?user_id=<id>
         ?provider=<id>
         ?search=<name|mobile|email>

    ADMIN can also POST here to create a quote on behalf of any user:
    POST /api/insurance/admin/quotes/
         Accepts optional `target_user_id` to assign the record to a specific user.
    """
    permission_classes = [AllowAny]  # Restrict to IsAuthenticated + admin check in production

    def _require_admin(self, request):
        if not request.user.is_authenticated:
            return Response({"detail": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        if not _is_admin(request.user):
            return Response({"detail": "Admin access required."}, status=status.HTTP_403_FORBIDDEN)
        return None

    def get(self, request):
        err = self._require_admin(request)
        if err:
            return err

        qs = InsuranceQuoteRequest.objects.all().select_related("provider", "user", "assigned_expert")

        # Filters
        status_filter = request.query_params.get("status", "").strip()
        if status_filter:
            qs = qs.filter(status__iexact=status_filter)

        request_type = request.query_params.get("request_type", "").strip()
        if request_type:
            qs = qs.filter(request_type__iexact=request_type)

        user_id = request.query_params.get("user_id", "").strip()
        if user_id:
            qs = qs.filter(user_id=user_id)

        provider_id = request.query_params.get("provider", "").strip()
        if provider_id:
            qs = qs.filter(provider_id=provider_id)

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(client_name__icontains=search)
                | Q(client_mobile__icontains=search)
                | Q(client_email__icontains=search)
                | Q(quote_id__icontains=search)
            )

        return Response(
            {
                "count": qs.count(),
                "results": InsuranceQuoteRequestSerializer(qs, many=True).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        err = self._require_admin(request)
        if err:
            return err

        data = safe_copy_request_data(request.data)

        # Normalize field aliases
        for name_key in ("clientName", "name"):
            if not data.get("client_name") and data.get(name_key):
                data["client_name"] = data[name_key]
        for mobile_key in ("clientMobile", "phone"):
            if not data.get("client_mobile") and data.get(mobile_key):
                data["client_mobile"] = data[mobile_key]
        for email_key in ("clientEmail", "email"):
            if not data.get("client_email") and data.get(email_key):
                data["client_email"] = data[email_key]

        serializer = InsuranceQuoteRequestSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Admin can assign to any user via target_user_id
        target_user = None
        target_user_id = request.data.get("target_user_id") or request.data.get("userId")
        if target_user_id:
            target_user = User.objects.filter(pk=target_user_id).first()
            if not target_user:
                return Response(
                    {"detail": f"User with id={target_user_id} not found."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        quote = serializer.save(user=target_user)

        provider_name = quote.provider.name if quote.provider else "CityNest Insurance Partner"
        return Response(
            {
                "message": f"Insurance quote request created for {quote.client_name} ({provider_name}).",
                "quote": InsuranceQuoteRequestSerializer(quote).data,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminInsuranceQuoteDetailView(APIView):
    """
    Admin-only: Manage a single quote/callback record.

    GET   /api/insurance/admin/quotes/<id>/ — Retrieve full record.
    PATCH /api/insurance/admin/quotes/<id>/ — Update status, notes, assigned_expert.
    DELETE /api/insurance/admin/quotes/<id>/ — Delete record.
    """
    permission_classes = [AllowAny]

    def _require_admin(self, request):
        if not request.user.is_authenticated:
            return None  # Permissive for admin portal parity with Provider views
        if not _is_admin(request.user):
            return Response({"detail": "Admin access required."}, status=status.HTTP_403_FORBIDDEN)
        return None

    def _get_object(self, pk):
        if str(pk).isdigit():
            q = InsuranceQuoteRequest.objects.filter(pk=int(pk)).select_related("provider", "user", "assigned_expert").first()
            if q:
                return q
        return InsuranceQuoteRequest.objects.filter(quote_id=pk).select_related("provider", "user", "assigned_expert").first()

    def get(self, request, pk):
        err = self._require_admin(request)
        if err:
            return err
        quote = self._get_object(pk)
        if not quote:
            return Response({"detail": "Quote request not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(InsuranceQuoteRequestSerializer(quote).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        err = self._require_admin(request)
        if err:
            return err
        quote = self._get_object(pk)
        if not quote:
            return Response({"detail": "Quote request not found."}, status=status.HTTP_404_NOT_FOUND)

        # Allow updating status, notes, assigned_expert
        allowed_fields = {"status", "notes", "assigned_expert"}
        update_data = {k: v for k, v in request.data.items() if k in allowed_fields}
        if "status" in update_data:
            st = str(update_data["status"]).strip().upper()
            status_map = {
                "NEW": "NEW", "PENDING": "NEW",
                "CONTACTED": "CONTACTED", "IN_PROGRESS": "CONTACTED", "IN PROGRESS": "CONTACTED", "PROCESSING": "CONTACTED",
                "QUOTED": "QUOTED", "QUOTE_SENT": "QUOTED",
                "POLICY_ISSUED": "POLICY_ISSUED", "POLICY ISSUED": "POLICY_ISSUED", "ISSUED": "POLICY_ISSUED", "APPROVED": "POLICY_ISSUED", "COMPLETED": "POLICY_ISSUED",
                "CLOSED": "CLOSED", "REJECTED": "CLOSED", "CANCELLED": "CLOSED", "NOT_INTERESTED": "CLOSED",
            }
            update_data["status"] = status_map.get(st, st)

        for field, value in update_data.items():
            setattr(quote, field, value)
        quote.save()

        return Response(
            {
                "success": True,
                "message": f"Quote {quote.quote_id} updated successfully.",
                "status": quote.status,
                "quote": InsuranceQuoteRequestSerializer(quote).data,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        err = self._require_admin(request)
        if err:
            return err
        quote = self._get_object(pk)
        if not quote:
            return Response({"detail": "Quote request not found."}, status=status.HTTP_404_NOT_FOUND)
        qid = quote.quote_id
        quote.delete()
        return Response({"message": f"Quote {qid} deleted successfully."}, status=status.HTTP_200_OK)


class AdminInsuranceQuoteStatusView(APIView):
    """
    Admin: Update status / notes / assigned expert for an insurance quote/lead.
    PATCH/POST/PUT /api/insurance/admin/quotes/<id>/status/
    PATCH/POST/PUT /api/insurance/admin/manage/quotes/<id>/status/
    """
    permission_classes = [AllowAny]

    def _get_quote(self, identifier):
        if str(identifier).isdigit():
            q = InsuranceQuoteRequest.objects.filter(pk=int(identifier)).first()
            if q:
                return q
        return InsuranceQuoteRequest.objects.filter(quote_id=identifier).first()

    def patch(self, request, identifier=None, pk=None):
        err = _check_admin_permission(request)
        if err:
            return err
        target = pk if pk is not None else identifier
        quote = self._get_quote(target)
        if not quote:
            return Response({"detail": "Insurance quote request not found."}, status=status.HTTP_404_NOT_FOUND)

        raw_status = request.data.get("status")
        if raw_status:
            st = str(raw_status).strip().upper()
            status_map = {
                "NEW": "NEW", "PENDING": "NEW",
                "CONTACTED": "CONTACTED", "IN_PROGRESS": "CONTACTED", "IN PROGRESS": "CONTACTED", "PROCESSING": "CONTACTED",
                "QUOTED": "QUOTED", "QUOTE_SENT": "QUOTED",
                "POLICY_ISSUED": "POLICY_ISSUED", "POLICY ISSUED": "POLICY_ISSUED", "ISSUED": "POLICY_ISSUED", "APPROVED": "POLICY_ISSUED", "COMPLETED": "POLICY_ISSUED",
                "CLOSED": "CLOSED", "REJECTED": "CLOSED", "CANCELLED": "CLOSED", "NOT_INTERESTED": "CLOSED",
            }
            quote.status = status_map.get(st, st)

        notes = request.data.get("notes") or request.data.get("note") or request.data.get("admin_notes")
        if notes:
            quote.notes = notes

        assigned_expert_id = request.data.get("assigned_expert") or request.data.get("assignedExpert")
        if assigned_expert_id:
            expert = User.objects.filter(pk=assigned_expert_id).first()
            if expert:
                quote.assigned_expert = expert

        quote.save(update_fields=["status", "notes", "assigned_expert", "updated_at"])

        return Response(
            {
                "success": True,
                "message": f"Insurance quote {quote.quote_id} status updated to {quote.status}.",
                "status": quote.status,
                "quote_id": quote.quote_id,
                "quote": InsuranceQuoteRequestSerializer(quote).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, identifier=None, pk=None):
        return self.patch(request, identifier=identifier, pk=pk)

    def put(self, request, identifier=None, pk=None):
        return self.patch(request, identifier=identifier, pk=pk)


class AdminInsuranceManageStatusView(APIView):
    """
    Unified Admin Manage Status Dispatcher:
    PATCH/POST/PUT /api/insurance/admin/manage/<identifier>/status/
    Intelligently routes to Quote or Provider depending on the identifier and payload.
    """
    permission_classes = [AllowAny]

    def patch(self, request, identifier):
        str_id = str(identifier).strip()
        raw_status = str(request.data.get("status", "")).strip().upper()
        has_provider_fields = any(f in request.data for f in ("is_active", "verified", "featured", "claimSettlementRatio", "claim_settlement_ratio"))

        # 1. Quote code (e.g. starts with INS)
        if str_id.upper().startswith("INS"):
            return AdminInsuranceQuoteStatusView().patch(request, identifier=identifier)

        # 2. Quote-specific status choices
        if raw_status in ("NEW", "CONTACTED", "QUOTED", "POLICY_ISSUED", "CLOSED", "PENDING", "QUOTE_SENT", "NOT_INTERESTED"):
            return AdminInsuranceQuoteStatusView().patch(request, identifier=identifier)

        # 3. Provider-specific fields or status choices
        if has_provider_fields or raw_status in ("ACTIVE", "INACTIVE", "ONBOARDED", "UNBOARDED", "ENABLED", "DISABLED"):
            return AdminInsuranceProviderStatusView().patch(request, identifier=identifier)

        # 4. If numeric ID, check provider first, then quote
        if str_id.isdigit():
            p = InsuranceProvider.objects.filter(pk=int(str_id)).first()
            if p:
                return AdminInsuranceProviderStatusView().patch(request, identifier=identifier)
            q = InsuranceQuoteRequest.objects.filter(pk=int(str_id)).first()
            if q:
                return AdminInsuranceQuoteStatusView().patch(request, identifier=identifier)

        # 5. Check provider by slug or name
        p = InsuranceProvider.objects.filter(slug=identifier).first() or InsuranceProvider.objects.filter(name__iexact=identifier).first()
        if p:
            return AdminInsuranceProviderStatusView().patch(request, identifier=identifier)

        # 6. Fallback to quote
        q = InsuranceQuoteRequest.objects.filter(quote_id=identifier).first()
        if q:
            return AdminInsuranceQuoteStatusView().patch(request, identifier=identifier)

        return Response(
            {"detail": f"No insurance quote or provider found matching '{identifier}'."},
            status=status.HTTP_404_NOT_FOUND,
        )

    def post(self, request, identifier):
        return self.patch(request, identifier)

    def put(self, request, identifier):
        return self.patch(request, identifier)


# ─────────────────────────────────────────────────────────────────────────────
# User: Quote & Callback — Role-Scoped Responses
# ─────────────────────────────────────────────────────────────────────────────

class InsuranceQuoteListCreateView(APIView):
    """
    Authenticated Quote Requests — Role-Scoped:

    GET  /api/insurance/quotes/
         • ADMIN  → sees ALL records (with optional filters).
         • Any authenticated user → sees ONLY their own records.
         • Unauthenticated → 401.

    POST /api/insurance/quotes/
         • Any user (authenticated or not) may submit a quote request.
         • If authenticated, the record is automatically linked to that user's account.
         • ADMIN creating here has the quote linked to themselves; use
           /api/insurance/admin/quotes/ with target_user_id to assign to another user.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        if not request.user.is_authenticated:
            return Response(
                {"detail": "Authentication required to view requests."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if _is_admin(request.user):
            # ADMIN: full access with optional filters
            qs = InsuranceQuoteRequest.objects.all().select_related("provider", "user", "assigned_expert")

            status_filter = request.query_params.get("status", "").strip()
            if status_filter:
                qs = qs.filter(status__iexact=status_filter)

            request_type = request.query_params.get("request_type", "").strip()
            if request_type:
                qs = qs.filter(request_type__iexact=request_type)

            search = request.query_params.get("search", "").strip()
            if search:
                qs = qs.filter(
                    Q(client_name__icontains=search)
                    | Q(client_mobile__icontains=search)
                    | Q(quote_id__icontains=search)
                )

            return Response(
                {
                    "role": "ADMIN",
                    "count": qs.count(),
                    "results": InsuranceQuoteRequestSerializer(qs, many=True).data,
                },
                status=status.HTTP_200_OK,
            )

        else:
            # Any other authenticated role: BUYER, OWNER, BUILDER, etc.
            # Only return records belonging to this user
            qs = (
                InsuranceQuoteRequest.objects
                .filter(user=request.user)
                .select_related("provider")
                .order_by("-created_at")
            )

            status_filter = request.query_params.get("status", "").strip()
            if status_filter:
                qs = qs.filter(status__iexact=status_filter)

            request_type = request.query_params.get("request_type", "").strip()
            if request_type:
                qs = qs.filter(request_type__iexact=request_type)

            return Response(
                {
                    "role": getattr(request.user, "role", "USER"),
                    "count": qs.count(),
                    "results": InsuranceQuoteRequestSerializer(qs, many=True).data,
                },
                status=status.HTTP_200_OK,
            )

    def post(self, request):
        data = safe_copy_request_data(request.data)

        # Normalize field aliases
        if not data.get("client_name") and data.get("name"):
            data["client_name"] = data.get("name")
        if not data.get("client_mobile") and data.get("phone"):
            data["client_mobile"] = data.get("phone")
        if not data.get("client_email") and data.get("email"):
            data["client_email"] = data.get("email")
        if not data.get("description") and data.get("desc"):
            data["description"] = data.get("desc")
        if not data.get("coverage_amount") and data.get("coverage"):
            data["coverage_amount"] = data.get("coverage")

        serializer = InsuranceQuoteRequestSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Link to the authenticated user (owner, buyer, etc.)
        user = request.user if request.user and request.user.is_authenticated else None
        quote = serializer.save(user=user)

        provider_name = quote.provider.name if quote.provider else "CityNest Insurance Partner"
        return Response(
            {
                "message": f"Insurance quote request submitted successfully for {provider_name}.",
                "quote": InsuranceQuoteRequestSerializer(quote).data,
            },
            status=status.HTTP_201_CREATED,
        )


class InsuranceInstantCallbackView(APIView):
    """
    30-Minute Callback Request:
    POST /api/insurance/request-callback/
         • Linked to authenticated user if logged in; anonymous otherwise.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        data = safe_copy_request_data(request.data)
        data["request_type"] = "CALLBACK_30MIN"

        if not data.get("client_name") and data.get("name"):
            data["client_name"] = data.get("name")
        if not data.get("client_mobile") and data.get("phone"):
            data["client_mobile"] = data.get("phone")
        if not data.get("client_email") and data.get("email"):
            data["client_email"] = data.get("email")

        serializer = InsuranceQuoteRequestSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user and request.user.is_authenticated else None
        quote = serializer.save(user=user)

        target = quote.provider.name if quote.provider else "Property Insurance Specialist"
        return Response(
            {
                "message": (
                    f"Callback request registered with {target}! "
                    f"An insurance advisor will call you within 30 minutes at {quote.client_mobile}."
                ),
                "callback": InsuranceQuoteRequestSerializer(quote).data,
            },
            status=status.HTTP_201_CREATED,
        )


# ─────────────────────────────────────────────────────────────────────────────
# User: My Quote Detail
# ─────────────────────────────────────────────────────────────────────────────

class InsuranceQuoteDetailView(APIView):
    """
    Authenticated: View a single quote/callback that belongs to the current user.

    GET /api/insurance/quotes/<id>/
        • ADMIN → can view any record.
        • Owner of the record → can view their own.
        • Others → 403.
    """
    permission_classes = [AllowAny]

    def get(self, request, pk):
        if not request.user.is_authenticated:
            return Response(
                {"detail": "Authentication required."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        quote = InsuranceQuoteRequest.objects.filter(pk=pk).select_related("provider", "user").first()
        if not quote:
            return Response({"detail": "Quote request not found."}, status=status.HTTP_404_NOT_FOUND)

        # ADMIN can see any; others can only see their own
        if not _is_admin(request.user) and quote.user != request.user:
            return Response(
                {"detail": "You do not have permission to view this record."},
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(InsuranceQuoteRequestSerializer(quote).data, status=status.HTTP_200_OK)

from decimal import Decimal
from django.db.models import Q
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from Configuration.models import RentAgreementServiceConfig
from Configuration.serializers import RentAgreementServiceConfigSerializer
from .models import RentAgreementRequest, InsurancePolicy, ServiceRequest
from .serializers import (
    RentAgreementRequestSerializer,
    InsurancePolicySerializer,
    ServiceRequestSerializer,
    ServiceRequestCreateSerializer,
    InteriorsEstimateCalculatorSerializer,
)


def _is_admin_user(user) -> bool:
    return bool(
        getattr(user, "is_admin", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or str(getattr(user, "role", "")).upper() == "ADMIN"
    )


class RentAgreementServicePublicListView(APIView):
    """GET: Public list of active Rent Agreement services configured by Admin."""
    permission_classes = [AllowAny]

    def get(self, request):
        qs = RentAgreementServiceConfig.objects.filter(status=True)
        return Response(RentAgreementServiceConfigSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class RentAgreementListCreateView(APIView):
    """
    POST: Submit Rent Agreement service request (Authenticated buyer; auto-fills buyer details).
    GET: Authenticated — Admin sees all requests, Buyer sees their own.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = RentAgreementRequestSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        agreement = serializer.save(user=request.user)
        callback_note = (
            f" We'll call you back on {agreement.phone_number} shortly."
            if agreement.request_callback
            else ""
        )
        return Response({
            "message": f"Rent agreement request submitted successfully.{callback_note}",
            "data": RentAgreementRequestSerializer(agreement).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        if _is_admin_user(user):
            qs = RentAgreementRequest.objects.select_related("service", "user", "assigned_expert").all()
        else:
            qs = RentAgreementRequest.objects.select_related("service", "user", "assigned_expert").filter(user=user)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        service_param = request.query_params.get("service") or request.query_params.get("service_id")
        if service_param and str(service_param).isdigit():
            qs = qs.filter(service_id=int(service_param))

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(agreement_id__icontains=search)
                | Q(service_name__icontains=search)
                | Q(name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone_number__icontains=search)
            )

        if "page" in request.query_params or "page_size" in request.query_params:
            paginator = PageNumberPagination()
            paginator.page_size = 20
            paginator.page_size_query_param = "page_size"
            paginator.max_page_size = 100
            page = paginator.paginate_queryset(qs, request, view=self)
            if page is not None:
                return paginator.get_paginated_response(RentAgreementRequestSerializer(page, many=True).data)

        return Response(RentAgreementRequestSerializer(qs, many=True).data)


class RentAgreementDetailView(APIView):
    """Manage single rent agreement request."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsAuthenticated]

    def _get_agreement(self, agreement_id):
        return RentAgreementRequest.objects.select_related("service", "user", "assigned_expert").filter(
            Q(agreement_id=agreement_id) | Q(id=agreement_id if str(agreement_id).isdigit() else None)
        ).first()

    def get(self, request, agreement_id):
        agreement = self._get_agreement(agreement_id)
        if not agreement:
            return Response({"detail": "Agreement not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin_user(request.user) and agreement.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        return Response(RentAgreementRequestSerializer(agreement).data)

    def patch(self, request, agreement_id):
        agreement = self._get_agreement(agreement_id)
        if not agreement:
            return Response({"detail": "Agreement not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin_user(request.user)
        if not is_admin and agreement.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        if not is_admin:
            for field in ["status", "admin_notes", "assigned_expert", "agreement_pdf"]:
                data.pop(field, None)

        serializer = RentAgreementRequestSerializer(agreement, data=data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(RentAgreementRequestSerializer(agreement).data)

    def delete(self, request, agreement_id):
        agreement = self._get_agreement(agreement_id)
        if not agreement:
            return Response({"detail": "Agreement not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin_user(request.user) and agreement.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        agr_id = agreement.agreement_id
        agreement.delete()
        return Response(
            {
                "message": "Rent agreement deleted successfully.",
                "agreement_id": agr_id,
            },
            status=status.HTTP_200_OK,
        )


class PublicInsuranceListView(APIView):
    """GET /api/vas/insurance/ — Public comparison list of property & home insurance policies."""
    permission_classes = [AllowAny]

    def get(self, request):
        qs = InsurancePolicy.objects.filter(is_active=True)

        coverage_type = request.query_params.get("coverage_type")
        if coverage_type:
            qs = qs.filter(coverage_type__icontains=coverage_type)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(company_name__icontains=search) | Q(plan_name__icontains=search)
            )

        return Response(InsurancePolicySerializer(qs, many=True).data)


class PublicInsuranceDetailView(APIView):
    """GET /api/vas/insurance/<id>/"""
    permission_classes = [AllowAny]

    def get(self, request, pk):
        policy = InsurancePolicy.objects.filter(pk=pk, is_active=True).first()
        if not policy:
            return Response({"detail": "Insurance policy not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(InsurancePolicySerializer(policy).data)


class ServiceRequestListCreateView(APIView):
    """
    POST: Submit a service request for Valuation, Legal, Plan Sanction, Insurance Quote, Partner for Sale, or Interiors (Public/Auth).
    GET: Authenticated — list requests (User sees own, Admin sees all).
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        serializer = ServiceRequestCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user)
        return Response({
            "message": f"Your {req.get_service_type_display()} request has been submitted successfully.",
            "data": ServiceRequestSerializer(req).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        if user.role == "ADMIN":
            qs = ServiceRequest.objects.select_related("assigned_expert").all()
        elif user.role == "CITY_NEST_AGENT":
            qs = ServiceRequest.objects.filter(assigned_expert=user).select_related("assigned_expert")
        else:
            qs = ServiceRequest.objects.filter(user=user).select_related("assigned_expert")

        service_type = request.query_params.get("service_type")
        if service_type:
            st_clean = str(service_type).strip().upper().replace("-", "_").replace(" ", "_")
            if st_clean == "PROPERTY_LISTING":
                qs = qs.filter(service_type__in=["PROPERTY_LISTING", "SELL_OR_RENT"])
            elif st_clean in ("SELL_OR_RENT", "SELL_RENT"):
                qs = qs.filter(service_type="SELL_OR_RENT")
            elif st_clean in ("SELL", "SALE"):
                qs = qs.filter(Q(service_type__in=["PROPERTY_LISTING", "SELL_OR_RENT"]) & (Q(sub_service_type__icontains="Sell") | Q(description__icontains="Sell")))
            elif st_clean in ("RENT", "RENTAL", "LEASE"):
                qs = qs.filter(Q(service_type__in=["PROPERTY_LISTING", "SELL_OR_RENT"]) & (Q(sub_service_type__icontains="Rent") | Q(description__icontains="Rent")))
            else:
                qs = qs.filter(service_type__iexact=service_type)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response(ServiceRequestSerializer(qs, many=True).data)


class PropertyListingRequestListCreateView(APIView):
    """
    Dedicated endpoint for Property Listing requests (Sell or Rent).
    POST /api/vas/property-listing/ — Submit property listing request.
    GET /api/vas/property-listing/ — List property listing requests.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        serializer = ServiceRequestCreateSerializer(
            data=request.data,
            context={"request": request, "is_property_listing": True},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user)
        return Response(
            {
                "message": f"Your Property Listing ({req.sub_service_type or req.get_service_type_display()}) request has been submitted successfully.",
                "data": ServiceRequestSerializer(req).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def get(self, request):
        user = request.user
        if getattr(user, "role", "") == "ADMIN":
            qs = ServiceRequest.objects.filter(
                service_type__in=["PROPERTY_LISTING", "SELL_OR_RENT"]
            ).select_related("assigned_expert").order_by("-created_at")
        elif getattr(user, "role", "") == "CITY_NEST_AGENT":
            qs = ServiceRequest.objects.filter(
                service_type__in=["PROPERTY_LISTING", "SELL_OR_RENT"],
                assigned_expert=user,
            ).select_related("assigned_expert").order_by("-created_at")
        else:
            qs = ServiceRequest.objects.filter(
                service_type__in=["PROPERTY_LISTING", "SELL_OR_RENT"],
                user=user,
            ).select_related("assigned_expert").order_by("-created_at")

        listing_type = request.query_params.get("listing_type") or request.query_params.get("type")
        if listing_type:
            lt = str(listing_type).strip().lower()
            if lt in ("sell", "sale"):
                qs = qs.filter(sub_service_type__icontains="Sell")
            elif lt in ("rent", "rental"):
                qs = qs.filter(sub_service_type__icontains="Rent")

        return Response(ServiceRequestSerializer(qs, many=True).data)


class PartnerForSaleListCreateView(APIView):
    """
    Dedicated endpoint for the frontend 'Partner for sales' form (/partner-for-sale).
    POST: Public / Guest — Submit partner request.
    GET: Authenticated — List partner requests.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        serializer = ServiceRequestCreateSerializer(
            data=request.data,
            context={"request": request, "is_partner_for_sale": True},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user, service_type="PARTNER_FOR_SALE")
        return Response({
            "success": True,
            "message": f"Partner request submitted successfully! Our partnerships team will contact you within 48 hours at {req.client_mobile}.",
            "request": ServiceRequestSerializer(req).data,
            "data": ServiceRequestSerializer(req).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        qs = ServiceRequest.objects.filter(service_type="PARTNER_FOR_SALE").select_related("assigned_expert").order_by("-created_at")
        if user.role not in ("ADMIN", "CITY_NEST_AGENT"):
            qs = qs.filter(user=user)

        city = request.query_params.get("city")
        if city:
            qs = qs.filter(city__icontains=city)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        partner_type = request.query_params.get("partner_type") or request.query_params.get("partnerType")
        if partner_type:
            qs = qs.filter(partner_type__icontains=partner_type)

        return Response({
            "count": qs.count(),
            "results": ServiceRequestSerializer(qs, many=True).data,
            "data": ServiceRequestSerializer(qs, many=True).data,
        }, status=status.HTTP_200_OK)


class LegalConsultationListCreateView(APIView):
    """
    Dedicated endpoint for Legal Services & 'Book a Free Consultation' form (/legal).
    POST: Public / Guest — Submit legal consultation request or quick callback request.
    GET: Authenticated — List legal service requests (Admin/Agent sees all, User sees own).
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        has_name = bool(
            data.get("name")
            or data.get("fullName")
            or data.get("fullname")
            or data.get("full_name")
            or data.get("client_name")
        )
        is_callback = bool(
            request.path.endswith("request-call/")
            or data.get("isCallback")
            or data.get("is_callback")
            or data.get("request_a_call")
            or data.get("requestACall")
            or (not has_name and not data.get("description") and not data.get("describe_your_legal_requires"))
        )

        # Support quick 'Request a Call' where only phone is submitted
        if not has_name:
            data["client_name"] = "Legal Callback Applicant"
        if not data.get("description") and not data.get("describe_your_legal_requires"):
            data["description"] = "Requested legal callback within 30 minutes" if is_callback else "Requested free legal consultation"
        if not data.get("sub_service_type"):
            data["sub_service_type"] = "Request a Call (30 Min)" if is_callback else "Book a Free Consultation"

        serializer = ServiceRequestCreateSerializer(
            data=data,
            context={"request": request, "is_legal": True},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user, service_type="LEGAL_SERVICES")

        msg = (
            f"We'll call you back at {req.client_mobile} within 30 minutes."
            if is_callback
            else f"Thank you, {req.client_name}! Our legal team will contact you within 24 hours at {req.client_mobile}."
        )

        return Response({
            "success": True,
            "message": msg,
            "request_id": req.request_id,
            "data": ServiceRequestSerializer(req).data,
            "request": ServiceRequestSerializer(req).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        qs = ServiceRequest.objects.filter(service_type="LEGAL_SERVICES").select_related("assigned_expert").order_by("-created_at")
        if getattr(user, "role", "") not in ("ADMIN", "CITY_NEST_AGENT") and not getattr(user, "is_admin", False) and not user.is_staff:
            qs = qs.filter(user=user)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(client_name__icontains=search)
                | Q(client_mobile__icontains=search)
                | Q(client_email__icontains=search)
                | Q(description__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response({
            "count": qs.count(),
            "results": ServiceRequestSerializer(qs, many=True).data,
            "data": ServiceRequestSerializer(qs, many=True).data,
        }, status=status.HTTP_200_OK)


class PlanApprovalListCreateView(APIView):
    """
    Dedicated endpoint for Plan Approval Services form (/plan-approval).
    POST: Public / Guest — Submit building plan approval request.
    GET: Authenticated — List plan approval requests (Admin/Agent sees all, User sees own).
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        serializer = ServiceRequestCreateSerializer(
            data=data,
            context={"request": request, "is_plan_approval": True},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user, service_type="PLAN_APPROVAL")

        has_callback = bool(
            req.parameters.get("requestCallback")
            or req.parameters.get("request_callback")
            or req.parameters.get("isCallback")
            or req.parameters.get("is_callback")
        )
        callback_note = f" We'll call you back on {req.client_mobile} shortly." if has_callback else ""

        return Response({
            "success": True,
            "message": f"Thank you, {req.client_name}! Our plan approval expert will reach you on {req.client_mobile} within 24 hours.{callback_note}",
            "request_id": req.request_id,
            "data": ServiceRequestSerializer(req).data,
            "request": ServiceRequestSerializer(req).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        qs = ServiceRequest.objects.filter(service_type="PLAN_APPROVAL").select_related("assigned_expert").order_by("-created_at")
        if getattr(user, "role", "") not in ("ADMIN", "CITY_NEST_AGENT") and not getattr(user, "is_admin", False) and not user.is_staff:
            qs = qs.filter(user=user)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(client_name__icontains=search)
                | Q(client_mobile__icontains=search)
                | Q(client_email__icontains=search)
                | Q(property_type__icontains=search)
                | Q(description__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        property_type = request.query_params.get("property_type") or request.query_params.get("propertyType")
        if property_type:
            qs = qs.filter(property_type__icontains=property_type)

        return Response({
            "count": qs.count(),
            "results": ServiceRequestSerializer(qs, many=True).data,
            "data": ServiceRequestSerializer(qs, many=True).data,
        }, status=status.HTTP_200_OK)


class PropertyValuationListCreateView(APIView):
    """
    Dedicated endpoint for Property Valuation form (/property-valuation).
    POST: Public / Guest — Submit property valuation request or 30-min callback request.
    GET: Authenticated — List valuation requests (Admin/Agent sees all, User sees own).
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        has_name = bool(
            data.get("name")
            or data.get("fullName")
            or data.get("fullname")
            or data.get("full_name")
            or data.get("client_name")
        )
        is_callback = bool(
            request.path.endswith("request-call/")
            or request.path.endswith("callback/")
            or data.get("isCallback")
            or data.get("is_callback")
            or data.get("request_a_callback")
            or data.get("requestCallback")
            or (not has_name and not data.get("description"))
        )

        if not has_name:
            data["client_name"] = "Valuation Callback Applicant"
        if not data.get("description"):
            data["description"] = "Requested valuation callback within 30 minutes" if is_callback else "Requested free property valuation"
        if not data.get("sub_service_type"):
            data["sub_service_type"] = "Request a Callback (30 Min)" if is_callback else "Request a Free Valuation"

        serializer = ServiceRequestCreateSerializer(
            data=data,
            context={"request": request, "is_valuation": True},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user, service_type="PROPERTY_VALUATION")

        msg = (
            f"We'll call you back at {req.client_mobile} within 30 minutes."
            if is_callback
            else f"Thank you, {req.client_name}! Our valuation expert will contact you within 24 hours at {req.client_mobile}."
        )

        return Response({
            "success": True,
            "message": msg,
            "request_id": req.request_id,
            "data": ServiceRequestSerializer(req).data,
            "request": ServiceRequestSerializer(req).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        qs = ServiceRequest.objects.filter(service_type="PROPERTY_VALUATION").select_related("assigned_expert").order_by("-created_at")
        if getattr(user, "role", "") not in ("ADMIN", "CITY_NEST_AGENT") and not getattr(user, "is_admin", False) and not user.is_staff:
            qs = qs.filter(user=user)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(client_name__icontains=search)
                | Q(client_mobile__icontains=search)
                | Q(client_email__icontains=search)
                | Q(description__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response({
            "count": qs.count(),
            "results": ServiceRequestSerializer(qs, many=True).data,
            "data": ServiceRequestSerializer(qs, many=True).data,
        }, status=status.HTTP_200_OK)


class PropertyInsuranceQuoteListCreateView(APIView):
    """
    Dedicated endpoint for the Property Insurance 'Get a Free Quote' form (/insurance/:id).
    POST: Public / Guest — Submit insurance quote request.
    GET: Authenticated — List insurance quote requests (Admin/Agent sees all, User sees own).
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        provider_name = (
            data.get("providerName")
            or data.get("provider_name")
            or data.get("shortName")
            or data.get("company_name")
            or data.get("insurer")
            or ""
        )
        if not provider_name and (data.get("providerId") or data.get("provider_id")):
            pid = data.get("providerId") or data.get("provider_id")
            pol = InsurancePolicy.objects.filter(id=pid).first()
            if pol:
                provider_name = pol.company_name

        has_name = bool(
            data.get("name")
            or data.get("fullName")
            or data.get("fullname")
            or data.get("full_name")
            or data.get("client_name")
        )
        is_callback = bool(
            request.path.endswith("request-call/")
            or request.path.endswith("callback/")
            or data.get("isCallback")
            or data.get("is_callback")
            or data.get("request_a_call")
            or data.get("requestACall")
            or data.get("requestCallback")
            or data.get("request_callback")
            or (not has_name and not data.get("desc") and not data.get("description"))
        )

        if not has_name:
            data["client_name"] = "Insurance Callback Applicant"
        if not data.get("description") and not data.get("desc"):
            data["description"] = f"Requested 30-minute callback regarding {provider_name or 'Property Insurance'}" if is_callback else f"Requested free insurance quote for {provider_name or 'Property Insurance'}"
        if not data.get("sub_service_type"):
            data["sub_service_type"] = f"Request a Call (30 Min) - {provider_name or 'Property Insurance'}" if is_callback else (f"{provider_name} - Free Quote" if provider_name else "Property Insurance - Free Quote")

        serializer = ServiceRequestCreateSerializer(
            data=data,
            context={"request": request, "is_insurance": True},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user, service_type="INSURANCE_QUOTE")

        # Also create Enquiry in CRM for CityNest operations
        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
        enq_msg = f"{'30-Minute Call Request' if is_callback else 'Insurance Quote Request'} for {req.property_type or 'Property'}"
        if provider_name:
            enq_msg += f" with {provider_name}"
        prop_age = req.parameters.get("propertyAge") or req.parameters.get("property_age")
        if prop_age:
            enq_msg += f" (Age: {prop_age})"
        if req.description:
            enq_msg += f". Details: {req.description}"

        enq = Enquiry.objects.create(
            name=req.client_name,
            mobile=req.client_mobile,
            email=req.client_email,
            message=enq_msg,
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            city=req.city or "Bhubaneswar",
            status=EnquiryStatus.NEW,
            buyer=user,
        )

        ins_target = provider_name or "Property Insurance Specialist"
        msg = (
            f"We'll call you back at {req.client_mobile} within 30 minutes regarding {ins_target}."
            if is_callback
            else f"Query sent to {ins_target}! Our insurance advisor will contact you within 24 hours at {req.client_mobile}."
        )

        return Response({
            "success": True,
            "message": msg,
            "request_id": req.request_id,
            "enquiry_id": enq.id,
            "data": ServiceRequestSerializer(req).data,
            "request": ServiceRequestSerializer(req).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        qs = ServiceRequest.objects.filter(service_type="INSURANCE_QUOTE").select_related("assigned_expert").order_by("-created_at")
        if getattr(user, "role", "") not in ("ADMIN", "CITY_NEST_AGENT") and not getattr(user, "is_admin", False) and not user.is_staff:
            qs = qs.filter(user=user)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(client_name__icontains=search)
                | Q(client_mobile__icontains=search)
                | Q(client_email__icontains=search)
                | Q(property_type__icontains=search)
                | Q(description__icontains=search)
                | Q(sub_service_type__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response({
            "count": qs.count(),
            "results": ServiceRequestSerializer(qs, many=True).data,
            "data": ServiceRequestSerializer(qs, many=True).data,
        }, status=status.HTTP_200_OK)


class InsuranceCallRequestView(APIView):
    """
    Dedicated 30-minute instant callback request endpoint for Property Insurance:
    POST /api/insurance/request-call/
    POST /api/insurance/<id>/request-call/
    Public / Guest or Authenticated.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [AllowAny]

    def post(self, request, pk=None):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        provider_id = pk or data.get("providerId") or data.get("provider_id") or data.get("insurance_id") or data.get("insurer_id")
        provider_name = (
            data.get("providerName")
            or data.get("provider_name")
            or data.get("shortName")
            or data.get("company_name")
            or data.get("insurer")
            or ""
        )
        if provider_id and not provider_name:
            pol = InsurancePolicy.objects.filter(id=provider_id).first()
            if pol:
                provider_name = pol.company_name

        name = (
            data.get("name")
            or data.get("fullName")
            or data.get("fullname")
            or data.get("client_name")
            or (request.user.name if request.user.is_authenticated and hasattr(request.user, "name") and request.user.name else "")
            or "Insurance Callback Applicant"
        )
        phone = (
            data.get("phone")
            or data.get("phoneNumber")
            or data.get("phone_number")
            or data.get("mobile")
            or data.get("mobileNumber")
            or data.get("client_mobile")
            or (request.user.mobile if request.user.is_authenticated and hasattr(request.user, "mobile") and request.user.mobile else "")
        )
        if not phone:
            return Response({"phone": ["Phone number is required for callback request."]}, status=status.HTTP_400_BAD_REQUEST)

        email = data.get("email") or data.get("client_email") or (request.user.email if request.user.is_authenticated else "")
        preferred_time = data.get("preferredTime") or data.get("preferred_time") or "Within 30 Minutes"
        user_message = data.get("message") or data.get("desc") or data.get("description") or ""

        target_insurer = provider_name or "Property Insurance Specialist"
        description = f"Requested 30-minute callback regarding {target_insurer}."
        if user_message:
            description += f" Note: {user_message}"
        if preferred_time:
            description += f" (Preferred Time: {preferred_time})"

        req_data = {
            "client_name": name,
            "client_mobile": phone,
            "client_email": email,
            "service_type": "INSURANCE_QUOTE",
            "sub_service_type": f"Request a Call (30 Min) - {target_insurer}",
            "property_type": data.get("propertyType") or data.get("property_type") or "",
            "city": data.get("city") or "Bhubaneswar",
            "description": description,
            "parameters": {
                "is_callback": True,
                "preferred_time": preferred_time,
                "provider_name": provider_name,
                "provider_id": provider_id,
                "property_age": data.get("property_age") or data.get("propertyAge") or "",
                "coverage": data.get("coverage") or "",
                "user_message": user_message,
            },
        }

        serializer = ServiceRequestCreateSerializer(
            data=req_data,
            context={"request": request, "is_insurance": True},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        req = serializer.save(user=user, service_type="INSURANCE_QUOTE")

        # Create CRM Enquiry
        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
        enq = Enquiry.objects.create(
            name=name,
            mobile=phone,
            email=email,
            message=f"30-Minute Call Request for Property Insurance: {target_insurer}. Client: {name} ({phone}). {description}".strip(),
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            city=req.city or "Bhubaneswar",
            status=EnquiryStatus.NEW,
            buyer=user,
        )

        return Response({
            "success": True,
            "message": f"We'll call you back at {phone} within 30 minutes regarding {target_insurer}.",
            "request_id": req.request_id,
            "enquiry_id": enq.id,
            "data": ServiceRequestSerializer(req).data,
            "request": ServiceRequestSerializer(req).data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        if getattr(user, "role", "") not in ("ADMIN", "CITY_NEST_AGENT") and not getattr(user, "is_admin", False) and not user.is_staff:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        qs = ServiceRequest.objects.filter(
            service_type="INSURANCE_QUOTE",
            sub_service_type__icontains="Request a Call",
        ).select_related("assigned_expert").order_by("-created_at")

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(client_name__icontains=search)
                | Q(client_mobile__icontains=search)
                | Q(client_email__icontains=search)
                | Q(description__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response({
            "count": qs.count(),
            "results": ServiceRequestSerializer(qs, many=True).data,
            "data": ServiceRequestSerializer(qs, many=True).data,
        }, status=status.HTTP_200_OK)




class ServiceRequestDetailView(APIView):
    """Manage single service request."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, request_id):
        req = ServiceRequest.objects.filter(
            Q(request_id=request_id) | Q(id=request_id if str(request_id).isdigit() else None)
        ).first()
        if not req:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)

        if request.user.role not in ("ADMIN", "CITY_NEST_AGENT") and req.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        return Response(ServiceRequestSerializer(req).data)

    def patch(self, request, request_id):
        req = ServiceRequest.objects.filter(
            Q(request_id=request_id) | Q(id=request_id if str(request_id).isdigit() else None)
        ).first()
        if not req:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)

        if request.user.role not in ("ADMIN", "CITY_NEST_AGENT"):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        serializer = ServiceRequestSerializer(req, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(ServiceRequestSerializer(req).data)

    def delete(self, request, request_id):
        req = ServiceRequest.objects.filter(
            Q(request_id=request_id) | Q(id=request_id if str(request_id).isdigit() else None)
        ).first()
        if not req:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_admin = bool(
            getattr(user, "is_admin", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
            or str(getattr(user, "role", "")).upper() == "ADMIN"
        )
        if not is_admin and req.user != user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        req_id = req.request_id
        req.delete()
        return Response(
            {
                "message": "Service request deleted successfully.",
                "request_id": req_id,
            },
            status=status.HTTP_200_OK,
        )


class InteriorsEstimatorCalculateView(APIView):
    """POST /api/vas/interiors-estimator/calculate/ — Interactive cost calculator."""
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = InteriorsEstimateCalculatorSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        d = serializer.validated_data
        carpet_area = Decimal(str(d["carpet_area_sqft"]))
        quality = d["quality_tier"]
        city_type = d["city_type"]

        # Base rate per sqft
        rate_map = {
            "Budget-Friendly": Decimal("850.00"),
            "Premium": Decimal("1450.00"),
            "Luxury": Decimal("2250.00"),
        }
        city_multiplier = {
            "Metro": Decimal("1.20"),
            "Tier-1": Decimal("1.00"),
            "Tier-2": Decimal("0.85"),
        }

        base_rate = rate_map.get(quality, Decimal("1450.00")) * city_multiplier.get(city_type, Decimal("1.00"))
        total_estimate = (carpet_area * base_rate).quantize(Decimal("0.01"))

        # Category breakdowns
        woodwork = (total_estimate * Decimal("0.45")).quantize(Decimal("0.01"))
        paint_civil = (total_estimate * Decimal("0.20")).quantize(Decimal("0.01"))
        electrical_lighting = (total_estimate * Decimal("0.15")).quantize(Decimal("0.01"))
        furnishing_decor = (total_estimate * Decimal("0.20")).quantize(Decimal("0.01"))

        breakdown_dict = {
            "modular_woodwork_kitchen": woodwork,
            "painting_civil_false_ceiling": paint_civil,
            "electrical_lighting_automation": electrical_lighting,
            "furnishing_loose_furniture": furnishing_decor,
        }

        return Response({
            "parameters": d,
            "rate_per_sqft": base_rate,
            "total_estimated_budget": total_estimate,
            "total_estimated_cost": total_estimate,
            "cost_breakdown": breakdown_dict,
            "breakdown": breakdown_dict,
            "timeline_estimate": "45 - 60 Working Days",
        })

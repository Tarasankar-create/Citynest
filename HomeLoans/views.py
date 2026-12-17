from decimal import Decimal
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from CityNest.validators import validate_mobile_number, validate_required_name
from LoginAccess.permissions import IsPlatformAdmin
from .models import BankPartner, BankListing, HomeLoanApplication, LoanProduct, LoanType
from .serializers import (
    BankListingSerializer,
    BankPartnerDetailSerializer,
    BankPartnerListSerializer,
    CheckEligibilityInputSerializer,
    EMICalculatorInputSerializer,
    HomeLoanApplicationCreateSerializer,
    HomeLoanApplicationSerializer,
)


def _is_admin(user):
    """Unified check for platform administrative privileges."""
    if not user or not user.is_authenticated:
        return False
    return bool(
        getattr(user, "is_admin", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or str(getattr(user, "role", "")).upper() == "ADMIN"
    )


class AdminBankListingListCreateView(APIView):
    """
    GET:  List bank listings (Public/AllowAny on /api/bank-listing(s)/, Authenticated on /admin/ paths).
          Supports ?search=, ?sub_loan_type=, and ?is_active=.
    POST: Create a new bank listing (Admin only).
    """
    def get_permissions(self):
        if self.request.method == "GET":
            if "/admin/" in (self.request.path or ""):
                return [IsAuthenticated()]
            return [AllowAny()]
        return [IsPlatformAdmin()]

    def get(self, request):
        qs = BankListing.objects.all()
        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(bank_name__icontains=search)
                | Q(contact_person__icontains=search)
                | Q(email__icontains=search)
                | Q(mobile_number__icontains=search)
            )
        sub_loan_type = request.query_params.get("sub_loan_type") or request.query_params.get("subLoanType")
        if sub_loan_type:
            qs = qs.filter(sub_loan_type__iexact=sub_loan_type)

        loan_type = request.query_params.get("loan_type") or request.query_params.get("loanType")
        if loan_type:
            qs = qs.filter(loan_type__iexact=loan_type)

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")
        elif not _is_admin(request.user):
            qs = qs.filter(is_active=True)

        return Response(BankListingSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = BankListingSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        listing = serializer.save()
        return Response(BankListingSerializer(listing).data, status=status.HTTP_201_CREATED)


class AdminBankListingDetailView(APIView):
    """
    GET:    Retrieve single bank listing (AllowAny on public paths, Authenticated on /admin/ paths).
    PATCH:  Update bank listing (Admin only).
    DELETE: Delete bank listing (Admin only).
    """
    def get_permissions(self):
        if self.request.method == "GET":
            if "/admin/" in (self.request.path or ""):
                return [IsAuthenticated()]
            return [AllowAny()]
        return [IsPlatformAdmin()]

    def _get_listing(self, pk):
        return BankListing.objects.filter(pk=pk).first()

    def get(self, request, pk):
        listing = self._get_listing(pk)
        if not listing or (not _is_admin(request.user) and not listing.is_active):
            return Response({"detail": "Bank listing not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(BankListingSerializer(listing).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        listing = self._get_listing(pk)
        if not listing:
            return Response({"detail": "Bank listing not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = BankListingSerializer(listing, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        updated = serializer.save()
        return Response(BankListingSerializer(updated).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        listing = self._get_listing(pk)
        if not listing:
            return Response({"detail": "Bank listing not found."}, status=status.HTTP_404_NOT_FOUND)

        listing.delete()
        return Response({"message": "Bank listing deleted successfully."}, status=status.HTTP_200_OK)



class PublicBankPartnerListView(APIView):
    """GET /api/home-loans/banks/ — Public bank comparison directory."""
    permission_classes = [AllowAny]

    def get(self, request):
        qs = BankPartner.objects.filter(is_active=True)

        max_rate = request.query_params.get("max_rate")
        if max_rate:
            qs = qs.filter(interest_rate_min__lte=max_rate)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(bank_name__icontains=search) | Q(bank_code__icontains=search)
            )

        return Response(BankPartnerListSerializer(qs, many=True).data)


class PublicBankPartnerDetailView(APIView):
    """GET /api/home-loans/banks/<id_or_slug>/ — Public deep details & required documents."""
    permission_classes = [AllowAny]

    def get(self, request, identifier):
        bank = BankPartner.objects.filter(
            Q(slug__iexact=identifier) | Q(id=identifier if str(identifier).isdigit() else None)
        ).prefetch_related("loan_products").first()

        if not bank and str(identifier).isdigit():
            listing = BankListing.objects.filter(id=int(identifier)).first()
            if listing and listing.bank_partner:
                bank = listing.bank_partner

        if not bank:
            return Response({"detail": "Bank partner not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(BankPartnerDetailSerializer(bank, context={"request": request}).data)


class EMICalculatorView(APIView):
    """
    POST /api/home-loans/calculator/calculate/
    Interactive calculation engine calculating EMI, Total Interest, Total Payable, and Yearly Amortization.
    Formula: E = P * r * (1+r)^n / ((1+r)^n - 1)
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = EMICalculatorInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        P = float(serializer.validated_data["loan_amount"])
        annual_rate = float(serializer.validated_data["interest_rate"])
        years = int(serializer.validated_data["tenure_years"])

        n = years * 12
        r = (annual_rate / 12) / 100

        if r > 0:
            emi = P * r * ((1 + r) ** n) / (((1 + r) ** n) - 1)
        else:
            emi = P / n

        total_amount = emi * n
        total_interest = total_amount - P

        # Generate Amortization Schedule per year
        schedule = []
        balance = P
        for year in range(1, years + 1):
            yearly_interest = 0.0
            yearly_principal = 0.0
            for _ in range(12):
                interest_month = balance * r
                principal_month = emi - interest_month
                balance -= principal_month
                yearly_interest += interest_month
                yearly_principal += principal_month

            schedule.append({
                "year": year,
                "principal_paid": round(yearly_principal, 2),
                "interest_paid": round(yearly_interest, 2),
                "total_payment_year": round(yearly_principal + yearly_interest, 2),
                "closing_balance": max(0.0, round(balance, 2)),
            })

        return Response({
            "loan_amount": round(P, 2),
            "interest_rate_percentage": annual_rate,
            "tenure_years": years,
            "monthly_emi": round(emi, 2),
            "total_interest_payable": round(total_interest, 2),
            "total_amount_payable": round(total_amount, 2),
            "interest_to_principal_ratio": round((total_interest / P) * 100, 1) if P > 0 else 0,
            "amortization_schedule": schedule,
        })


class HomeLoanEligibilityView(APIView):
    """
    POST/GET /api/home-loans/eligibility/
    POST/GET /api/home-loans/check-eligibility/
    Interactive evaluation engine calculating home loan eligibility, FOIR affordability,
    maximum borrowing power, monthly EMI, and matching qualified partner banks.
    """
    permission_classes = [AllowAny]

    def get_data(self, request):
        if request.method == "GET":
            return request.query_params
        return request.data

    def handle_eligibility(self, request):
        data = self.get_data(request)
        serializer = CheckEligibilityInputSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        loan_amount = float(serializer.validated_data["loan_amount"])
        tenure_years = int(serializer.validated_data["tenure_years"])
        annual_rate = float(serializer.validated_data["interest_rate"])
        monthly_income = float(serializer.validated_data["monthly_income"])
        existing_emi = float(serializer.validated_data["existing_emi"])
        employment_type = str(serializer.validated_data.get("employment_type", "salaried")).lower()
        property_value = float(serializer.validated_data.get("property_value", 0.0))
        cibil_score = int(serializer.validated_data.get("cibil_score", 750))

        n = tenure_years * 12
        r = (annual_rate / 12) / 100

        # EMI for requested loan amount
        if r > 0:
            monthly_emi = loan_amount * r * ((1 + r) ** n) / (((1 + r) ** n) - 1)
        else:
            monthly_emi = loan_amount / n if n > 0 else 0

        total_amount = monthly_emi * n
        total_interest = total_amount - loan_amount

        # FOIR determination
        if employment_type == "salaried":
            foir_percent = 50.0 if monthly_income < 50000 else (55.0 if monthly_income < 100000 else 60.0)
        else:
            foir_percent = 50.0 if monthly_income < 100000 else 60.0

        if monthly_income > 0:
            max_total_emi = monthly_income * (foir_percent / 100.0)
            max_allowed_emi = max(0.0, max_total_emi - existing_emi)

            # Max eligible loan based on cash flow
            if r > 0:
                max_eligible_loan = max_allowed_emi * (((1 + r) ** n) - 1) / (r * ((1 + r) ** n))
            else:
                max_eligible_loan = max_allowed_emi * n

            # LTV cap if property value given
            if property_value > 0:
                ltv_cap = property_value * 0.85
                max_eligible_loan = min(max_eligible_loan, ltv_cap)

            is_eligible = (max_allowed_emi >= monthly_emi) or (max_eligible_loan >= loan_amount)
            min_required_income = round((monthly_emi + existing_emi) / (foir_percent / 100.0), 2)
        else:
            # Initial calculator check where monthly income wasn't filled yet
            foir_percent = 50.0
            min_required_income = round((monthly_emi + existing_emi) / 0.50, 2)
            max_allowed_emi = round(monthly_emi, 2)
            max_eligible_loan = loan_amount
            is_eligible = True

        # Query partner banks to evaluate qualification
        active_banks = BankPartner.objects.filter(is_active=True).order_by("interest_rate_min")
        qualified_banks = []
        for b in active_banks:
            bank_min_inc = float(b.min_monthly_income)
            bank_min_cibil = int(b.min_cibil_score)
            bank_max_loan = float(b.max_loan_amount)
            bank_max_tenure = int(b.max_tenure_years)

            qualified = True
            reasons = []

            if monthly_income > 0 and monthly_income < bank_min_inc:
                qualified = False
                reasons.append(f"Min monthly income requirement is ₹{bank_min_inc:,.0f}")
            if cibil_score < bank_min_cibil:
                qualified = False
                reasons.append(f"Min CIBIL score is {bank_min_cibil}")
            if loan_amount > bank_max_loan:
                qualified = False
                reasons.append(f"Max loan limit is ₹{bank_max_loan:,.0f}")
            if tenure_years > bank_max_tenure:
                qualified = False
                reasons.append(f"Max tenure is {bank_max_tenure} years")

            # Bank specific EMI with its lowest rate
            br = (float(b.interest_rate_min) / 12) / 100
            if br > 0:
                b_emi = loan_amount * br * ((1 + br) ** n) / (((1 + br) ** n) - 1)
            else:
                b_emi = loan_amount / n

            qualified_banks.append({
                "id": b.id,
                "bank_name": b.bank_name,
                "slug": b.slug,
                "logo": request.build_absolute_uri(b.logo.url) if b.logo else None,
                "interest_rate_min": float(b.interest_rate_min),
                "interest_rate_max": float(b.interest_rate_max),
                "processing_fee": b.processing_fee_text,
                "special_offers": b.special_offers,
                "rating": float(b.rating),
                "estimated_emi": round(b_emi, 2),
                "is_qualified": qualified,
                "disqualification_reasons": reasons,
            })

        matching_count = sum(1 for b in qualified_banks if b["is_qualified"])

        res_data = {
            "is_eligible": is_eligible,
            "requested_loan_amount": round(loan_amount, 2),
            "max_eligible_loan_amount": round(max_eligible_loan, 2),
            "monthly_emi": round(monthly_emi, 2),
            "total_interest_payable": round(total_interest, 2),
            "total_amount_payable": round(total_amount, 2),
            "tenure_years": tenure_years,
            "interest_rate": annual_rate,
            "foir_percentage": foir_percent,
            "max_allowed_emi": round(max_allowed_emi, 2),
            "min_required_income": min_required_income,
            "cibil_score": cibil_score,
            "qualified_banks_count": matching_count,
            "qualified_banks": qualified_banks,
        }
        # Lead / CRM Capture (if customer details or callback requested)
        phone = serializer.validated_data.get("phone") or ""
        name = serializer.validated_data.get("name") or ""
        email = serializer.validated_data.get("email") or ""
        city = serializer.validated_data.get("city") or "Bhubaneswar"
        save_lead = serializer.validated_data.get("save_lead") or False
        request_callback = serializer.validated_data.get("request_callback") or False

        if phone or save_lead or request_callback:
            client_name = name or "Eligibility Check Applicant"
            has_callback = bool(request_callback)

            import json
            meta_notes = {
                "source": "Home Loan Check Eligibility",
                "is_eligible": is_eligible,
                "requested_loan_amount": loan_amount,
                "max_eligible_loan_amount": round(max_eligible_loan, 2),
                "monthly_emi": round(monthly_emi, 2),
                "cibil_score": cibil_score,
                "request_callback": has_callback,
            }
            app_record = HomeLoanApplication.objects.create(
                applicant_name=client_name,
                mobile=phone or "Not Provided",
                email=email,
                city=city,
                loan_amount_required=Decimal(str(round(loan_amount, 2))),
                loan_tenure_years=tenure_years,
                monthly_income=Decimal(str(round(monthly_income, 2))),
                existing_emi=Decimal(str(round(existing_emi, 2))),
                property_value=Decimal(str(round(property_value, 2))) if property_value > 0 else None,
                user=request.user if request.user.is_authenticated else None,
                notes=json.dumps(meta_notes),
            )

            from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
            enq_msg = (
                f"Checked Home Loan Eligibility: Loan ₹{loan_amount:,.0f} for {tenure_years} yrs at {annual_rate}%. "
                f"Result: {'Eligible' if is_eligible else 'Not Eligible'} (Max: ₹{max_eligible_loan:,.0f}, EMI: ₹{monthly_emi:,.0f})."
            )
            if has_callback:
                enq_msg += f" Requested 30-minute callback on {phone}."

            enq_record = Enquiry.objects.create(
                name=client_name,
                mobile=phone or "0000000000",
                email=email,
                message=enq_msg,
                enquiry_type=EnquiryType.CALL if has_callback else EnquiryType.GENERAL,
                contact_type="call" if has_callback else "message",
                city=city,
                status=EnquiryStatus.NEW,
                buyer=request.user if request.user.is_authenticated else None,
            )

            res_data["lead_saved"] = True
            res_data["leadSaved"] = True
            res_data["application_id"] = app_record.application_id
            res_data["applicationId"] = app_record.application_id
            res_data["enquiry_id"] = enq_record.id
            res_data["enquiryId"] = enq_record.id

            success_msg = (
                f"Eligibility evaluated! Our loan specialist will call you at {phone} within 30 minutes."
                if has_callback
                else f"Eligibility evaluated! Application Reference ID: {app_record.application_id}."
            )
        else:
            success_msg = "Eligibility check evaluated successfully across partner banks."

        return Response({
            "success": True,
            "message": success_msg,
            "data": res_data,
            **res_data,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        return self.handle_eligibility(request)

    def get(self, request):
        return self.handle_eligibility(request)


def _normalize_callback_status(status_raw):
    """
    Normalizes status codes to standard lifecycle statuses:
    - pending
    - in_progress
    - completed
    - cancelled
    """
    s = str(status_raw or "").strip().lower()
    if s in ("pending", "new", "legacy_new"):
        return "pending", "Pending"
    elif s in ("in_progress", "inprogress", "contacted", "legacy_contacted", "called", "read", "qualified"):
        return "in_progress", "In Progress"
    elif s in ("completed", "complete", "resolved", "closed", "converted"):
        return "completed", "Completed"
    elif s in ("cancelled", "canceled", "rejected", "spam", "lost"):
        return "cancelled", "Cancelled"
    return s or "pending", (s or "pending").replace("_", " ").title()


def _serialize_callback_enquiry(e):
    norm_status, status_display = _normalize_callback_status(e.status)
    import json
    app_id = None
    topic = ""
    preferred_date = ""
    preferred_time = ""

    # Parse message if formatted as "Topic: ... Preferred: ... Message: ..."
    msg = e.message or ""
    if "Topic:" in msg:
        try:
            parts = msg.split(". ")
            for p in parts:
                if p.startswith("Topic:"):
                    topic = p.replace("Topic:", "").strip()
                elif p.startswith("Preferred:"):
                    pref = p.replace("Preferred:", "").strip()
                    pref_tokens = pref.split(" ", 1)
                    if len(pref_tokens) > 0:
                        preferred_date = pref_tokens[0]
                    if len(pref_tokens) > 1:
                        preferred_time = pref_tokens[1]
        except Exception:
            pass

    # Match HomeLoanApplication CRM record
    app = HomeLoanApplication.objects.filter(
        notes__icontains=f'"enquiry_id": {e.id}'
    ).first()
    if not app:
        app = HomeLoanApplication.objects.filter(
            applicant_name=e.name, mobile=e.mobile
        ).order_by("-id").first()

    if app:
        app_id = app.application_id
        if app.notes:
            try:
                notes_data = json.loads(app.notes)
                topic = topic or notes_data.get("topic", "")
                preferred_date = preferred_date or notes_data.get("preferred_date", "")
                preferred_time = preferred_time or notes_data.get("preferred_time", "")
            except Exception:
                pass

    return {
        "id": e.id,
        "enquiry_id": e.id,
        "application_id": app_id,
        "name": e.name,
        "phone": e.mobile,
        "mobile": e.mobile,
        "email": e.email,
        "city": e.city,
        "topic": topic or "Home Loan Callback",
        "reason": topic or "Home Loan Callback",
        "preferred_date": preferred_date,
        "preferred_time": preferred_time,
        "message": e.message,
        "status": norm_status,
        "status_display": status_display,
        "raw_status": e.status,
        "admin_notes": getattr(e, "admin_notes", ""),
        "created_at": e.created_at.isoformat() if hasattr(e, "created_at") and e.created_at else None,
        "updated_at": e.updated_at.isoformat() if hasattr(e, "updated_at") and e.updated_at else None,
    }


class InstantCallbackRequestView(APIView):
    """
    Dedicated endpoint for the 30-Minute Callback Request (/request-callback).
    POST: Public / Guest or Authenticated — submit callback request.
    GET:  Authenticated — Users see their own; Admin/Agent sees all with statuses.
    PATCH: Authenticated — Admin/Agent updates status/notes; User can cancel or update timing.
    """
    def get_permissions(self):
        if self.request.method == "POST":
            return [AllowAny()]
        return [IsAuthenticated()]

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        raw_name = data.get("name") or data.get("fullName") or data.get("applicant_name") or ""
        raw_phone = data.get("phone") or data.get("mobile") or data.get("mobileNumber") or data.get("mobile_number") or ""

        errors = {}
        try:
            name = validate_required_name(raw_name, field_label="Name")
        except ValueError as exc:
            errors["name"] = [str(exc)]
            name = ""

        try:
            phone = validate_mobile_number(raw_phone, field_label="Phone number")
        except ValueError as exc:
            errors["phone"] = [str(exc)]
            phone = ""

        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        email = data.get("email") or ""
        preferred_date = data.get("preferredDate") or data.get("preferred_date") or ""
        preferred_time = data.get("preferredTime") or data.get("preferred_time") or ""
        reason = data.get("reason") or "Loan Eligibility Check"
        message = data.get("message") or ""
        city = data.get("city") or "Bhubaneswar"

        full_message = f"Topic: {reason}. Preferred: {preferred_date} {preferred_time}. Message: {message}".strip()

        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
        enquiry = Enquiry.objects.create(
            name=name,
            mobile=phone,
            email=email,
            message=full_message,
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            city=city,
            status=EnquiryStatus.NEW,
            buyer=request.user if request.user.is_authenticated else None,
        )

        import json
        app_obj = HomeLoanApplication.objects.create(
            applicant_name=name,
            mobile=phone,
            email=email,
            city=city,
            loan_amount_required=Decimal("5000000.00"),
            loan_tenure_years=20,
            monthly_income=Decimal("50000.00"),
            user=request.user if request.user.is_authenticated else None,
            notes=json.dumps({
                "source": "Instant Callback Request (/request-callback)",
                "topic": reason,
                "preferred_date": preferred_date,
                "preferred_time": preferred_time,
                "customer_message": message,
                "enquiry_id": enquiry.id,
            })
        )

        serialized = _serialize_callback_enquiry(enquiry)
        return Response({
            "success": True,
            "message": f"Callback request submitted! Our loan advisor will call you at {phone} within 30 minutes.",
            "application_id": app_obj.application_id,
            "enquiry_id": enquiry.id,
            "data": serialized,
        }, status=status.HTTP_201_CREATED)

    def get(self, request, pk=None):
        if not request.user or not request.user.is_authenticated:
            return Response({"detail": "Authentication credentials were not provided."}, status=status.HTTP_401_UNAUTHORIZED)

        from Enquiry.models import Enquiry, EnquiryType

        # Single callback detail by pk
        if pk is not None:
            enquiry = Enquiry.objects.filter(pk=pk, enquiry_type=EnquiryType.CALL).first()
            if not enquiry:
                return Response({"detail": "Callback request not found."}, status=status.HTTP_404_NOT_FOUND)

            is_admin_or_agent = _is_admin(request.user) or getattr(request.user, "role", "") == "CITY_NEST_AGENT"
            is_owner = (
                enquiry.buyer == request.user
                or (getattr(request.user, "mobile_number", None) and enquiry.mobile == request.user.mobile_number)
                or (getattr(request.user, "email", None) and enquiry.email == request.user.email)
            )
            if not is_admin_or_agent and not is_owner:
                return Response({"detail": "You do not have permission to view this callback request."}, status=status.HTTP_403_FORBIDDEN)

            return Response(_serialize_callback_enquiry(enquiry), status=status.HTTP_200_OK)

        # List callback requests
        is_admin_or_agent = _is_admin(request.user) or getattr(request.user, "role", "") == "CITY_NEST_AGENT"
        qs = Enquiry.objects.filter(enquiry_type=EnquiryType.CALL).order_by("-id")

        if not is_admin_or_agent:
            # Regular user: only see their own requests
            user_mobile = getattr(request.user, "mobile_number", None)
            user_email = getattr(request.user, "email", None)
            owner_filter = Q(buyer=request.user)
            if user_mobile:
                owner_filter |= Q(mobile=user_mobile)
            if user_email:
                owner_filter |= Q(email=user_email)
            qs = qs.filter(owner_filter)

        # Filters
        status_param = request.query_params.get("status")
        if status_param:
            norm_param, _ = _normalize_callback_status(status_param)
            if norm_param == "pending":
                qs = qs.filter(status__in=["new", "NEW", "pending"])
            elif norm_param == "in_progress":
                qs = qs.filter(status__in=["in_progress", "IN_PROGRESS", "contacted", "read", "qualified"])
            elif norm_param == "completed":
                qs = qs.filter(status__in=["closed", "completed", "resolved", "CONVERTED"])
            elif norm_param == "cancelled":
                qs = qs.filter(status__in=["cancelled", "canceled", "rejected", "spam", "lost"])
            else:
                qs = qs.filter(status__iexact=status_param)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(mobile__icontains=search)
                | Q(email__icontains=search)
                | Q(message__icontains=search)
            )

        results = [_serialize_callback_enquiry(e) for e in qs[:100]]
        return Response({
            "count": len(results),
            "results": results,
        }, status=status.HTTP_200_OK)

    def patch(self, request, pk=None):
        if not request.user or not request.user.is_authenticated:
            return Response({"detail": "Authentication credentials were not provided."}, status=status.HTTP_401_UNAUTHORIZED)

        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus

        # Extract target ID from pk or request body/params
        target_id = pk or request.data.get("id") or request.data.get("enquiry_id") or request.query_params.get("id")
        app_id_param = request.data.get("application_id") or request.query_params.get("application_id")

        enquiry = None
        if target_id:
            enquiry = Enquiry.objects.filter(pk=target_id, enquiry_type=EnquiryType.CALL).first()
        elif app_id_param:
            app = HomeLoanApplication.objects.filter(application_id=app_id_param).first()
            if app and app.notes:
                try:
                    import json
                    notes_dict = json.loads(app.notes)
                    enquiry_id = notes_dict.get("enquiry_id")
                    if enquiry_id:
                        enquiry = Enquiry.objects.filter(pk=enquiry_id).first()
                except Exception:
                    pass
            if not enquiry and app:
                enquiry = Enquiry.objects.filter(enquiry_type=EnquiryType.CALL, mobile=app.mobile).order_by("-id").first()

        if not enquiry:
            return Response({"detail": "Callback request not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin_or_agent = _is_admin(request.user) or getattr(request.user, "role", "") == "CITY_NEST_AGENT"
        is_owner = (
            enquiry.buyer == request.user
            or (getattr(request.user, "mobile_number", None) and enquiry.mobile == request.user.mobile_number)
            or (getattr(request.user, "email", None) and enquiry.email == request.user.email)
        )

        if not is_admin_or_agent and not is_owner:
            return Response({"detail": "You do not have permission to update this callback request."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data
        new_status = data.get("status")
        if new_status:
            norm_status, _ = _normalize_callback_status(new_status)
            if not is_admin_or_agent and norm_status not in ("cancelled",):
                return Response(
                    {"detail": "Users can only cancel their own callback request. Status progression is managed by loan advisors."},
                    status=status.HTTP_403_FORBIDDEN
                )

            # Map to DB status
            if norm_status == "pending":
                enquiry.status = EnquiryStatus.NEW
            elif norm_status == "in_progress":
                enquiry.status = EnquiryStatus.IN_PROGRESS
            elif norm_status == "completed":
                enquiry.status = EnquiryStatus.CLOSED
            elif norm_status == "cancelled":
                enquiry.status = "cancelled"
            else:
                enquiry.status = new_status[:20]

        # Admin/Agent notes
        admin_notes = data.get("admin_notes") or data.get("notes") or data.get("remarks")
        if admin_notes and is_admin_or_agent:
            enquiry.admin_notes = admin_notes

        # Preferred date / time updates
        pref_date = data.get("preferred_date") or data.get("preferredDate")
        pref_time = data.get("preferred_time") or data.get("preferredTime")
        user_msg = data.get("message")
        if pref_date or pref_time or user_msg:
            parts = []
            if "Topic:" in enquiry.message:
                for line in enquiry.message.split(". "):
                    if line.startswith("Topic:"):
                        parts.append(line)
            if pref_date or pref_time:
                parts.append(f"Preferred: {pref_date or ''} {pref_time or ''}".strip())
            if user_msg:
                parts.append(f"Message: {user_msg}")
            if parts:
                enquiry.message = ". ".join(parts).strip()

        enquiry.save()

        # Keep HomeLoanApplication synchronized if present
        app = HomeLoanApplication.objects.filter(notes__icontains=f'"enquiry_id": {enquiry.id}').first()
        if not app:
            app = HomeLoanApplication.objects.filter(applicant_name=enquiry.name, mobile=enquiry.mobile).order_by("-id").first()
        if app:
            norm_status, _ = _normalize_callback_status(enquiry.status)
            if norm_status == "cancelled":
                from HomeLoans.models import ApplicationStatus
                app.status = ApplicationStatus.REJECTED
                app.save(update_fields=["status"])

        serialized = _serialize_callback_enquiry(enquiry)
        return Response({
            "success": True,
            "message": "Callback request updated successfully.",
            "data": serialized,
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk=None):
        if not request.user or not request.user.is_authenticated:
            return Response({"detail": "Authentication credentials were not provided."}, status=status.HTTP_401_UNAUTHORIZED)

        from Enquiry.models import Enquiry, EnquiryType

        target_id = pk or request.data.get("id") or request.data.get("enquiry_id") or request.query_params.get("id")
        app_id_param = request.data.get("application_id") or request.query_params.get("application_id")

        enquiry = None
        if target_id:
            enquiry = Enquiry.objects.filter(pk=target_id, enquiry_type=EnquiryType.CALL).first()
        elif app_id_param:
            app = HomeLoanApplication.objects.filter(application_id=app_id_param).first()
            if app and app.notes:
                try:
                    import json
                    notes_dict = json.loads(app.notes)
                    enquiry_id = notes_dict.get("enquiry_id")
                    if enquiry_id:
                        enquiry = Enquiry.objects.filter(pk=enquiry_id).first()
                except Exception:
                    pass
            if not enquiry and app:
                enquiry = Enquiry.objects.filter(enquiry_type=EnquiryType.CALL, mobile=app.mobile).order_by("-id").first()

        if not enquiry:
            return Response({"detail": "Callback request not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = _is_admin(request.user)
        is_owner = (
            enquiry.buyer == request.user
            or (getattr(request.user, "mobile_number", None) and enquiry.mobile == request.user.mobile_number)
            or (getattr(request.user, "email", None) and enquiry.email == request.user.email)
        )
        if not is_admin and not is_owner:
            return Response({"detail": "You do not have permission to delete this callback request."}, status=status.HTTP_403_FORBIDDEN)

        deleted_id = enquiry.id
        enquiry.delete()
        return Response({
            "success": True,
            "message": "Callback request deleted successfully.",
            "id": deleted_id,
        }, status=status.HTTP_200_OK)


class HomeLoanApplicationListCreateView(APIView):
    """
    POST: Submit home loan application (Public/Guest or Authenticated).
    GET: List applications (User sees own, Admin sees all; guests receive []).
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = HomeLoanApplicationCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        app = serializer.save(user=user)
        serialized_data = HomeLoanApplicationSerializer(app).data
        return Response({
            "success": True,
            "message": f"Your home loan application #{app.application_id} has been submitted successfully.",
            "application_id": app.application_id,
            "data": serialized_data,
            **serialized_data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        if not user or not user.is_authenticated:
            return Response([], status=status.HTTP_200_OK)
        if _is_admin(user):
            qs = HomeLoanApplication.objects.select_related("bank", "user", "assigned_agent").all()
        elif getattr(user, "role", "") == "CITY_NEST_AGENT":
            qs = HomeLoanApplication.objects.filter(assigned_agent=user).select_related("bank", "user")
        else:
            qs = HomeLoanApplication.objects.filter(user=user).select_related("bank", "user")

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response(HomeLoanApplicationSerializer(qs, many=True).data)


class HomeLoanApplicationDetailView(APIView):
    """Manage single application."""
    permission_classes = [IsAuthenticated]

    def get(self, request, application_id):
        app = HomeLoanApplication.objects.select_related("bank", "user", "assigned_agent").filter(
            Q(application_id=application_id) | Q(id=application_id if str(application_id).isdigit() else None)
        ).first()
        if not app:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin(request.user) and getattr(request.user, "role", "") != "CITY_NEST_AGENT" and app.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        return Response(HomeLoanApplicationSerializer(app).data)

    def patch(self, request, application_id):
        app = HomeLoanApplication.objects.filter(
            Q(application_id=application_id) | Q(id=application_id if str(application_id).isdigit() else None)
        ).first()
        if not app:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin(request.user) and getattr(request.user, "role", "") != "CITY_NEST_AGENT":
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        serializer = HomeLoanApplicationSerializer(app, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(HomeLoanApplicationSerializer(app).data)

    def delete(self, request, application_id):
        app = HomeLoanApplication.objects.filter(
            Q(application_id=application_id) | Q(id=application_id if str(application_id).isdigit() else None)
        ).first()
        if not app:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin(request.user) and app.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        app_id = app.application_id
        app.delete()
        return Response(
            {
                "message": "Home loan application deleted successfully.",
                "application_id": app_id,
            },
            status=status.HTTP_200_OK,
        )


class LoanTransferListCreateView(APIView):
    """
    Dedicated endpoint for the Loan Transfer (Balance Transfer) form:
    /home-loan-offers/:bankId?type=loan-transfer
    POST: Public/Guest or Authenticated — submit loan balance transfer request.
    GET: List balance transfer applications (Admin sees all, User sees own; guests receive []).
    """
    permission_classes = [AllowAny]

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        if not data.get("loan_type") and not data.get("loanType"):
            data["loan_type"] = "BALANCE_TRANSFER"

        serializer = HomeLoanApplicationCreateSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        app = serializer.save(user=user)

        # Create an Enquiry record for Admin CRM
        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
        import json
        bank_name = app.bank.bank_name if app.bank else "Selected Bank"
        notes_dict = {}
        if app.notes:
            try:
                notes_dict = json.loads(app.notes)
            except Exception:
                pass
        curr_lender = notes_dict.get("currentLender", "")
        curr_rate = notes_dict.get("currentInterestRate", "")

        enq_msg = f"Loan Transfer Request: ₹{app.loan_amount_required:,.0f} from {curr_lender or 'Current Bank'} (at {curr_rate or 'N/A'}) to {bank_name}."
        if notes_dict.get("description"):
            enq_msg += f" Details: {notes_dict['description']}"

        enq = Enquiry.objects.create(
            name=app.applicant_name,
            mobile=app.mobile,
            email=app.email,
            message=enq_msg,
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            city=app.city or "Bhubaneswar",
            status=EnquiryStatus.NEW,
            buyer=user,
        )

        serialized_data = HomeLoanApplicationSerializer(app).data
        return Response({
            "success": True,
            "message": f"Thank you, {app.applicant_name}! Your transfer request to {bank_name} has been sent. We'll contact you within 24 hours at {app.mobile}.",
            "application_id": app.application_id,
            "enquiry_id": enq.id,
            "data": serialized_data,
            **serialized_data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        if not user or not user.is_authenticated:
            return Response([], status=status.HTTP_200_OK)
        qs = HomeLoanApplication.objects.filter(loan_type=LoanType.BALANCE_TRANSFER).select_related("bank", "user", "assigned_agent")
        if not _is_admin(user) and getattr(user, "role", "") != "CITY_NEST_AGENT":
            qs = qs.filter(user=user)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(applicant_name__icontains=search)
                | Q(mobile__icontains=search)
                | Q(email__icontains=search)
                | Q(bank__bank_name__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response(HomeLoanApplicationSerializer(qs, many=True).data)


class LoanAgainstPropertyListCreateView(APIView):
    """
    Dedicated endpoint for the Loan Against Property (LAP) form:
    /home-loan-offers/:bankId?type=loan-against-property
    POST: Public/Guest or Authenticated — submit loan against property request.
    GET: List LAP applications (Admin sees all, User sees own; guests receive []).
    """
    permission_classes = [AllowAny]

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        if not data.get("loan_type") and not data.get("loanType"):
            data["loan_type"] = "LOAN_AGAINST_PROPERTY"

        serializer = HomeLoanApplicationCreateSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user if request.user.is_authenticated else None
        app = serializer.save(user=user)

        # Create an Enquiry record for Admin CRM
        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus
        import json
        bank_name = app.bank.bank_name if app.bank else "Selected Lender"
        notes_dict = {}
        if app.notes:
            try:
                notes_dict = json.loads(app.notes)
            except Exception:
                pass

        enq_msg = f"Loan Against Property (LAP) Request: ₹{app.loan_amount_required:,.0f} against {app.property_type}."
        if notes_dict.get("description"):
            enq_msg += f" Details: {notes_dict['description']}"

        enq = Enquiry.objects.create(
            name=app.applicant_name,
            mobile=app.mobile,
            email=app.email,
            message=enq_msg,
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            city=app.city or "Bhubaneswar",
            status=EnquiryStatus.NEW,
            buyer=user,
        )

        serialized_data = HomeLoanApplicationSerializer(app).data
        return Response({
            "success": True,
            "message": f"Thank you, {app.applicant_name}! Your loan application to {bank_name} has been sent. We'll contact you within 24 hours at {app.mobile}.",
            "application_id": app.application_id,
            "enquiry_id": enq.id,
            "data": serialized_data,
            **serialized_data,
        }, status=status.HTTP_201_CREATED)

    def get(self, request):
        user = request.user
        if not user or not user.is_authenticated:
            return Response([], status=status.HTTP_200_OK)
        qs = HomeLoanApplication.objects.filter(loan_type=LoanType.LOAN_AGAINST_PROPERTY).select_related("bank", "user", "assigned_agent")
        if not _is_admin(user) and getattr(user, "role", "") != "CITY_NEST_AGENT":
            qs = qs.filter(user=user)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(applicant_name__icontains=search)
                | Q(mobile__icontains=search)
                | Q(email__icontains=search)
                | Q(bank__bank_name__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        return Response(HomeLoanApplicationSerializer(qs, many=True).data)

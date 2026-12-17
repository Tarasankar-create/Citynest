import json
from decimal import Decimal
from django.db.models import Q
from rest_framework import serializers
from .models import BankPartner, BankListing, LoanProduct, HomeLoanApplication, LoanType, EmploymentType


class LoanProductSerializer(serializers.ModelSerializer):
    loan_type_display = serializers.CharField(source="get_loan_type_display", read_only=True)

    class Meta:
        model = LoanProduct
        fields = "__all__"


class BankPartnerListSerializer(serializers.ModelSerializer):
    """List serializer for bank comparison cards."""
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = BankPartner
        fields = [
            "id", "bank_name", "slug", "bank_code", "logo", "logo_url", "interest_rate_min",
            "interest_rate_max", "processing_fee_text", "max_tenure_years",
            "max_loan_amount", "avg_processing_days", "special_offers",
            "rating", "reviews_count", "is_featured",
        ]

    def get_logo_url(self, obj):
        if obj.logo:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.logo.url)
            return obj.logo.url
        return None


class BankPartnerDetailSerializer(serializers.ModelSerializer):
    """Deep bank details including loan products and document checklists."""
    loan_products = LoanProductSerializer(many=True, read_only=True)
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = BankPartner
        fields = "__all__"

    def get_logo_url(self, obj):
        if obj.logo:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.logo.url)
            return obj.logo.url
        return None


class BankListingSerializer(serializers.ModelSerializer):
    """
    Serializer for Admin Bank Listings matching the CityNest Admin page.
    Seamlessly supports both camelCase (frontend React) and snake_case (Django REST).
    """
    bank_name = serializers.CharField(required=False)
    sub_loan_type = serializers.CharField(required=False)
    interest_rate = serializers.DecimalField(max_digits=5, decimal_places=2, required=False)

    class Meta:
        model = BankListing
        fields = [
            "id",
            "bank_name",
            "loan_type",
            "sub_loan_type",
            "interest_rate",
            "contact_person",
            "mobile_number",
            "email",
            "eligibility",
            "document_checklist",
            "is_active",
            "created_at",
            "updated_at",
        ]

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        mapping = {
            "bankName": "bank_name",
            "loanType": "loan_type",
            "subLoanType": "sub_loan_type",
            "interestRate": "interest_rate",
            "contactPerson": "contact_person",
            "mobileNumber": "mobile_number",
            "documentChecklist": "document_checklist",
            "isActive": "is_active",
        }
        for camel, snake in mapping.items():
            if camel in mutable_data and snake not in mutable_data:
                mutable_data[snake] = mutable_data[camel]

        if not self.partial:
            if not mutable_data.get("bank_name"):
                raise serializers.ValidationError({"bank_name": "Bank Name is required."})
            if not mutable_data.get("sub_loan_type"):
                raise serializers.ValidationError({"sub_loan_type": "Sub Loan Type is required."})
            if mutable_data.get("interest_rate") is None:
                raise serializers.ValidationError({"interest_rate": "Interest Rate is required."})

        return super().to_internal_value(mutable_data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["id"] = str(instance.id)
        data["pk"] = instance.id
        data["is_active"] = instance.is_active
        # camelCase aliases for frontend and test assertions
        data["bankName"] = instance.bank_name
        data["loanType"] = instance.loan_type
        data["subLoanType"] = instance.sub_loan_type
        data["interestRate"] = float(instance.interest_rate) if instance.interest_rate is not None else None
        data["contactPerson"] = instance.contact_person
        data["mobileNumber"] = instance.mobile_number
        data["documentChecklist"] = instance.document_checklist
        data["isActive"] = instance.is_active
        return data



class HomeLoanApplicationSerializer(serializers.ModelSerializer):
    bank_name = serializers.CharField(source="bank.bank_name", read_only=True)
    loan_type_display = serializers.CharField(source="get_loan_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    agent_name = serializers.CharField(source="assigned_agent.name", read_only=True)

    class Meta:
        model = HomeLoanApplication
        fields = "__all__"
        read_only_fields = ["id", "application_id", "user", "created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Parse extra metadata from notes if JSON
        if instance.notes and instance.notes.strip().startswith("{"):
            try:
                data["meta"] = json.loads(instance.notes)
            except Exception:
                data["meta"] = {}
        else:
            data["meta"] = {}
        return data


class HomeLoanApplicationCreateSerializer(serializers.ModelSerializer):
    """
    Comprehensive serializer for Home Loan Applications.
    Seamlessly parses and normalizes:
      1. Standard 5-Step Home Loan Wizard (Personal -> Employment -> Loan/Property -> Documents/CoApplicant -> Review)
      2. Home Loan Balance Transfer Form
      3. Loan Against Property (LAP) Form
      4. Standard Django REST snake_case payloads
    """
    bank = serializers.PrimaryKeyRelatedField(queryset=BankPartner.objects.all(), required=False, allow_null=True)
    applicant_name = serializers.CharField(required=False, allow_blank=True)
    mobile = serializers.CharField(required=False, allow_blank=True)
    monthly_income = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    loan_amount_required = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)

    class Meta:
        model = HomeLoanApplication
        exclude = ["application_id", "user", "status", "assigned_agent", "sanctioned_amount", "sanctioned_rate"]

    def _resolve_bank(self, mutable_data):
        # 1. Direct bank ID
        b_val = mutable_data.get("bank") or mutable_data.get("bankId") or mutable_data.get("bank_id")
        if isinstance(b_val, (int, str)) and str(b_val).isdigit():
            bp = BankPartner.objects.filter(id=int(b_val)).first()
            if bp:
                return bp.id
            bl = BankListing.objects.filter(id=int(b_val)).first()
            if bl and bl.bank_partner:
                return bl.bank_partner.id

        # 2. bankDetails object e.g. {id: 1, name: "State Bank of India"}
        b_details = mutable_data.get("bankDetails") or mutable_data.get("bank_details")
        if isinstance(b_details, dict):
            detail_id = b_details.get("id")
            if detail_id and str(detail_id).isdigit():
                bp = BankPartner.objects.filter(id=int(detail_id)).first()
                if bp:
                    return bp.id
                bl = BankListing.objects.filter(id=int(detail_id)).first()
                if bl and bl.bank_partner:
                    return bl.bank_partner.id
            detail_name = b_details.get("name") or b_details.get("bank_name")
            if detail_name:
                bp = BankPartner.objects.filter(
                    Q(bank_name__icontains=detail_name) | Q(bank_code__iexact=detail_name)
                ).first()
                if bp:
                    return bp.id
                bl = BankListing.objects.filter(bank_name__icontains=detail_name).first()
                if bl and bl.bank_partner:
                    return bl.bank_partner.id

        # 3. selectedBank name e.g. "State Bank of India"
        sel_bank = mutable_data.get("selectedBank") or mutable_data.get("selected_bank")
        if sel_bank and isinstance(sel_bank, str):
            bp = BankPartner.objects.filter(
                Q(bank_name__icontains=sel_bank) | Q(bank_code__iexact=sel_bank)
            ).first()
            if bp:
                return bp.id
            bl = BankListing.objects.filter(bank_name__icontains=sel_bank).first()
            if bl and bl.bank_partner:
                return bl.bank_partner.id

        # Fallback to first available BankPartner
        first_bank = BankPartner.objects.first()
        return first_bank.id if first_bank else None

    def _resolve_loan_type(self, mutable_data):
        raw_val = (
            mutable_data.get("loan_type")
            or mutable_data.get("loanType")
            or mutable_data.get("type")
            or mutable_data.get("loanPurpose")
            or ""
        )
        val_str = str(raw_val).lower()
        if "transfer" in val_str:
            return LoanType.BALANCE_TRANSFER
        if "against-property" in val_str or "against_property" in val_str or "against property" in val_str or "lap" in val_str:
            return LoanType.LOAN_AGAINST_PROPERTY
        if "construction" in val_str:
            return LoanType.CONSTRUCTION
        if "resale" in val_str:
            return LoanType.RESALE
        if "renovation" in val_str or "repair" in val_str or "furnishing" in val_str or "improvement" in val_str:
            return LoanType.HOME_IMPROVEMENT
        return LoanType.NEW_PURCHASE

    def _resolve_employment_type(self, mutable_data):
        emp = mutable_data.get("employment_type") or mutable_data.get("employmentType") or "Salaried"
        emp_str = str(emp).lower()
        if "professional" in emp_str or "doctor" in emp_str or "ca" in emp_str or "lawyer" in emp_str:
            return EmploymentType.SELF_EMPLOYED_PROFESSIONAL
        if "business" in emp_str or "owner" in emp_str or "self-employed" in emp_str:
            return EmploymentType.SELF_EMPLOYED_BUSINESS
        return EmploymentType.SALARIED

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)

        # 1. Resolve Bank Foreign Key
        resolved_bank_id = self._resolve_bank(mutable_data)
        if resolved_bank_id is not None:
            mutable_data["bank"] = resolved_bank_id

        # 2. Resolve Applicant Name
        applicant_name = mutable_data.get("applicant_name") or mutable_data.get("name")
        if not applicant_name:
            first_name = (mutable_data.get("firstName") or mutable_data.get("first_name") or "").strip()
            last_name = (mutable_data.get("lastName") or mutable_data.get("last_name") or "").strip()
            applicant_name = f"{first_name} {last_name}".strip()
        if not applicant_name:
            applicant_name = "Home Loan Applicant"
        mutable_data["applicant_name"] = applicant_name

        # 3. Resolve Mobile / Phone
        mobile = mutable_data.get("mobile") or mutable_data.get("phone") or mutable_data.get("phoneNumber") or mutable_data.get("mobileNumber")
        if not mobile:
            mobile = "9999999999"
        mutable_data["mobile"] = str(mobile)

        # 4. Resolve Email
        if "email" in mutable_data:
            mutable_data["email"] = mutable_data["email"] or ""

        # 5. Resolve City
        if not mutable_data.get("city"):
            mutable_data["city"] = "Bhubaneswar"

        # 6. Resolve Gender
        if not mutable_data.get("gender"):
            mutable_data["gender"] = mutable_data.get("gender") or "Male"

        # 7. Resolve Employment Type & Loan Type
        mutable_data["employment_type"] = self._resolve_employment_type(mutable_data)
        mutable_data["loan_type"] = self._resolve_loan_type(mutable_data)

        # 8. Resolve Financial & Loan Metrics
        monthly_income = mutable_data.get("monthly_income") or mutable_data.get("monthlyIncome") or mutable_data.get("income") or 0
        try:
            mutable_data["monthly_income"] = str(Decimal(str(monthly_income)))
        except Exception:
            mutable_data["monthly_income"] = "0.00"

        existing_emi = mutable_data.get("existing_emi") or mutable_data.get("existingEmi") or 0
        try:
            mutable_data["existing_emi"] = str(Decimal(str(existing_emi)))
        except Exception:
            mutable_data["existing_emi"] = "0.00"

        loan_amount = (
            mutable_data.get("loan_amount_required")
            or mutable_data.get("loanAmount")
            or mutable_data.get("loan_amount")
            or 0
        )
        try:
            mutable_data["loan_amount_required"] = str(Decimal(str(loan_amount)))
        except Exception:
            mutable_data["loan_amount_required"] = "0.00"

        tenure = mutable_data.get("loan_tenure_years") or mutable_data.get("tenure") or mutable_data.get("tenureYears") or 20
        try:
            mutable_data["loan_tenure_years"] = int(tenure)
        except Exception:
            mutable_data["loan_tenure_years"] = 20

        prop_val = mutable_data.get("property_value") or mutable_data.get("propertyValue")
        if prop_val is not None and str(prop_val).strip() != "":
            try:
                mutable_data["property_value"] = str(Decimal(str(prop_val)))
            except Exception:
                mutable_data["property_value"] = None

        if not mutable_data.get("property_type"):
            mutable_data["property_type"] = mutable_data.get("propertyType") or "Flat / Apartment"

        # 9. Resolve Co-Applicant
        has_co_app = bool(mutable_data.get("has_co_applicant") or mutable_data.get("hasCoApplicant") or False)
        mutable_data["has_co_applicant"] = has_co_app
        if has_co_app:
            co_name = mutable_data.get("co_applicant_name") or mutable_data.get("coApplicantName") or ""
            mutable_data["co_applicant_name"] = str(co_name).strip()
            co_inc = mutable_data.get("co_applicant_income") or mutable_data.get("coApplicantIncome")
            if co_inc is not None and str(co_inc).strip() != "":
                try:
                    mutable_data["co_applicant_income"] = str(Decimal(str(co_inc)))
                except Exception:
                    mutable_data["co_applicant_income"] = None

        # 10. Pack all extended metadata into notes JSON
        metadata_keys = [
            "panCard", "pan", "aadharCard", "aadhaar", "dateOfBirth", "dob", "maritalStatus",
            "alternatePhone", "address", "state", "pincode", "permanentAddress",
            "companyName", "designation", "workExperience", "annualIncome", "incomeSources", "otherIncome", "existingLoanAmount",
            "downPayment", "propertyAddress", "possessionDate", "coApplicantRelation",
            "documents", "currentLender", "currentInterestRate", "existingLender", "currentLoan", "description",
            "interestRate", "rate"
        ]
        collected_meta = {}
        for key in metadata_keys:
            if key in mutable_data and mutable_data[key] not in ("", None, [], {}):
                collected_meta[key] = mutable_data[key]

        existing_notes = mutable_data.get("notes") or ""
        if existing_notes:
            collected_meta["existing_notes"] = existing_notes

        if collected_meta:
            mutable_data["notes"] = json.dumps(collected_meta, default=str)

        return super().to_internal_value(mutable_data)


class EMICalculatorInputSerializer(serializers.Serializer):
    loan_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    interest_rate = serializers.DecimalField(max_digits=5, decimal_places=2)
    tenure_years = serializers.IntegerField(min_value=1, max_value=35)

    def to_internal_value(self, data):
        data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))
        if "loanAmount" in data_dict and "loan_amount" not in data_dict:
            data_dict["loan_amount"] = data_dict["loanAmount"]
        if "interestRate" in data_dict and "interest_rate" not in data_dict:
            data_dict["interest_rate"] = data_dict["interestRate"]
        if "rate" in data_dict and "interest_rate" not in data_dict:
            data_dict["interest_rate"] = data_dict["rate"]
        if "tenureYears" in data_dict and "tenure_years" not in data_dict:
            data_dict["tenure_years"] = data_dict["tenureYears"]
        if "tenure" in data_dict and "tenure_years" not in data_dict:
            data_dict["tenure_years"] = data_dict["tenure"]
        return super().to_internal_value(data_dict)


class CheckEligibilityInputSerializer(serializers.Serializer):
    loan_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("5000000.00"))
    tenure_years = serializers.IntegerField(min_value=1, max_value=35, required=False, default=20)
    interest_rate = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, default=Decimal("8.40"))
    monthly_income = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0.00"))
    existing_emi = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0.00"))
    employment_type = serializers.CharField(required=False, default="salaried")
    property_value = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0.00"))
    cibil_score = serializers.IntegerField(min_value=300, max_value=900, required=False, default=750)
    name = serializers.CharField(required=False, allow_blank=True, default="")
    phone = serializers.CharField(required=False, allow_blank=True, default="")
    email = serializers.CharField(required=False, allow_blank=True, default="")
    city = serializers.CharField(required=False, allow_blank=True, default="Bhubaneswar")
    save_lead = serializers.BooleanField(required=False, default=False)
    request_callback = serializers.BooleanField(required=False, default=False)

    def to_internal_value(self, data):
        data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))

        # CamelCase mappings
        if "loanAmount" in data_dict and "loan_amount" not in data_dict:
            data_dict["loan_amount"] = data_dict["loanAmount"]
        if "tenureYears" in data_dict and "tenure_years" not in data_dict:
            data_dict["tenure_years"] = data_dict["tenureYears"]
        if "tenure" in data_dict and "tenure_years" not in data_dict:
            data_dict["tenure_years"] = data_dict["tenure"]
        if "interestRate" in data_dict and "interest_rate" not in data_dict:
            data_dict["interest_rate"] = data_dict["interestRate"]
        if "rate" in data_dict and "interest_rate" not in data_dict:
            data_dict["interest_rate"] = data_dict["rate"]
        if "monthlyIncome" in data_dict and "monthly_income" not in data_dict:
            data_dict["monthly_income"] = data_dict["monthlyIncome"]
        if "income" in data_dict and "monthly_income" not in data_dict:
            data_dict["monthly_income"] = data_dict["income"]
        if "existingEmi" in data_dict and "existing_emi" not in data_dict:
            data_dict["existing_emi"] = data_dict["existingEmi"]
        if "employmentType" in data_dict and "employment_type" not in data_dict:
            data_dict["employment_type"] = data_dict["employmentType"]
        if "propertyValue" in data_dict and "property_value" not in data_dict:
            data_dict["property_value"] = data_dict["propertyValue"]
        if "cibilScore" in data_dict and "cibil_score" not in data_dict:
            data_dict["cibil_score"] = data_dict["cibilScore"]
        if "fullName" in data_dict and "name" not in data_dict:
            data_dict["name"] = data_dict["fullName"]
        if "applicantName" in data_dict and "name" not in data_dict:
            data_dict["name"] = data_dict["applicantName"]
        if "mobile" in data_dict and "phone" not in data_dict:
            data_dict["phone"] = data_dict["mobile"]
        if "mobileNumber" in data_dict and "phone" not in data_dict:
            data_dict["phone"] = data_dict["mobileNumber"]
        if "saveLead" in data_dict and "save_lead" not in data_dict:
            data_dict["save_lead"] = data_dict["saveLead"]
        if "requestCallback" in data_dict and "request_callback" not in data_dict:
            data_dict["request_callback"] = data_dict["requestCallback"]
        if "isCallback" in data_dict and "request_callback" not in data_dict:
            data_dict["request_callback"] = data_dict["isCallback"]
        if "is_callback" in data_dict and "request_callback" not in data_dict:
            data_dict["request_callback"] = data_dict["is_callback"]

        return super().to_internal_value(data_dict)

import re
from urllib.parse import quote
from rest_framework import serializers
from CityNest.validators import validate_mobile_number, validate_required_name
from .models import Enquiry, InstantCallback, ContactRevealCredit, RevealedContact


class EnquiryCreateSerializer(serializers.ModelSerializer):
    listingId = serializers.CharField(required=False, write_only=True)
    projectId = serializers.CharField(required=False, write_only=True)
    project_id = serializers.CharField(required=False, write_only=True)
    project = serializers.CharField(required=False, write_only=True)
    fullName = serializers.CharField(required=False, write_only=True)
    buyerName = serializers.CharField(required=False, write_only=True)
    phone = serializers.CharField(required=False, write_only=True)
    phoneNumber = serializers.CharField(required=False, write_only=True)
    contactType = serializers.CharField(required=False, write_only=True)
    source = serializers.CharField(required=False, write_only=True)

    class Meta:
        model = Enquiry
        fields = [
            "listing_id",
            "name",
            "mobile",
            "email",
            "message",
            "enquiry_type",
            "contact_type",
            "listingId",
            "projectId",
            "project_id",
            "project",
            "fullName",
            "buyerName",
            "phone",
            "phoneNumber",
            "contactType",
            "source",
        ]
        extra_kwargs = {
            "name": {"required": False},
            "mobile": {"required": False},
            "message": {"required": False, "allow_blank": True},
            "listing_id": {"required": False, "allow_blank": True, "allow_null": True},
            "email": {"required": False, "allow_blank": True, "allow_null": True},
        }

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)

        # 1. Map listing_id / project_id
        raw_id = (
            mutable_data.get("listing_id")
            or mutable_data.get("listingId")
            or mutable_data.get("project_id")
            or mutable_data.get("projectId")
            or mutable_data.get("project")
        )
        if raw_id:
            mutable_data["listing_id"] = str(raw_id).strip()

        # 2. Map name
        raw_name = mutable_data.get("name") or mutable_data.get("fullName") or mutable_data.get("buyerName")
        req = self.context.get("request")
        if not raw_name and req and req.user and req.user.is_authenticated:
            raw_name = getattr(req.user, "name", None) or "Prospective Buyer"
        mutable_data["name"] = raw_name or "Interested Buyer"

        # 3. Map mobile
        raw_mobile = (
            mutable_data.get("mobile")
            or mutable_data.get("phone")
            or mutable_data.get("phoneNumber")
        )
        if not raw_mobile and req and req.user and req.user.is_authenticated:
            raw_mobile = getattr(req.user, "mobile_number", None)
        if raw_mobile:
            mutable_data["mobile"] = str(raw_mobile).strip().replace(" ", "").replace("-", "")
        else:
            mutable_data["mobile"] = "9999999999"

        if not mutable_data.get("message"):
            mutable_data["message"] = "I am interested in this property/project and would like more information."

        # 4. Map contact_type
        raw_contact_type = mutable_data.get("contact_type") or mutable_data.get("contactType") or mutable_data.get("source")
        if raw_contact_type:
            ct = str(raw_contact_type).lower().strip()
            if "call" in ct:
                mutable_data["contact_type"] = "call"
                if not mutable_data.get("enquiry_type") or mutable_data.get("enquiry_type") == "GENERAL":
                    mutable_data["enquiry_type"] = "CALL"
            elif "whatsapp" in ct:
                mutable_data["contact_type"] = "whatsapp"
            else:
                mutable_data["contact_type"] = "message"
        elif mutable_data.get("enquiry_type") == "CALL":
            mutable_data["contact_type"] = "call"

        return super().to_internal_value(mutable_data)

    def validate_mobile(self, value):
        cleaned = value.strip().replace(" ", "").replace("-", "")
        if len(cleaned) < 10:
            return "9999999999"
        return cleaned

    def validate(self, attrs):
        listing_id = attrs.get("listing_id")
        if listing_id:
            req = self.context.get("request")
            user = req.user if req and req.user and req.user.is_authenticated else None
            from Listings.models import PropertyListing
            prop = PropertyListing.objects.filter(listing_id=listing_id).first()
            if prop:
                if getattr(prop, "availability_status", "available") in ("sold", "rented"):
                    raise serializers.ValidationError({
                        "listing_id": f"This property has already been marked as {prop.availability_status}. Inquiries are closed."
                    })
                is_privileged = user and ((user.role == "ADMIN") or (getattr(prop, "user", None) == getattr(user, "user_id", None)))
                if not is_privileged:
                    if not getattr(prop, "is_active", False) or getattr(prop, "moderation_status", "pending") != "approved":
                        raise serializers.ValidationError({
                            "listing_id": "Inquiries are closed as this property is pending approval or inactive."
                        })
            else:
                from Builder.models import BuilderProject
                proj = BuilderProject.objects.filter(project_id=listing_id).first()
                if not proj and str(listing_id).isdigit():
                    proj = BuilderProject.objects.filter(pk=int(listing_id)).first()
                if not proj:
                    proj = BuilderProject.objects.filter(slug=listing_id).first()
                if proj:
                    is_privileged = user and ((user.role == "ADMIN") or (getattr(proj, "builder", None) == user))
                    if not is_privileged:
                        if not getattr(proj, "is_active", False) or getattr(proj, "moderation_status", "pending") != "approved":
                            raise serializers.ValidationError({
                                "listing_id": "Inquiries are closed as this project is pending approval or inactive."
                            })
        return attrs

    def create(self, validated_data):
        valid_fields = {f.name for f in Enquiry._meta.get_fields()}
        clean_data = {k: v for k, v in validated_data.items() if k in valid_fields}
        return super().create(clean_data)


class EnquiryListSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="assigned_agent.name", read_only=True)
    agent_id = serializers.CharField(source="assigned_agent.user_id", read_only=True)
    buyer_user_id = serializers.CharField(source="buyer.user_id", read_only=True)
    contactType = serializers.CharField(source="contact_type", read_only=True)
    property_preview = serializers.SerializerMethodField()
    buyer_status_label = serializers.SerializerMethodField()
    whatsapp_url = serializers.SerializerMethodField()

    class Meta:
        model = Enquiry
        fields = [
            "id",
            "listing_id",
            "property_preview",
            "buyer",
            "buyer_user_id",
            "name",
            "mobile",
            "email",
            "message",
            "enquiry_type",
            "contact_type",
            "contactType",
            "status",
            "buyer_status_label",
            "whatsapp_url",
            "assigned_agent",
            "agent_id",
            "agent_name",
            "follow_up_date",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_property_preview(self, obj):
        if not obj.listing_id:
            return None
        from Listings.models import PropertyListing
        prop = PropertyListing.objects.filter(listing_id=obj.listing_id).first()
        if prop:
            media_rel = getattr(prop, "media_files", None)
            first_img = media_rel.first() if media_rel is not None else None
            return {
                "listing_id": prop.listing_id,
                "title": prop.listing_title,
                "property_type": prop.property_type,
                "city": prop.city,
                "price": str(prop.property_price) if prop.property_price else None,
                "availability_status": getattr(prop, "availability_status", "available"),
                "is_active": prop.is_active,
                "thumbnail_image": first_img.image.url if (first_img and getattr(first_img, "image", None)) else None,
                "is_project": False,
            }

        # Fallback to BuilderProject
        from Builder.models import BuilderProject
        proj = BuilderProject.objects.filter(project_id=obj.listing_id).first()
        if not proj and str(obj.listing_id).isdigit():
            proj = BuilderProject.objects.filter(pk=int(obj.listing_id)).first()
        if proj:
            media_rel = getattr(proj, "media_files", None)
            first_img = media_rel.first() if media_rel is not None else None
            return {
                "listing_id": proj.project_id,
                "project_id": proj.project_id,
                "title": proj.project_name,
                "property_type": proj.project_type,
                "price": str(getattr(proj, "price", None) or getattr(proj, "starting_price", None) or "") if (getattr(proj, "price", None) or getattr(proj, "starting_price", None)) else None,
                "availability_status": "available",
                "is_active": proj.is_active,
                "thumbnail_image": first_img.image.url if (first_img and getattr(first_img, "image", None)) else None,
                "is_project": True,
            }
        return None

    def get_buyer_status_label(self, obj):
        mapping = {
            "new": "Inquiry Sent",
            "read": "Viewed by Owner",
            "contacted": "Contacted by Owner",
            "closed": "Closed",
        }
        return mapping.get(str(obj.status).lower(), str(obj.status).replace("_", " ").title())

    def get_whatsapp_url(self, obj):
        if not obj.mobile:
            return ""
        clean = re.sub(r"[^\d]", "", str(obj.mobile))
        if clean.startswith("0"):
            clean = clean[1:]
        if len(clean) == 10:
            clean = "91" + clean
        prop_title = obj.listing_id or "the property"
        msg = f"Hello {obj.name}, thank you for inquiring on CityNest regarding {prop_title}."
        return f"https://wa.me/{clean}?text={quote(msg)}"



class EnquiryUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Enquiry
        fields = ["status", "assigned_agent", "follow_up_date", "notes"]


class InstantCallbackCreateSerializer(serializers.ModelSerializer):
    fullName = serializers.CharField(required=False, write_only=True)
    buyerName = serializers.CharField(required=False, write_only=True)
    phone = serializers.CharField(required=False, write_only=True)
    phoneNumber = serializers.CharField(required=False, write_only=True)
    preferredTime = serializers.CharField(required=False, write_only=True)
    projectId = serializers.CharField(required=False, write_only=True)
    project_id = serializers.CharField(required=False, write_only=True)
    listingId = serializers.CharField(required=False, write_only=True)
    listing_id = serializers.CharField(required=False, write_only=True)

    class Meta:
        model = InstantCallback
        fields = [
            "name", "mobile", "preferred_time", "notes",
            "fullName", "buyerName", "phone", "phoneNumber",
            "preferredTime", "projectId", "project_id", "listingId", "listing_id",
        ]
        extra_kwargs = {
            "name": {"required": True, "allow_blank": False},
            "mobile": {"required": True, "allow_blank": False},
            "preferred_time": {"required": False, "default": "ASAP"},
            "notes": {"required": False, "allow_blank": True},
        }

    def to_internal_value(self, data):
        mutable = data.copy() if hasattr(data, "copy") else dict(data)

        # 1. Map name aliases without substituting placeholders for blank/missing input
        if not str(mutable.get("name") or "").strip():
            for alias in ("fullName", "buyerName"):
                if alias in mutable:
                    mutable["name"] = str(mutable.get(alias) or "").strip()
                    if mutable["name"]:
                        break

        # 2. Map mobile aliases without substituting placeholders for blank/missing input
        if not str(mutable.get("mobile") or "").strip():
            for alias in ("phone", "phoneNumber"):
                if alias in mutable:
                    mutable["mobile"] = str(mutable.get(alias) or "").strip()
                    if mutable["mobile"]:
                        break

        # 3. Map preferred time
        pref = mutable.get("preferred_time") or mutable.get("preferredTime") or "ASAP"
        mutable["preferred_time"] = pref

        # 4. Map project / listing into notes
        item_id = (
            mutable.get("projectId")
            or mutable.get("project_id")
            or mutable.get("listingId")
            or mutable.get("listing_id")
        )
        if item_id:
            existing_notes = mutable.get("notes", "")
            mutable["notes"] = f"Interested in Project/Listing: {item_id}. {existing_notes}".strip()

        return super().to_internal_value(mutable)

    def validate_name(self, value):
        try:
            return validate_required_name(value, field_label="Name")
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_mobile(self, value):
        try:
            return validate_mobile_number(value, field_label="Mobile number")
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        item_id = self.initial_data.get("listingId") or self.initial_data.get("listing_id")
        if item_id:
            from Listings.models import PropertyListing
            prop = PropertyListing.objects.filter(listing_id=item_id).first()
            if prop and getattr(prop, "availability_status", "available") in ("sold", "rented"):
                raise serializers.ValidationError({
                    "listing_id": f"This property has already been marked as {prop.availability_status}. Inquiries and callbacks are closed."
                })
        return attrs

    def create(self, validated_data):
        valid_fields = {f.name for f in InstantCallback._meta.get_fields()}
        clean_data = {k: v for k, v in validated_data.items() if k in valid_fields}
        return super().create(clean_data)


class InstantCallbackListSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="assigned_agent.name", read_only=True)
    agent_id = serializers.CharField(source="assigned_agent.user_id", read_only=True)

    class Meta:
        model = InstantCallback
        fields = [
            "id",
            "name",
            "mobile",
            "preferred_time",
            "status",
            "assigned_agent",
            "agent_id",
            "agent_name",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class InstantCallbackUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = InstantCallback
        fields = ["status", "assigned_agent", "notes"]


class ContactRevealCreditSerializer(serializers.ModelSerializer):
    credits_remaining = serializers.IntegerField(read_only=True)

    class Meta:
        model = ContactRevealCredit
        fields = ["credits_total", "credits_used", "credits_remaining", "updated_at"]


class AdminEnquiryListDetailSerializer(serializers.ModelSerializer):
    date = serializers.SerializerMethodField()
    buyerName = serializers.CharField(source="name")
    buyerMobile = serializers.CharField(source="mobile")
    buyerEmail = serializers.SerializerMethodField()
    listingId = serializers.CharField(source="listing_id", allow_blank=True, allow_null=True)
    listingTitle = serializers.SerializerMethodField()
    ownerName = serializers.SerializerMethodField()
    ownerMobile = serializers.SerializerMethodField()
    ownerEmail = serializers.SerializerMethodField()
    contactType = serializers.CharField(source="contact_type")
    city = serializers.SerializerMethodField()
    followUps = serializers.JSONField(source="follow_ups")
    adminNotes = serializers.CharField(source="admin_notes", allow_blank=True)
    isDeleted = serializers.BooleanField(source="is_deleted")
    status = serializers.SerializerMethodField()

    class Meta:
        model = Enquiry
        fields = [
            "id",
            "date",
            "name",
            "buyerName",
            "mobile",
            "buyerMobile",
            "email",
            "buyerEmail",
            "listing_id",
            "listingId",
            "listingTitle",
            "ownerName",
            "ownerMobile",
            "ownerEmail",
            "status",
            "message",
            "contact_type",
            "contactType",
            "city",
            "follow_ups",
            "followUps",
            "admin_notes",
            "adminNotes",
            "is_deleted",
            "isDeleted",
            "assigned_agent",
            "created_at",
            "updated_at",
        ]

    def get_date(self, obj):
        if obj.created_at:
            return obj.created_at.strftime("%d-%m-%Y")
        return ""

    def get_buyerEmail(self, obj):
        return obj.email or ""

    def get_status(self, obj):
        return (obj.status or "new").lower()

    def _get_listing(self, obj):
        if not obj.listing_id:
            return None
        cached = self.context.get("listings_cache")
        if cached is not None:
            return cached.get(obj.listing_id)
        from Listings.models import PropertyListing
        prop = PropertyListing.objects.filter(listing_id=obj.listing_id).first()
        if prop:
            return prop
        from Builder.models import BuilderProject
        proj = BuilderProject.objects.filter(project_id=obj.listing_id).first()
        if not proj and str(obj.listing_id).isdigit():
            proj = BuilderProject.objects.filter(pk=int(obj.listing_id)).first()
        return proj

    def _get_owner(self, obj):
        listing = self._get_listing(obj)
        if not listing:
            return None
        from Builder.models import BuilderProject
        if isinstance(listing, BuilderProject):
            return listing.builder
        if not getattr(listing, "user", None):
            return None
        cached = self.context.get("owners_cache")
        if cached is not None:
            return cached.get(listing.user)
        from LoginAccess.models import Admin
        return Admin.objects.filter(user_id=listing.user).first()

    def get_listingTitle(self, obj):
        listing = self._get_listing(obj)
        if not listing:
            return obj.listing_id or "General Property"
        from Builder.models import BuilderProject
        if isinstance(listing, BuilderProject):
            return listing.project_name
        return getattr(listing, "listing_title", str(obj.listing_id))

    def get_ownerName(self, obj):
        owner = self._get_owner(obj)
        return owner.name if owner else "Property Owner"

    def get_ownerMobile(self, obj):
        owner = self._get_owner(obj)
        return owner.mobile_number if owner else ""

    def get_ownerEmail(self, obj):
        owner = self._get_owner(obj)
        return owner.email if owner else ""

    def get_city(self, obj):
        if obj.city:
            return obj.city
        listing = self._get_listing(obj)
        return listing.city if listing else "Bhubaneswar"


class AdminEnquiryUpdateSerializer(serializers.ModelSerializer):
    adminNotes = serializers.CharField(source="admin_notes", required=False, allow_blank=True)
    status = serializers.CharField(required=False)
    contactType = serializers.CharField(source="contact_type", required=False)
    follow_up = serializers.DictField(required=False, write_only=True)

    class Meta:
        model = Enquiry
        fields = [
            "status",
            "admin_notes",
            "adminNotes",
            "contact_type",
            "contactType",
            "city",
            "follow_ups",
            "follow_up",
            "is_deleted",
        ]

    def update(self, instance, validated_data):
        new_follow_up = validated_data.pop("follow_up", None)
        if new_follow_up:
            follow_ups_list = list(instance.follow_ups or [])
            if "id" not in new_follow_up:
                import time
                new_follow_up["id"] = str(int(time.time() * 1000))
            if "completed" not in new_follow_up:
                new_follow_up["completed"] = False
            follow_ups_list.append(new_follow_up)
            validated_data["follow_ups"] = follow_ups_list

        if "status" in validated_data:
            validated_data["status"] = validated_data["status"].strip().lower()

        return super().update(instance, validated_data)


class AdminEnquiryFollowUpCreateSerializer(serializers.Serializer):
    date = serializers.CharField(required=True)
    time = serializers.CharField(required=True)
    notes = serializers.CharField(required=True)
    completed = serializers.BooleanField(required=False, default=False)


class AdminEnquiryBulkActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["spam", "read", "delete"])
    enquiry_ids = serializers.ListField(child=serializers.CharField(), required=True)


from rest_framework import serializers
from django.utils import timezone
from Listings.models import (
    PropertyListing,
    PropertyMedia,
    PropertyVerificationChecklist,
    PropertyVerificationPhoto,
)
from django.contrib.auth import get_user_model
User = get_user_model()


def format_inr(val):
    if not val:
        return "₹0"
    try:
        n = float(val)
        if n >= 10000000:
            return f"₹{n/10000000:.2f} Cr"
        elif n >= 100000:
            return f"₹{n/100000:.2f} L"
        else:
            return f"₹{n:,.0f}"
    except (ValueError, TypeError):
        return f"₹{val}"


def format_relative_time(dt):
    if not dt:
        return ""
    diff = timezone.now() - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return "Just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days == 1:
        return "Yesterday"
    if days < 30:
        return f"{days}d ago"
    months = days // 30
    if months < 12:
        return f"{months}mo ago"
    return f"{days // 365}y ago"


class PropertyVerificationPhotoSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = PropertyVerificationPhoto
        fields = ["id", "image", "image_url", "uploaded_at"]

    def get_image_url(self, obj):
        if not obj.image:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.image.url)
        return obj.image.url


class PropertyVerificationChecklistSerializer(serializers.ModelSerializer):
    verification_photos = PropertyVerificationPhotoSerializer(many=True, read_only=True)
    ownership_document_url = serializers.SerializerMethodField()
    owner_id_document_url = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    owner_mobile = serializers.SerializerMethodField()
    owner_mobile_masked = serializers.SerializerMethodField()
    owner_email = serializers.SerializerMethodField()

    class Meta:
        model = PropertyVerificationChecklist
        fields = [
            "id",
            "ownership_doc_type",
            "ownership_document",
            "ownership_document_url",
            "ownership_verified",
            "owner_id_doc_type",
            "owner_id_document",
            "owner_id_document_url",
            "owner_id_verified",
            "photos_verified",
            "verification_photos",
            "otp_verified",
            "verified_at",
            "notes",
            "owner_name",
            "owner_mobile",
            "owner_mobile_masked",
            "owner_email",
            "created_at",
            "updated_at",
        ]

    def _get_owner(self, obj):
        if not hasattr(obj, "_cached_owner"):
            obj._cached_owner = User.objects.filter(user_id=obj.listing.user).first()
        return obj._cached_owner

    def get_ownership_document_url(self, obj):
        if not obj.ownership_document:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.ownership_document.url)
        return obj.ownership_document.url

    def get_owner_id_document_url(self, obj):
        if not obj.owner_id_document:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.owner_id_document.url)
        return obj.owner_id_document.url

    def get_owner_name(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "name", "")

    def get_owner_mobile(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "mobile_number", "")

    def get_owner_mobile_masked(self, obj):
        owner = self._get_owner(obj)
        m = str(getattr(owner, "mobile_number", "") or "").strip()
        if len(m) >= 4:
            return f"{m[:2]}{'*' * (len(m) - 4)}{m[-2:]}"
        return m

    def get_owner_email(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "email", "")


class PropertyMediaBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = PropertyMedia
        fields = ["id", "image"]


class AgentPropertyCardSerializer(serializers.ModelSerializer):
    """
    Mobile-first property card serializer for Agent Properties tab.
    """
    title = serializers.CharField(source="listing_title", read_only=True)
    formatted_price = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()
    photos_count = serializers.SerializerMethodField()
    is_assigned_to_me = serializers.SerializerMethodField()
    relationship = serializers.SerializerMethodField()
    created_relative = serializers.SerializerMethodField()
    verification_status_label = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    owner_phone = serializers.SerializerMethodField()
    price = serializers.DecimalField(source="property_price", max_digits=14, decimal_places=2, read_only=True)
    bhk = serializers.CharField(source="noof_bhk", read_only=True)
    built_up_area = serializers.CharField(source="builtup_area", read_only=True)
    age_of_property = serializers.CharField(source="property_age", read_only=True)
    photos = serializers.SerializerMethodField()

    class Meta:
        model = PropertyListing
        fields = [
            "id",
            "listing_id",
            "listing_title",
            "title",
            "property_price",
            "price",
            "formatted_price",
            "listing_type",
            "sale_type",
            "property_type",
            "noof_bhk",
            "bhk",
            "carpet_area",
            "builtup_area",
            "built_up_area",
            "age_of_property",
            "full_address",
            "city",
            "locality",
            "pincode",
            "cover_image",
            "photos_count",
            "photos",
            "verification_status",
            "verification_status_label",
            "moderation_status",
            "is_active",
            "is_assigned_to_me",
            "relationship",
            "owner_name",
            "owner_phone",
            "created_at",
            "created_relative",
        ]

    def get_photos(self, obj):
        request = self.context.get("request")
        urls = []
        for m in obj.media_files.all():
            if m.image:
                try:
                    urls.append(request.build_absolute_uri(m.image.url) if request else m.image.url)
                except Exception:
                    urls.append(str(m.image.url))
        return urls

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if isinstance(getattr(instance, "specs_payload", None), dict):
            for k, v in instance.specs_payload.items():
                if k not in ret or ret[k] is None:
                    ret[k] = v
        return ret

    def _get_owner(self, obj):
        if not hasattr(obj, "_cached_owner"):
            obj._cached_owner = User.objects.filter(user_id=obj.user).first()
        return obj._cached_owner

    def get_formatted_price(self, obj):
        p = format_inr(obj.property_price)
        if str(obj.listing_type).lower() == "rent":
            return f"{p}/mo"
        return p

    def get_cover_image(self, obj):
        media_list = list(obj.media_files.all())
        if media_list and media_list[0].image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(media_list[0].image.url)
            return media_list[0].image.url
        return ""

    def get_photos_count(self, obj):
        return len(obj.media_files.all())

    def get_is_assigned_to_me(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            return obj.assigned_agent_id == request.user.pk
        return False

    def get_relationship(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            if obj.assigned_agent_id == request.user.pk:
                return "assigned"
            if obj.user == getattr(request.user, "user_id", ""):
                return "created"
        return "assigned"

    def get_created_relative(self, obj):
        return format_relative_time(obj.created_at)

    def get_verification_status_label(self, obj):
        status_map = {
            "pending": "Pending Verification",
            "in_progress": "In Progress",
            "verified": "Verified",
            "unverified": "Unverified",
        }
        return status_map.get(obj.verification_status, str(obj.verification_status).title())

    def get_owner_name(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "name", "")

    def get_owner_phone(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "mobile_number", "")


class AgentPropertyDetailSerializer(AgentPropertyCardSerializer):
    """
    Comprehensive property details view for mobile app, including specs, media,
    owner contact card, and verification checklist state.
    """
    media_files = PropertyMediaBriefSerializer(many=True, read_only=True)
    video_url = serializers.SerializerMethodField()
    checklist = serializers.SerializerMethodField()
    owner_contact = serializers.SerializerMethodField()
    actions = serializers.SerializerMethodField()

    class Meta(AgentPropertyCardSerializer.Meta):
        fields = AgentPropertyCardSerializer.Meta.fields + [
            "floor_number",
            "total_floors",
            "property_age",
            "facing_direction",
            "furnishing",
            "parking_type",
            "possession_status",
            "if_negotiable",
            "maintenance_charges",
            "security_deposit",
            "amenities",
            "media_files",
            "video_url",
            "rejection_reason",
            "checklist",
            "owner_contact",
            "actions",
        ]

    def get_video_url(self, obj):
        if obj.video:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.video.url)
            return obj.video.url
        return ""

    def get_checklist(self, obj):
        checklist = getattr(obj, "verification_checklist", None)
        if not checklist:
            try:
                checklist = PropertyVerificationChecklist.objects.get(listing=obj)
            except PropertyVerificationChecklist.DoesNotExist:
                checklist = None
        if checklist:
            return PropertyVerificationChecklistSerializer(checklist, context=self.context).data
        return None

    def get_owner_contact(self, obj):
        owner = self._get_owner(obj)
        if not owner:
            return {
                "user_id": obj.user,
                "name": "Property Owner",
                "mobile_number": "",
                "email": "",
                "role": "Owner",
                "avatar": "",
            }

        request = self.context.get("request")
        avatar_url = ""
        if owner.profile_image:
            avatar_url = request.build_absolute_uri(owner.profile_image.url) if request else owner.profile_image.url

        return {
            "user_id": owner.user_id,
            "name": owner.name,
            "mobile_number": owner.mobile_number,
            "email": owner.email,
            "role": owner.role,
            "avatar": avatar_url,
            "city": getattr(owner, "city", ""),
        }

    def get_actions(self, obj):
        status = obj.verification_status
        return {
            "can_start_checklist": status == "pending",
            "is_in_progress": status == "in_progress",
            "is_verified": status == "verified",
            "can_send_otp": status in ("in_progress", "pending"),
        }
